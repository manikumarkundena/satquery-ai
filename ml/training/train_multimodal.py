"""Resource-aware AMP training & evaluation runner for Phase V Multimodal Experiments (E1–E4).

Features:
- Deterministic seeding, AMP + GradScaler, gradient accumulation, gradient clipping
- Strictly isolated checkpoint directories (NEVER overwrites locked checkpoints/unet_ms13_wce_dice_e10/)
- Checkpoint resume support (--resume) & validation mIoU early stopping
- Peak allocated/reserved GPU VRAM logging, parameter count, inference latency, confusion matrix
- Strictly locks out dfc-test-new.csv during all training and model selection
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import logging
from pathlib import Path
import time
from typing import Any

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader

from ml.datasets.dfc2020_spec import CLASS_NAMES, IGNORE_INDEX, NUM_CLASSES
from ml.datasets.multimodal_dataset import (
    DFC2020MultimodalDataset,
    ModalityDropoutTransform,
    MultimodalSynchronizedTransform,
    SARTrainStats,
    compute_train_sar_stats,
)
from ml.datasets.preprocessing import TrainBandStats
from ml.evaluation.metrics import SegmentationMetricAccumulator
from ml.models.multimodal_unet import build_multimodal_model
from ml.training.losses import DFC2020_INV_SQRT_CLASS_WEIGHTS, CompoundLoss
from ml.training.multimodal_config import MultimodalExperimentConfig
from ml.training.train import _get_gpu_temperature_c, _get_system_ram_mb, _seed_worker, set_seed

logger = logging.getLogger("satquery.train.multimodal")


def _forward_model(
    model: nn.Module,
    arch: str,
    batch: dict[str, Any],
    device: torch.device,
) -> torch.Tensor:
    opt = batch["optical"].to(device, non_blocking=True)
    sar = batch["sar"].to(device, non_blocking=True)
    ov = batch["opt_valid"].to(device, non_blocking=True)
    sv = batch["sar_valid"].to(device, non_blocking=True)
    if arch == "e0_optical":
        return model(opt)
    return model(optical=opt, sar=sar, opt_valid=ov, sar_valid=sv)


@torch.no_grad()
def evaluate_multimodal_loader(
    model: nn.Module,
    arch: str,
    loader: DataLoader,
    criterion: nn.Module,
    device: torch.device,
    use_amp: bool = True,
) -> dict[str, Any]:
    """Evaluate multimodal model on validation loader (returns loss, mIoU, macro F1, latency, CM)."""
    model.eval()
    acc = SegmentationMetricAccumulator(num_classes=NUM_CLASSES, ignore_index=IGNORE_INDEX)
    loss_sum = 0.0
    n_batches = 0
    total_samples = 0
    t0 = time.perf_counter()

    for batch in loader:
        masks = batch["mask"].to(device, non_blocking=True)
        with torch.amp.autocast(device_type=device.type, enabled=use_amp and device.type == "cuda"):
            logits = _forward_model(model, arch, batch, device)
            loss_out = criterion(logits, masks)
            loss = loss_out[0] if isinstance(loss_out, tuple) else loss_out
        loss_sum += float(loss.item())
        n_batches += 1
        preds = torch.argmax(logits, dim=1).cpu().numpy()
        acc.update(preds, masks.cpu().numpy())
        total_samples += int(masks.size(0))

    if device.type == "cuda":
        torch.cuda.synchronize()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    metrics = acc.compute()
    metrics["val_loss"] = round(loss_sum / max(n_batches, 1), 6)
    metrics["inference_ms_per_patch"] = round(elapsed_ms / max(total_samples, 1), 3)
    return metrics


def train_multimodal_experiment(
    cfg: MultimodalExperimentConfig,
    *,
    resume_from: Path | None = None,
    max_train_samples: int | None = None,
    max_val_samples: int | None = None,
) -> dict[str, Any]:
    """Execute a controlled, reproducible Phase V multimodal training run."""
    if not cfg.test_split_locked:
        raise PermissionError("test_split_locked must remain True during Phase V training.")

    set_seed(cfg.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    opt_stats = TrainBandStats.load(Path(cfg.optical_stats_path))
    sar_stats_p = Path(cfg.sar_stats_path)
    if sar_stats_p.is_file():
        sar_stats = SARTrainStats.load(sar_stats_p)
    else:
        sar_stats = compute_train_sar_stats(Path(cfg.data_dir), output_path=sar_stats_p)

    spatial_tf = MultimodalSynchronizedTransform() if cfg.augment_train else None
    mod_drop = (
        ModalityDropoutTransform(
            opt_drop_prob=cfg.opt_drop_prob,
            sar_drop_prob=cfg.sar_drop_prob,
            partial_cloud_prob=cfg.partial_cloud_prob,
        )
        if cfg.use_modality_dropout
        else None
    )

    train_ds = DFC2020MultimodalDataset(
        data_dir=Path(cfg.data_dir),
        split="train",
        optical_stats=opt_stats,
        sar_stats=sar_stats,
        include_sar_ratio=cfg.include_sar_ratio,
        spatial_transform=spatial_tf,
        modality_dropout=mod_drop,
        allow_test_split=False,
        max_samples=max_train_samples,
    )
    val_ds = DFC2020MultimodalDataset(
        data_dir=Path(cfg.data_dir),
        split="val",
        optical_stats=opt_stats,
        sar_stats=sar_stats,
        include_sar_ratio=cfg.include_sar_ratio,
        spatial_transform=None,
        modality_dropout=None,
        manifest_path=Path(cfg.val_manifest_path) if cfg.val_manifest_path else None,
        allow_test_split=False,
        max_samples=max_val_samples,
    )

    g = torch.Generator()
    g.manual_seed(cfg.seed)
    train_loader = DataLoader(
        train_ds,
        batch_size=cfg.batch_size,
        shuffle=True,
        num_workers=cfg.num_workers,
        pin_memory=device.type == "cuda",
        worker_init_fn=_seed_worker,
        generator=g,
        drop_last=False,
    )
    val_loader = DataLoader(
        val_ds,
        batch_size=cfg.batch_size,
        shuffle=False,
        num_workers=cfg.num_workers,
        pin_memory=device.type == "cuda",
    )

    model = build_multimodal_model(
        cfg.arch,
        optical_channels=cfg.optical_channels,
        sar_channels=cfg.sar_channels,
        num_classes=cfg.num_classes,
        base_channels=cfg.base_channels,
        sar_base_channels=cfg.sar_base_channels,
        bilinear=cfg.bilinear,
        dropout=cfg.dropout,
    ).to(device)
    param_count = sum(p.numel() for p in model.parameters() if p.requires_grad)

    criterion = CompoundLoss(
        num_classes=cfg.num_classes,
        ignore_index=cfg.ignore_index,
        ce_weights=DFC2020_INV_SQRT_CLASS_WEIGHTS if cfg.loss_type == "wce_dice" else None,
        dice_smooth=cfg.dice_smooth,
        alpha_ce=cfg.alpha_ce,
        beta_dice=cfg.beta_dice,
    ).to(device)

    optimizer = torch.optim.AdamW(
        model.parameters(), lr=cfg.learning_rate, weight_decay=cfg.weight_decay
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(cfg.epochs, 1))
    scaler = torch.amp.GradScaler("cuda", enabled=cfg.use_amp and device.type == "cuda")

    start_epoch = 1
    best_miou = -1.0
    best_epoch = 0
    best_metrics: dict[str, Any] = {}
    history: list[dict[str, Any]] = []
    no_improve = 0

    if resume_from is not None and resume_from.is_file():
        ckpt = torch.load(resume_from, map_location=device, weights_only=False)
        model.load_state_dict(ckpt["model_state_dict"])
        optimizer.load_state_dict(ckpt["optimizer_state_dict"])
        scheduler.load_state_dict(ckpt["scheduler_state_dict"])
        start_epoch = int(ckpt.get("epoch", 0)) + 1
        best_miou = float(ckpt.get("best_miou", -1.0))
        best_epoch = int(ckpt.get("best_epoch", 0))

    ckpt_dir = Path(cfg.checkpoint_dir) / cfg.run_name
    exp_dir = Path(cfg.experiment_dir) / cfg.run_name
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    exp_dir.mkdir(parents=True, exist_ok=True)
    cfg.save(exp_dir / "config.json")

    if device.type == "cuda":
        torch.cuda.reset_peak_memory_stats(device)

    t_run_start = time.perf_counter()
    for epoch in range(start_epoch, cfg.epochs + 1):
        t_ep = time.perf_counter()
        model.train()
        optimizer.zero_grad(set_to_none=True)
        train_loss_sum = 0.0
        train_ce_sum = 0.0
        train_dice_sum = 0.0
        n_steps = 0

        for step, batch in enumerate(train_loader, start=1):
            masks = batch["mask"].to(device, non_blocking=True)
            with torch.amp.autocast(
                device_type=device.type, enabled=cfg.use_amp and device.type == "cuda"
            ):
                logits = _forward_model(model, cfg.arch, batch, device)
                loss_out = criterion(logits, masks)
                if isinstance(loss_out, tuple):
                    raw_loss, ldict = loss_out
                    train_ce_sum += float(ldict.get("loss_ce", 0.0))
                    train_dice_sum += float(ldict.get("loss_dice", 0.0))
                else:
                    raw_loss = loss_out
                loss = raw_loss / max(cfg.grad_accum_steps, 1)

            scaler.scale(loss).backward()
            if step % cfg.grad_accum_steps == 0 or step == len(train_loader):
                scaler.unscale_(optimizer)
                torch.nn.utils.clip_grad_norm_(model.parameters(), cfg.grad_clip_norm)
                scaler.step(optimizer)
                scaler.update()
                optimizer.zero_grad(set_to_none=True)

            train_loss_sum += float(loss.item()) * max(cfg.grad_accum_steps, 1)
            n_steps += 1

        scheduler.step()
        val_metrics = evaluate_multimodal_loader(
            model, cfg.arch, val_loader, criterion, device, use_amp=cfg.use_amp
        )
        ep_sec = round(time.perf_counter() - t_ep, 2)
        peak_alloc_mb = (
            round(torch.cuda.max_memory_allocated(device) / (1024 * 1024), 1)
            if device.type == "cuda"
            else 0.0
        )
        peak_res_mb = (
            round(torch.cuda.max_memory_reserved(device) / (1024 * 1024), 1)
            if device.type == "cuda"
            else 0.0
        )
        ram_used, ram_total = _get_system_ram_mb()
        gpu_temp = _get_gpu_temperature_c()

        ep_record = {
            "epoch": epoch,
            "train_loss": round(train_loss_sum / max(n_steps, 1), 6),
            "train_ce": round(train_ce_sum / max(n_steps, 1), 6),
            "train_dice": round(train_dice_sum / max(n_steps, 1), 6),
            "val_loss": val_metrics["val_loss"],
            "val_miou": val_metrics["miou"],
            "val_macro_f1": val_metrics["macro_f1"],
            "val_oa": val_metrics["overall_accuracy"],
            "inference_ms_per_patch": val_metrics["inference_ms_per_patch"],
            "epoch_sec": ep_sec,
            "peak_alloc_mb": peak_alloc_mb,
            "peak_reserved_mb": peak_res_mb,
            "ram_used_mb": ram_used,
            "gpu_temp_c": gpu_temp,
        }
        history.append(ep_record)
        logger.info(
            "[%s] Epoch %02d/%02d | loss=%.4f (ce=%.4f dice=%.4f) | val_loss=%.4f | mIoU=%.4f | F1=%.4f | OA=%.4f | %.1fs | VRAM=%.0fMB | T=%sC",
            cfg.exp_id,
            epoch,
            cfg.epochs,
            ep_record["train_loss"],
            ep_record["train_ce"],
            ep_record["train_dice"],
            ep_record["val_loss"],
            ep_record["val_miou"],
            ep_record["val_macro_f1"],
            ep_record["val_oa"],
            ep_sec,
            peak_res_mb,
            gpu_temp,
        )

        ckpt_payload = {
            "epoch": epoch,
            "exp_id": cfg.exp_id,
            "run_name": cfg.run_name,
            "arch": cfg.arch,
            "config": asdict(cfg),
            "model_state_dict": model.state_dict(),
            "optimizer_state_dict": optimizer.state_dict(),
            "scheduler_state_dict": scheduler.state_dict(),
            "best_miou": max(best_miou, float(val_metrics["miou"])),
            "best_epoch": epoch if float(val_metrics["miou"]) > best_miou else best_epoch,
            "val_metrics": val_metrics,
        }
        torch.save(ckpt_payload, ckpt_dir / "last.pt")

        if float(val_metrics["miou"]) > best_miou:
            best_miou = float(val_metrics["miou"])
            best_epoch = epoch
            best_metrics = val_metrics
            no_improve = 0
            torch.save(ckpt_payload, ckpt_dir / "best.pt")
        else:
            no_improve += 1

        if no_improve >= cfg.early_stopping_patience:
            logger.info("Early stopping triggered at epoch %d (best epoch %d).", epoch, best_epoch)
            break

    summary = {
        "exp_id": cfg.exp_id,
        "run_name": cfg.run_name,
        "arch": cfg.arch,
        "parameter_count": param_count,
        "device": str(device),
        "best_epoch": best_epoch,
        "best_val_metrics": best_metrics,
        "total_train_sec": round(time.perf_counter() - t_run_start, 2),
        "checkpoint_best": str(ckpt_dir / "best.pt"),
        "test_split_untouched": True,
    }
    (exp_dir / "history.json").write_text(json.dumps(history, indent=2), encoding="utf-8")
    (exp_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run a Phase V multimodal segmentation experiment.")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--resume", type=Path, default=None)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    config = MultimodalExperimentConfig.load(args.manifest)
    out = train_multimodal_experiment(config, resume_from=args.resume)
    print(json.dumps(out, indent=2))
