"""Reproducible AMP training pipeline for RGB and 13-band DFC2020 U-Net."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
import random
import subprocess
import sys
import time
from typing import Any

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ml.configs.experiment_config import ExperimentConfig  # noqa: E402
from ml.datasets.dfc2020_dataset import DFC2020SegmentationDataset  # noqa: E402
from ml.datasets.preprocessing import (  # noqa: E402
    SynchronizedTransform,
    TrainBandStats,
    compute_train_band_stats,
)
from ml.evaluation.evaluate import evaluate_loader  # noqa: E402
from ml.models.unet import UNet  # noqa: E402
from ml.training.losses import (  # noqa: E402
    DFC2020_INV_SQRT_CLASS_WEIGHTS,
    CompoundLoss,
    SoftDiceLoss,
)

logger = logging.getLogger("satquery.train")


def set_seed(seed: int) -> None:
    """Set deterministic seeds across Python, NumPy, and PyTorch."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False


def _seed_worker(worker_id: int) -> None:
    worker_seed = torch.initial_seed() % 2**32
    np.random.seed(worker_seed)
    random.seed(worker_seed)


def _get_system_ram_mb() -> tuple[float, float]:
    """Return (used_ram_mb, total_ram_mb) from /proc/meminfo or (0.0, 0.0)."""
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            lines = f.readlines()
        mem: dict[str, int] = {}
        for line in lines:
            parts = line.split(":")
            if len(parts) == 2:
                mem[parts[0].strip()] = int(parts[1].split()[0])
        total = mem.get("MemTotal", 0) / 1024.0
        avail = mem.get("MemAvailable", 0) / 1024.0
        return round(total - avail, 1), round(total, 1)
    except Exception:
        return 0.0, 0.0


def _get_gpu_temperature_c() -> int | None:
    """Return GPU temperature in Celsius via nvidia-smi query, or None."""
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
            text=True,
            timeout=2.0,
        ).strip()
        return int(out.split()[0])
    except Exception:
        return None


def _get_or_compute_train_stats(
    cfg: ExperimentConfig, recompute: bool = False
) -> TrainBandStats | None:
    if cfg.norm_mode != "zscore":
        return None
    stats_path = Path(cfg.stats_path)
    if stats_path.exists() and not recompute:
        stats = TrainBandStats.load(stats_path)
        logger.info(
            "Loaded training-only stats (%d train samples) from %s",
            stats.num_samples,
            stats_path,
        )
        return stats
    return compute_train_band_stats(
        data_dir=Path(cfg.data_dir),
        clip_max_dn=cfg.clip_max_dn,
        output_path=stats_path,
    )


def _build_criterion(cfg: ExperimentConfig, device: torch.device) -> nn.Module:
    """Instantiate loss function based on cfg.loss_type."""
    if cfg.loss_type == "ce":
        return nn.CrossEntropyLoss(ignore_index=cfg.ignore_index)
    if cfg.loss_type == "ce_dice":
        return CompoundLoss(
            num_classes=cfg.num_classes,
            ignore_index=cfg.ignore_index,
            ce_weights=None,
            dice_smooth=cfg.dice_smooth,
            alpha_ce=cfg.alpha_ce,
            beta_dice=cfg.beta_dice,
        ).to(device)
    if cfg.loss_type == "wce_dice":
        return CompoundLoss(
            num_classes=cfg.num_classes,
            ignore_index=cfg.ignore_index,
            ce_weights=DFC2020_INV_SQRT_CLASS_WEIGHTS,
            dice_smooth=cfg.dice_smooth,
            alpha_ce=cfg.alpha_ce,
            beta_dice=cfg.beta_dice,
        ).to(device)
    raise ValueError(f"Unknown loss_type: {cfg.loss_type}")


def _build_datasets_and_loaders(
    cfg: ExperimentConfig,
    train_stats: TrainBandStats | None,
) -> tuple[DFC2020SegmentationDataset, DFC2020SegmentationDataset, DataLoader, DataLoader]:
    train_tf = (
        SynchronizedTransform(hflip_prob=0.5, vflip_prob=0.5, rot90=True)
        if cfg.augment_train
        else None
    )
    train_ds = DFC2020SegmentationDataset(
        data_dir=Path(cfg.data_dir),
        split="train",
        band_preset=cfg.band_preset,
        norm_mode=cfg.norm_mode,
        train_stats=train_stats,
        clip_max_dn=cfg.clip_max_dn,
        z_clip=cfg.z_clip,
        transform=train_tf,
        strict=cfg.strict_full_splits,
        max_samples=cfg.max_train_samples,
    )
    val_ds = DFC2020SegmentationDataset(
        data_dir=Path(cfg.data_dir),
        split="val",
        band_preset=cfg.band_preset,
        norm_mode=cfg.norm_mode,
        train_stats=train_stats,
        clip_max_dn=cfg.clip_max_dn,
        z_clip=cfg.z_clip,
        transform=None,
        strict=cfg.strict_full_splits,
        max_samples=cfg.max_val_samples,
    )

    is_cuda = torch.cuda.is_available()
    g = torch.Generator()
    g.manual_seed(cfg.seed)

    train_loader = DataLoader(
        train_ds,
        batch_size=cfg.batch_size,
        shuffle=True,
        num_workers=cfg.num_workers,
        pin_memory=is_cuda,
        worker_init_fn=_seed_worker,
        generator=g,
        drop_last=False,
    )
    val_loader = DataLoader(
        val_ds,
        batch_size=cfg.batch_size,
        shuffle=False,
        num_workers=cfg.num_workers,
        pin_memory=is_cuda,
    )
    return train_ds, val_ds, train_loader, val_loader


def run_one_batch_smoke_test(cfg: ExperimentConfig) -> dict[str, Any]:
    """Run a single forward + backward + optimizer step to verify shapes, AMP, and VRAM."""
    set_seed(cfg.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    is_cuda = device.type == "cuda"
    amp_enabled = bool(cfg.use_amp and is_cuda)

    train_stats = _get_or_compute_train_stats(cfg)
    _, _, train_loader, _ = _build_datasets_and_loaders(cfg, train_stats)
    batch = next(iter(train_loader))

    model = UNet(
        in_channels=cfg.in_channels,
        num_classes=cfg.num_classes,
        base_channels=cfg.base_channels,
        bilinear=cfg.bilinear,
        dropout=cfg.dropout,
    ).to(device)
    criterion = _build_criterion(cfg, device)
    optimizer = torch.optim.AdamW(
        model.parameters(), lr=cfg.learning_rate, weight_decay=cfg.weight_decay
    )
    scaler = torch.amp.GradScaler("cuda", enabled=amp_enabled)

    if is_cuda:
        torch.cuda.reset_peak_memory_stats(device)
        torch.cuda.synchronize(device)

    images = batch["image"].to(device, non_blocking=is_cuda)
    masks = batch["mask"].to(device, non_blocking=is_cuda)

    model.train()
    optimizer.zero_grad(set_to_none=True)
    t0 = time.perf_counter()
    with torch.amp.autocast(device_type=device.type, enabled=amp_enabled):
        logits = model(images)
        loss_out = criterion(logits, masks)
        loss = loss_out[0] if isinstance(loss_out, tuple) else loss_out

    if not torch.isfinite(loss):
        raise RuntimeError(f"Non-finite smoke-test loss: {loss.item()}")

    scaler.scale(loss).backward()
    scaler.unscale_(optimizer)
    grad_norm = float(
        torch.nn.utils.clip_grad_norm_(model.parameters(), cfg.grad_clip_norm)
    )
    scaler.step(optimizer)
    scaler.update()

    if is_cuda:
        torch.cuda.synchronize(device)
    step_sec = time.perf_counter() - t0
    peak_mb = (
        round(torch.cuda.max_memory_allocated(device) / (1024.0 * 1024.0), 2)
        if is_cuda
        else 0.0
    )

    result = {
        "run_name": cfg.run_name,
        "device": str(device),
        "amp_enabled": amp_enabled,
        "image_shape": list(images.shape),
        "mask_shape": list(masks.shape),
        "logits_shape": list(logits.shape),
        "num_params": model.count_parameters(),
        "loss": round(float(loss.item()), 6),
        "grad_norm": round(grad_norm, 4),
        "step_time_sec": round(step_sec, 4),
        "peak_gpu_memory_mb": peak_mb,
    }
    logger.info("One-batch smoke test passed: %s", result)
    return result


def train(cfg: ExperimentConfig, recompute_stats: bool = False) -> dict[str, Any]:
    """Train U-Net on train split and select best checkpoint strictly on val mIoU."""
    set_seed(cfg.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    is_cuda = device.type == "cuda"
    amp_enabled = bool(cfg.use_amp and is_cuda)

    exp_dir = Path(cfg.experiment_dir) / cfg.run_name
    ckpt_dir = Path(cfg.checkpoint_dir) / cfg.run_name
    exp_dir.mkdir(parents=True, exist_ok=True)
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    cfg.save(exp_dir / "config.json")

    train_stats = _get_or_compute_train_stats(cfg, recompute=recompute_stats)
    train_ds, val_ds, train_loader, val_loader = _build_datasets_and_loaders(
        cfg, train_stats
    )

    model = UNet(
        in_channels=cfg.in_channels,
        num_classes=cfg.num_classes,
        base_channels=cfg.base_channels,
        bilinear=cfg.bilinear,
        dropout=cfg.dropout,
    ).to(device)
    num_params = model.count_parameters()

    criterion = _build_criterion(cfg, device)
    optimizer = torch.optim.AdamW(
        model.parameters(), lr=cfg.learning_rate, weight_decay=cfg.weight_decay
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimizer, T_max=max(1, cfg.epochs)
    )
    scaler = torch.amp.GradScaler("cuda", enabled=amp_enabled)

    logger.info(
        "Starting run '%s': device=%s amp=%s band_preset=%s (%d ch) norm=%s loss=%s "
        "train=%d val=%d batch_size=%d epochs=%d params=%d",
        cfg.run_name,
        device,
        amp_enabled,
        cfg.band_preset,
        cfg.in_channels,
        cfg.norm_mode,
        cfg.loss_type,
        len(train_ds),
        len(val_ds),
        cfg.batch_size,
        cfg.epochs,
        num_params,
    )

    history: list[dict[str, Any]] = []
    best_val_miou = -1.0
    best_epoch = -1
    best_val_metrics: dict[str, Any] | None = None
    peak_train_mem_mb = 0.0

    train_start = time.perf_counter()
    for epoch in range(1, cfg.epochs + 1):
        model.train()
        if is_cuda:
            torch.cuda.reset_peak_memory_stats(device)
            torch.cuda.synchronize(device)

        ep_t0 = time.perf_counter()
        running_loss = 0.0
        running_loss_ce = 0.0
        running_loss_dice = 0.0
        steps = 0

        for batch in train_loader:
            images = batch["image"].to(device, non_blocking=is_cuda)
            masks = batch["mask"].to(device, non_blocking=is_cuda)

            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast(device_type=device.type, enabled=amp_enabled):
                logits = model(images)
                loss_out = criterion(logits, masks)
                if isinstance(loss_out, tuple):
                    loss, submetrics = loss_out
                    step_ce = submetrics.get("loss_ce", float(loss.item()))
                    step_dice = submetrics.get("loss_dice", 0.0)
                else:
                    loss = loss_out
                    step_ce = float(loss.item())
                    step_dice = 0.0

            if not torch.isfinite(loss):
                raise RuntimeError(
                    f"Non-finite training loss at epoch {epoch}, step {steps}: {loss.item()}"
                )

            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), cfg.grad_clip_norm)
            scaler.step(optimizer)
            scaler.update()

            running_loss += float(loss.item())
            running_loss_ce += step_ce
            running_loss_dice += step_dice
            steps += 1

            if steps % 150 == 0 or steps == len(train_loader):
                cur_vram = (
                    torch.cuda.memory_allocated(device) / (1024.0 * 1024.0)
                    if is_cuda
                    else 0.0
                )
                if cfg.loss_type != "ce":
                    logger.info(
                        "Epoch %d/%d [step %d/%d] - total: %.4f (ce: %.4f, dice: %.4f) - avg: %.4f - vram: %.1fMB",
                        epoch,
                        cfg.epochs,
                        steps,
                        len(train_loader),
                        float(loss.item()),
                        step_ce,
                        step_dice,
                        running_loss / steps,
                        cur_vram,
                    )
                else:
                    logger.info(
                        "Epoch %d/%d [step %d/%d] - batch_loss: %.4f - avg_loss: %.4f - vram: %.1fMB",
                        epoch,
                        cfg.epochs,
                        steps,
                        len(train_loader),
                        float(loss.item()),
                        running_loss / steps,
                        cur_vram,
                    )

        scheduler.step()
        if is_cuda:
            torch.cuda.synchronize(device)
            ep_peak_mb = torch.cuda.max_memory_allocated(device) / (1024.0 * 1024.0)
            peak_train_mem_mb = max(peak_train_mem_mb, ep_peak_mb)
        else:
            ep_peak_mb = 0.0

        train_loss = running_loss / max(1, steps)
        train_loss_ce = running_loss_ce / max(1, steps)
        train_loss_dice = running_loss_dice / max(1, steps)
        ep_train_sec = time.perf_counter() - ep_t0

        val_metrics = evaluate_loader(
            model=model,
            loader=val_loader,
            device=device,
            use_amp=cfg.use_amp,
            num_classes=cfg.num_classes,
            ignore_index=cfg.ignore_index,
            criterion=criterion,
        )

        used_ram_mb, tot_ram_mb = _get_system_ram_mb()
        gpu_temp = _get_gpu_temperature_c()

        epoch_record = {
            "epoch": epoch,
            "lr": round(float(optimizer.param_groups[0]["lr"]), 8),
            "train_loss": round(train_loss, 6),
            "train_loss_ce": round(train_loss_ce, 6),
            "train_loss_dice": round(train_loss_dice, 6),
            "train_time_sec": round(ep_train_sec, 3),
            "train_peak_gpu_memory_mb": round(ep_peak_mb, 2),
            "system_ram_used_mb": used_ram_mb,
            "system_ram_total_mb": tot_ram_mb,
            "gpu_temp_c": gpu_temp,
            "val_loss": val_metrics["loss"],
            "val_loss_ce": val_metrics.get("loss_ce", val_metrics["loss"]),
            "val_loss_dice": val_metrics.get("loss_dice", 0.0),
            "val_miou": val_metrics["miou"],
            "val_overall_accuracy": val_metrics["overall_accuracy"],
            "val_macro_f1": val_metrics["macro_f1"],
            "val_macro_precision": val_metrics["macro_precision"],
            "val_macro_recall": val_metrics["macro_recall"],
            "val_ms_per_patch": val_metrics["ms_per_patch"],
        }
        history.append(epoch_record)

        temp_str = f"{gpu_temp}C" if gpu_temp is not None else "N/A"
        if cfg.loss_type != "ce":
            logger.info(
                "Epoch %d/%d | train=%.4f (ce=%.4f dice=%.4f) | val=%.4f (ce=%.4f dice=%.4f) "
                "val_mIoU=%.4f val_OA=%.4f val_F1=%.4f | VRAM=%.1fMB | RAM=%.1f/%.1fMB | Temp=%s",
                epoch,
                cfg.epochs,
                train_loss,
                train_loss_ce,
                train_loss_dice,
                val_metrics["loss"],
                val_metrics.get("loss_ce", val_metrics["loss"]),
                val_metrics.get("loss_dice", 0.0),
                val_metrics["miou"],
                val_metrics["overall_accuracy"],
                val_metrics["macro_f1"],
                ep_peak_mb,
                used_ram_mb,
                tot_ram_mb,
                temp_str,
            )
        else:
            logger.info(
                "Epoch %d/%d | train_loss=%.4f (%.2fs) | val_loss=%.4f val_mIoU=%.4f "
                "val_OA=%.4f val_F1=%.4f | VRAM=%.1fMB | RAM=%.1f/%.1fMB | Temp=%s",
                epoch,
                cfg.epochs,
                train_loss,
                ep_train_sec,
                val_metrics["loss"],
                val_metrics["miou"],
                val_metrics["overall_accuracy"],
                val_metrics["macro_f1"],
                ep_peak_mb,
                used_ram_mb,
                tot_ram_mb,
                temp_str,
            )

        ckpt_payload = {
            "epoch": epoch,
            "model_state_dict": model.state_dict(),
            "optimizer_state_dict": optimizer.state_dict(),
            "config": cfg.to_dict(),
            "val_metrics": val_metrics,
        }
        torch.save(ckpt_payload, ckpt_dir / "last.pt")

        if val_metrics["miou"] > best_val_miou:
            best_val_miou = val_metrics["miou"]
            best_epoch = epoch
            best_val_metrics = val_metrics
            torch.save(ckpt_payload, ckpt_dir / "best.pt")

        (exp_dir / "history.json").write_text(
            json.dumps(history, indent=2) + "\n", encoding="utf-8"
        )

    total_train_sec = time.perf_counter() - train_start
    (exp_dir / "history.json").write_text(
        json.dumps(history, indent=2) + "\n", encoding="utf-8"
    )

    summary = {
        "run_name": cfg.run_name,
        "device": str(device),
        "gpu_name": torch.cuda.get_device_name(0) if is_cuda else None,
        "amp_enabled": amp_enabled,
        "num_params": num_params,
        "train_samples": len(train_ds),
        "val_samples": len(val_ds),
        "total_training_time_sec": round(total_train_sec, 3),
        "peak_train_gpu_memory_mb": round(peak_train_mem_mb, 2),
        "best_epoch": best_epoch,
        "best_val_miou": best_val_miou,
        "best_checkpoint": str(ckpt_dir / "best.pt"),
        "last_checkpoint": str(ckpt_dir / "last.pt"),
        "best_val_metrics": best_val_metrics,
        "config": cfg.to_dict(),
    }
    (exp_dir / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    logger.info(
        "Run '%s' finished in %.2fs | best_epoch=%d best_val_mIoU=%.4f | saved %s",
        cfg.run_name,
        total_train_sec,
        best_epoch,
        best_val_miou,
        exp_dir / "summary.json",
    )
    return summary


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train DFC2020 U-Net segmentation")
    parser.add_argument("--run-name", type=str, default="unet_rgb_smoke")
    parser.add_argument("--band-preset", choices=("rgb", "ms13"), default="rgb")
    parser.add_argument("--norm-mode", choices=("zscore", "scale_10k"), default="zscore")
    parser.add_argument("--data-dir", type=str, default="data/raw/dfc2020")
    parser.add_argument(
        "--stats-path",
        type=str,
        default="data/processed/dfc2020/train_band_stats.json",
    )
    parser.add_argument("--strict-full-splits", action="store_true")
    parser.add_argument("--base-channels", type=int, default=32)
    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--num-workers", type=int, default=2)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--loss-type",
        choices=("ce", "ce_dice", "wce_dice"),
        default="ce",
        help="Loss function type: 'ce', 'ce_dice', or 'wce_dice'",
    )
    parser.add_argument("--alpha-ce", type=float, default=1.0)
    parser.add_argument("--beta-dice", type=float, default=1.0)
    parser.add_argument("--dice-smooth", type=float, default=1.0)
    parser.add_argument("--no-amp", action="store_true")
    parser.add_argument("--no-augment", action="store_true")
    parser.add_argument("--recompute-stats", action="store_true")
    parser.add_argument("--one-batch-smoke", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = parse_args(argv)
    cfg = ExperimentConfig(
        run_name=args.run_name,
        band_preset=args.band_preset,
        norm_mode=args.norm_mode,
        data_dir=args.data_dir,
        stats_path=args.stats_path,
        strict_full_splits=args.strict_full_splits,
        base_channels=args.base_channels,
        epochs=args.epochs,
        batch_size=args.batch_size,
        num_workers=args.num_workers,
        learning_rate=args.lr,
        seed=args.seed,
        use_amp=not args.no_amp,
        augment_train=not args.no_augment,
        loss_type=args.loss_type,
        alpha_ce=args.alpha_ce,
        beta_dice=args.beta_dice,
        dice_smooth=args.dice_smooth,
    )
    if args.one_batch_smoke:
        run_one_batch_smoke_test(cfg)
    else:
        train(cfg, recompute_stats=args.recompute_stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

