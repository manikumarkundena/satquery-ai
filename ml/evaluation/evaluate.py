"""Model evaluation utilities and CLI for saved DFC2020 checkpoints."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
import sys
import time
from typing import Any

import torch
import torch.nn as nn
from torch.utils.data import DataLoader

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ml.configs.experiment_config import ExperimentConfig  # noqa: E402
from ml.datasets.dfc2020_dataset import DFC2020SegmentationDataset, SplitName  # noqa: E402
from ml.datasets.dfc2020_spec import IGNORE_INDEX, NUM_CLASSES  # noqa: E402
from ml.datasets.preprocessing import TrainBandStats  # noqa: E402
from ml.evaluation.metrics import SegmentationMetricAccumulator  # noqa: E402
from ml.models.unet import UNet  # noqa: E402

logger = logging.getLogger("satquery.evaluate")


@torch.no_grad()
def evaluate_loader(
    model: nn.Module,
    loader: DataLoader,
    device: torch.device,
    use_amp: bool = True,
    num_classes: int = NUM_CLASSES,
    ignore_index: int = IGNORE_INDEX,
    criterion: nn.Module | None = None,
) -> dict[str, Any]:
    """Evaluate a model on a DataLoader and record latency & peak GPU memory."""
    model.eval()
    default_criterion = nn.CrossEntropyLoss(ignore_index=ignore_index)
    acc = SegmentationMetricAccumulator(
        num_classes=num_classes, ignore_index=ignore_index
    )

    is_cuda = device.type == "cuda"
    amp_enabled = bool(use_amp and is_cuda)
    if is_cuda:
        torch.cuda.reset_peak_memory_stats(device)
        torch.cuda.synchronize(device)

    total_loss = 0.0
    total_loss_ce = 0.0
    total_loss_dice = 0.0
    has_sublosses = False
    total_batches = 0
    total_patches = 0

    t0 = time.perf_counter()
    for batch in loader:
        images = batch["image"].to(device, non_blocking=is_cuda)
        masks = batch["mask"].to(device, non_blocking=is_cuda)

        with torch.amp.autocast(device_type=device.type, enabled=amp_enabled):
            logits = model(images)
            if criterion is not None:
                loss_out = criterion(logits, masks)
                if isinstance(loss_out, tuple):
                    loss, submetrics = loss_out
                    total_loss += float(loss.item())
                    if "loss_ce" in submetrics and "loss_dice" in submetrics:
                        total_loss_ce += submetrics["loss_ce"]
                        total_loss_dice += submetrics["loss_dice"]
                        has_sublosses = True
                else:
                    loss = loss_out
                    total_loss += float(loss.item())
            else:
                loss = default_criterion(logits, masks)
                total_loss += float(loss.item())

        total_batches += 1
        total_patches += int(images.shape[0])

        preds = torch.argmax(logits, dim=1).cpu().numpy()
        targets = masks.cpu().numpy()
        acc.update(preds, targets)

    if is_cuda:
        torch.cuda.synchronize(device)
    elapsed_sec = time.perf_counter() - t0
    peak_mem_mb = (
        round(torch.cuda.max_memory_allocated(device) / (1024.0 * 1024.0), 2)
        if is_cuda
        else 0.0
    )

    metrics = acc.compute()
    metrics["loss"] = round(total_loss / max(1, total_batches), 6)
    if has_sublosses:
        metrics["loss_ce"] = round(total_loss_ce / max(1, total_batches), 6)
        metrics["loss_dice"] = round(total_loss_dice / max(1, total_batches), 6)
    metrics["num_patches"] = total_patches
    metrics["inference_time_sec"] = round(elapsed_sec, 4)
    metrics["ms_per_patch"] = round(1000.0 * elapsed_sec / max(1, total_patches), 3)
    metrics["patches_per_sec"] = round(total_patches / max(elapsed_sec, 1e-9), 2)
    metrics["peak_gpu_memory_mb"] = peak_mem_mb
    return metrics


def evaluate_checkpoint(
    checkpoint_path: Path,
    split: SplitName = "val",
    batch_size: int | None = None,
    strict_full_splits: bool | None = None,
    output_path: Path | None = None,
) -> dict[str, Any]:
    """Load a saved checkpoint and evaluate it on the specified dataset split."""
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    ckpt = torch.load(checkpoint_path, map_location=device, weights_only=False)
    cfg = ExperimentConfig(**{
        k: v for k, v in ckpt["config"].items() if k != "in_channels"
    })

    train_stats = (
        TrainBandStats.load(Path(cfg.stats_path)) if cfg.norm_mode == "zscore" else None
    )
    strict = (
        cfg.strict_full_splits if strict_full_splits is None else strict_full_splits
    )
    dataset = DFC2020SegmentationDataset(
        data_dir=Path(cfg.data_dir),
        split=split,
        band_preset=cfg.band_preset,
        norm_mode=cfg.norm_mode,
        train_stats=train_stats,
        clip_max_dn=cfg.clip_max_dn,
        z_clip=cfg.z_clip,
        transform=None,
        strict=strict,
    )
    loader = DataLoader(
        dataset,
        batch_size=batch_size or cfg.batch_size,
        shuffle=False,
        num_workers=cfg.num_workers,
        pin_memory=(device.type == "cuda"),
    )

    model = UNet(
        in_channels=cfg.in_channels,
        num_classes=cfg.num_classes,
        base_channels=cfg.base_channels,
        bilinear=cfg.bilinear,
        dropout=cfg.dropout,
    ).to(device)
    model.load_state_dict(ckpt["model_state_dict"])

    metrics = evaluate_loader(
        model=model,
        loader=loader,
        device=device,
        use_amp=cfg.use_amp,
        num_classes=cfg.num_classes,
        ignore_index=cfg.ignore_index,
    )
    report = {
        "checkpoint": str(checkpoint_path),
        "checkpoint_epoch": ckpt.get("epoch"),
        "split": split,
        "device": str(device),
        "config": cfg.to_dict(),
        "metrics": metrics,
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate a trained DFC2020 checkpoint")
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--split", choices=("val", "test"), default="val")
    parser.add_argument("--batch-size", type=int, default=None)
    parser.add_argument("--strict-full-splits", action="store_true")
    parser.add_argument("--output-path", type=Path, default=None)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = parse_args(argv)
    report = evaluate_checkpoint(
        checkpoint_path=args.checkpoint,
        split=args.split,
        batch_size=args.batch_size,
        strict_full_splits=True if args.strict_full_splits else None,
        output_path=args.output_path,
    )
    m = report["metrics"]
    logger.info(
        "[%s] loss=%.4f mIoU=%.4f OA=%.4f macroF1=%.4f latency=%.2fms/patch peak_vram=%.1fMB",
        args.split,
        m["loss"],
        m["miou"],
        m["overall_accuracy"],
        m["macro_f1"],
        m["ms_per_patch"],
        m["peak_gpu_memory_mb"],
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

