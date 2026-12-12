"""Loss functions for semantic segmentation on DFC2020 Sentinel-2 imagery.

Includes numerically stable Multiclass Soft Dice Loss and Compound
(Weighted Cross-Entropy + Soft Dice) loss with strict ignore-index handling
and FP32 precision guarantees under AMP.
"""

from __future__ import annotations

from typing import Sequence
import torch
import torch.nn as nn
import torch.nn.functional as F

from ml.datasets.dfc2020_spec import IGNORE_INDEX, NUM_CLASSES

# Training-only inverse square root class weights derived strictly from 3,156 training patches
# (206,831,616 pixels) in dfc-train-new.csv. Normalized such that mean(w) = 1.0.
# Class order: [0: Forest, 1: Shrubland, 2: Grassland, 3: Wetlands, 4: Croplands,
#               5: Urban/Built-up, 6: Barren, 7: Water]
DFC2020_INV_SQRT_CLASS_WEIGHTS: tuple[float, ...] = (
    0.526,  # Forest (25.67% train support)
    1.094,  # Shrubland (5.94% train support)
    0.843,  # Grassland (10.01% train support)
    1.921,  # Wetlands (1.93% train support - rarest)
    0.595,  # Croplands (20.11% train support)
    0.815,  # Urban/Built-up (10.71% train support)
    1.652,  # Barren (2.61% train support - 2nd rarest)
    0.556,  # Water (23.03% train support)
)


class SoftDiceLoss(nn.Module):
    """Numerically stable multiclass soft Dice loss supporting ignore_index.

    Key Implementation Guarantees:
    1. Logits are cast to float32 before softmax, ensuring high numerical precision
       even when executed inside torch.amp.autocast.
    2. Spatial reductions (sum over batch, height, width) are accumulated in float32.
    3. Pixels marked as ignore_index (255) are strictly masked out from both
       softmax probabilities and one-hot ground-truth encodings.
    4. Batch-level global Dice: Intersections and cardinalities are aggregated across
       the entire mini-batch prior to division. This avoids division-by-zero artifacts
       when individual images in a batch lack rare classes.
    5. Laplace smoothing (default eps=1.0) ensures:
       - If a class is absent from both target and prediction (I=0, U=0):
         DSC = eps / eps = 1.0 -> Loss = 0.0 (no false penalty).
       - If a class is absent from target (Y=0) but predicted (S > 0):
         DSC = eps / (sum(S) + eps) < 1.0 -> Loss > 0.0 (explicit false-positive penalty).
       - If a class is present in target (Y > 0) but omitted (S ~ 0):
         DSC = eps / (sum(Y) + eps) ~ 0.0 -> Loss ~ 1.0 (strong omission penalty).
    """

    def __init__(
        self,
        num_classes: int = NUM_CLASSES,
        ignore_index: int = IGNORE_INDEX,
        smooth: float = 1.0,
        mode: str = "batch",
    ) -> None:
        super().__init__()
        if num_classes <= 1:
            raise ValueError(f"num_classes must be >= 2, got {num_classes}")
        if smooth <= 0.0:
            raise ValueError(f"smooth must be positive, got {smooth}")
        if mode not in ("batch", "image"):
            raise ValueError(f"mode must be 'batch' or 'image', got {mode}")

        self.num_classes = num_classes
        self.ignore_index = ignore_index
        self.smooth = float(smooth)
        self.mode = mode

    def forward(self, logits: torch.Tensor, targets: torch.Tensor) -> torch.Tensor:
        """Compute multiclass soft Dice loss.

        Args:
            logits: Float tensor of shape [B, C, H, W] containing unnormalized class scores.
            targets: Integer tensor of shape [B, H, W] with values in [0, C-1] or ignore_index.

        Returns:
            Scalar tensor containing the mean soft Dice loss across all classes.
        """
        if logits.dim() != 4:
            raise ValueError(f"Expected 4D logits [B, C, H, W], got shape {logits.shape}")
        if targets.dim() != 3:
            raise ValueError(f"Expected 3D targets [B, H, W], got shape {targets.shape}")
        if logits.shape[0] != targets.shape[0] or logits.shape[2:] != targets.shape[1:]:
            raise ValueError(
                f"Dimension mismatch between logits {logits.shape} and targets {targets.shape}"
            )
        if logits.shape[1] != self.num_classes:
            raise ValueError(
                f"Logits channel dim ({logits.shape[1]}) does not match num_classes ({self.num_classes})"
            )

        # 1. Guarantee FP32 precision for probabilities under AMP
        probs = F.softmax(logits.float(), dim=1)  # [B, C, H, W] in float32

        # 2. Build valid pixel mask excluding ignore_index
        valid_mask = (targets != self.ignore_index)  # [B, H, W] bool

        # 3. Safe target mapping for one-hot encoding
        safe_targets = targets.clone()
        safe_targets[~valid_mask] = 0
        one_hot = (
            F.one_hot(safe_targets, num_classes=self.num_classes)
            .permute(0, 3, 1, 2)
            .float()
        )  # [B, C, H, W]

        # 4. Mask probabilities and one-hot targets
        valid_mask_expanded = valid_mask.unsqueeze(1).float()  # [B, 1, H, W]
        probs_valid = probs * valid_mask_expanded
        one_hot_valid = one_hot * valid_mask_expanded

        # 5. Compute intersection and cardinality
        if self.mode == "batch":
            # Batch-level global Dice: aggregate over (B, H, W)
            dims = (0, 2, 3)
            intersection = (probs_valid * one_hot_valid).sum(dim=dims)  # [C]
            cardinality = (probs_valid + one_hot_valid).sum(dim=dims)   # [C]
            dice_c = (2.0 * intersection + self.smooth) / (cardinality + self.smooth)  # [C]
            dice_loss = 1.0 - dice_c.mean()
        else:
            # Per-image Dice: aggregate over (H, W), average over C, then average over B
            dims = (2, 3)
            intersection = (probs_valid * one_hot_valid).sum(dim=dims)  # [B, C]
            cardinality = (probs_valid + one_hot_valid).sum(dim=dims)   # [B, C]
            dice_bc = (2.0 * intersection + self.smooth) / (cardinality + self.smooth)  # [B, C]
            dice_loss = (1.0 - dice_bc).mean()

        return dice_loss


class CompoundLoss(nn.Module):
    """Compound loss combining (Weighted) Cross-Entropy and Soft Dice Loss.

    L_total = alpha * L_CE + beta * L_Dice

    CrossEntropyLoss uses reduction='mean'. When class weights are provided,
    PyTorch normalizes by the sum of weights of non-ignored pixels in the batch,
    maintaining a stable loss scale comparable to unweighted Cross-Entropy.
    """

    def __init__(
        self,
        num_classes: int = NUM_CLASSES,
        ignore_index: int = IGNORE_INDEX,
        ce_weights: Sequence[float] | torch.Tensor | None = None,
        dice_smooth: float = 1.0,
        dice_mode: str = "batch",
        alpha_ce: float = 1.0,
        beta_dice: float = 1.0,
    ) -> None:
        super().__init__()
        self.num_classes = num_classes
        self.ignore_index = ignore_index
        self.alpha_ce = float(alpha_ce)
        self.beta_dice = float(beta_dice)

        if ce_weights is not None:
            if not isinstance(ce_weights, torch.Tensor):
                ce_weights_t = torch.tensor(ce_weights, dtype=torch.float32)
            else:
                ce_weights_t = ce_weights.float()
            if ce_weights_t.shape[0] != num_classes:
                raise ValueError(
                    f"Expected {num_classes} weights, got {ce_weights_t.shape[0]}"
                )
            self.register_buffer("ce_weights", ce_weights_t)
        else:
            self.ce_weights = None

        self.ce_loss = nn.CrossEntropyLoss(
            weight=self.ce_weights, ignore_index=ignore_index, reduction="mean"
        )
        self.dice_loss = SoftDiceLoss(
            num_classes=num_classes,
            ignore_index=ignore_index,
            smooth=dice_smooth,
            mode=dice_mode,
        )

    def forward(
        self, logits: torch.Tensor, targets: torch.Tensor
    ) -> tuple[torch.Tensor, dict[str, float]]:
        """Compute compound loss and individual sub-loss metrics.

        Returns:
            (total_loss, loss_dict) where loss_dict contains float scalar values
            for 'loss_total', 'loss_ce', and 'loss_dice'.
        """
        ce = self.ce_loss(logits, targets)
        dice = self.dice_loss(logits, targets)
        total = self.alpha_ce * ce + self.beta_dice * dice

        metrics = {
            "loss_total": float(total.item()),
            "loss_ce": float(ce.item()),
            "loss_dice": float(dice.item()),
        }
        return total, metrics
