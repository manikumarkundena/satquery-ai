"""Verification script for Compound Loss balance, CUDA/AMP execution, and gradient contribution analysis."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import torch
import torch.nn as nn

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ml.datasets.dfc2020_dataset import DFC2020SegmentationDataset
from ml.datasets.preprocessing import TrainBandStats
from ml.models.unet import UNet
from ml.training.losses import (
    DFC2020_INV_SQRT_CLASS_WEIGHTS,
    CompoundLoss,
    SoftDiceLoss,
)


def _flatten_grads(model: nn.Module) -> torch.Tensor:
    grads = [p.grad.detach().flatten() for p in model.parameters() if p.grad is not None]
    return torch.cat(grads) if grads else torch.tensor([], device="cuda")


def evaluate_gradient_balance(
    model: nn.Module,
    images: torch.Tensor,
    targets: torch.Tensor,
    use_amp: bool = True,
    ce_weights: torch.Tensor | None = None,
    alpha: float = 1.0,
    beta: float = 1.0,
) -> dict[str, float]:
    device = images.device

    # Clean zero grad
    model.zero_grad(set_to_none=True)

    # 1. Forward pass
    with torch.amp.autocast("cuda", enabled=use_amp):
        logits = model(images)
        ce_loss_fn = nn.CrossEntropyLoss(weight=ce_weights, ignore_index=255)
        dice_loss_fn = SoftDiceLoss(num_classes=8, ignore_index=255, smooth=1.0, mode="batch")

        loss_ce = ce_loss_fn(logits, targets)
        loss_dice = dice_loss_fn(logits, targets)
        loss_total = alpha * loss_ce + beta * loss_dice

    # 2. Check loss finitude
    assert torch.isfinite(loss_ce).item(), "CE loss is not finite"
    assert torch.isfinite(loss_dice).item(), "Dice loss is not finite"
    assert torch.isfinite(loss_total).item(), "Total loss is not finite"

    # 3. Compute gradients for CE alone
    model.zero_grad(set_to_none=True)
    loss_ce.backward(retain_graph=True)
    g_ce = _flatten_grads(model).clone()
    norm_ce = float(g_ce.norm(2).item())

    # 4. Compute gradients for Dice alone
    model.zero_grad(set_to_none=True)
    loss_dice.backward(retain_graph=True)
    g_dice = _flatten_grads(model).clone()
    norm_dice = float(g_dice.norm(2).item())

    # 5. Compute gradients for Total loss
    model.zero_grad(set_to_none=True)
    loss_total.backward()
    g_total = _flatten_grads(model).clone()
    norm_total = float(g_total.norm(2).item())

    # 6. Analyze gradient balance
    dot_prod = float(torch.dot(g_ce, g_dice).item())
    cos_sim = dot_prod / (norm_ce * norm_dice + 1e-12)
    grad_norm_ratio = norm_dice / (norm_ce + 1e-12)

    return {
        "loss_total": round(float(loss_total.item()), 4),
        "loss_ce": round(float(loss_ce.item()), 4),
        "loss_dice": round(float(loss_dice.item()), 4),
        "loss_ratio_dice_to_ce": round(float(loss_dice.item()) / (float(loss_ce.item()) + 1e-6), 4),
        "grad_norm_ce": round(norm_ce, 4),
        "grad_norm_dice": round(norm_dice, 4),
        "grad_norm_total": round(norm_total, 4),
        "grad_norm_ratio_dice_to_ce": round(grad_norm_ratio, 4),
        "grad_cosine_similarity": round(cos_sim, 4),
    }


def run_balance_audit() -> dict[str, dict]:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if device.type != "cuda":
        raise RuntimeError("CUDA is required for this balance verification")

    # Load 13-band training stats and dataset
    stats = TrainBandStats.load(_REPO_ROOT / "data" / "processed" / "dfc2020" / "train_band_stats.json")
    ds = DFC2020SegmentationDataset(
        data_dir=_REPO_ROOT / "data" / "raw" / "dfc2020",
        split="train",
        band_preset="ms13",
        norm_mode="zscore",
        train_stats=stats,
        max_samples=8,
    )

    loader = torch.utils.data.DataLoader(ds, batch_size=4, shuffle=False)
    batch = next(iter(loader))

    images = batch["image"].to(device)
    targets = batch["mask"].to(device)

    # Instantiate MS13 UNet
    torch.manual_seed(42)
    model = UNet(in_channels=13, num_classes=8, base_channels=32, bilinear=True).to(device)
    model.train()

    # Weights tensor on CUDA
    weights_tensor = torch.tensor(DFC2020_INV_SQRT_CLASS_WEIGHTS, device=device, dtype=torch.float32)

    # 1. Config 2: Unweighted CE + Dice (MS13-A)
    print("\n--- Auditing Config 2: Unweighted CE + Dice (MS13-A) ---")
    res_unweighted = evaluate_gradient_balance(
        model=model,
        images=images,
        targets=targets,
        use_amp=True,
        ce_weights=None,
        alpha=1.0,
        beta=1.0,
    )

    # 2. Config 3: Weighted CE + Dice (MS13-B)
    print("--- Auditing Config 3: Weighted CE + Dice (MS13-B) ---")
    res_weighted = evaluate_gradient_balance(
        model=model,
        images=images,
        targets=targets,
        use_amp=True,
        ce_weights=weights_tensor,
        alpha=1.0,
        beta=1.0,
    )

    # 3. Edge-Case: Ignore-index (255) robustness check
    print("--- Auditing Ignore-Index (255) under AMP ---")
    targets_with_ignore = targets.clone()
    targets_with_ignore[:, :32, :32] = 255  # inject 255 into 1/64 of the batch
    res_ignore = evaluate_gradient_balance(
        model=model,
        images=images,
        targets=targets_with_ignore,
        use_amp=True,
        ce_weights=weights_tensor,
        alpha=1.0,
        beta=1.0,
    )

    report = {
        "ms13_a_unweighted_ce_dice": res_unweighted,
        "ms13_b_weighted_ce_dice": res_weighted,
        "ms13_b_with_ignore_pixels": res_ignore,
    }
    return report


if __name__ == "__main__":
    report = run_balance_audit()
    print("\n" + "=" * 60)
    print("GRADIENT BALANCE AUDIT REPORT:")
    print(json.dumps(report, indent=2))
    print("=" * 60)
