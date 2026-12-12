"""Verification script for genuinely executed CUDA forward & backward passes."""

from __future__ import annotations

import sys
from pathlib import Path

import torch
import torch.nn as nn
from torch.utils.data import DataLoader

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ml.configs.experiment_config import ExperimentConfig
from ml.datasets.dfc2020_dataset import DFC2020SegmentationDataset
from ml.datasets.preprocessing import TrainBandStats
from ml.models.unet import UNet


def verify_config(band_preset: str) -> dict:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if device.type != "cuda":
        raise RuntimeError("CUDA is not available!")

    in_ch = 3 if band_preset == "rgb" else 13
    num_classes = 8
    cfg = ExperimentConfig(
        run_name=f"verify_{band_preset}",
        band_preset=band_preset,
        batch_size=4,
        base_channels=32,
        use_amp=True,
    )

    stats = TrainBandStats.load(Path("data/processed/dfc2020/sample_train_band_stats.json"))
    ds = DFC2020SegmentationDataset(
        data_dir="data/raw/dfc2020",
        split="train",
        band_preset=band_preset,
        norm_mode="zscore",
        train_stats=stats,
        max_samples=4,
    )
    loader = DataLoader(ds, batch_size=4, shuffle=False)
    batch = next(iter(loader))

    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats(device)
    torch.cuda.synchronize(device)

    model = UNet(in_channels=in_ch, num_classes=num_classes, base_channels=32).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3)
    scaler = torch.amp.GradScaler("cuda", enabled=True)
    criterion = nn.CrossEntropyLoss(ignore_index=255)

    images = batch["image"].to(device, non_blocking=True)
    masks = batch["mask"].to(device, non_blocking=True)

    model.train()
    optimizer.zero_grad()

    # Verify devices
    model_devices = {p.device.type for p in model.parameters()}
    input_device = images.device.type
    mask_device = masks.device.type

    # Forward pass inside AMP
    with torch.amp.autocast(device_type="cuda", enabled=True):
        amp_active_in_forward = torch.is_autocast_enabled("cuda")
        logits = model(images)
        loss = criterion(logits, masks)

    # Backward pass with GradScaler
    scaler.scale(loss).backward()
    scaler.unscale_(optimizer)
    grad_norm = float(torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0))
    scaler.step(optimizer)
    scaler.update()
    torch.cuda.synchronize(device)

    # Verify gradients
    all_grads_present = all(p.grad is not None for p in model.parameters() if p.requires_grad)
    all_grads_finite = all(torch.isfinite(p.grad).all() for p in model.parameters() if p.requires_grad)

    alloc_mb = torch.cuda.max_memory_allocated(device) / (1024 * 1024)
    res_mb = torch.cuda.max_memory_reserved(device) / (1024 * 1024)

    return {
        "band_preset": band_preset,
        "in_channels": in_ch,
        "device": str(device),
        "gpu_name": torch.cuda.get_device_name(0),
        "model_parameter_devices": list(model_devices),
        "input_tensor_device": input_device,
        "mask_tensor_device": mask_device,
        "amp_autocast_active": amp_active_in_forward,
        "all_gradients_present": all_grads_present,
        "all_gradients_finite": all_grads_finite,
        "loss_value": round(float(loss.item()), 6),
        "grad_norm": round(grad_norm, 6),
        "peak_allocated_vram_mb": round(alloc_mb, 2),
        "peak_reserved_vram_mb": round(res_mb, 2),
    }


if __name__ == "__main__":
    for preset in ("rgb", "ms13"):
        res = verify_config(preset)
        print(f"=== {preset.upper()} VERIFICATION ===")
        for k, v in res.items():
            print(f"  {k}: {v}")
