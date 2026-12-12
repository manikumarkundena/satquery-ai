"""Unit tests for Multiclass Soft Dice Loss and Compound Loss."""

from __future__ import annotations

import unittest
import torch
import torch.nn.functional as F

from ml.training.losses import (
    DFC2020_INV_SQRT_CLASS_WEIGHTS,
    CompoundLoss,
    SoftDiceLoss,
)


class TestLossFunctions(unittest.TestCase):
    """Test suite for segmentation loss functions."""

    def setUp(self) -> None:
        torch.manual_seed(42)
        self.num_classes = 8
        self.ignore_index = 255
        self.B, self.H, self.W = 2, 32, 32

    def test_soft_dice_perfect_prediction(self) -> None:
        """A near-perfect prediction should yield Dice loss very close to 0."""
        loss_fn = SoftDiceLoss(num_classes=self.num_classes, ignore_index=self.ignore_index)
        targets = torch.randint(0, self.num_classes, (self.B, self.H, self.W))
        # High confidence in the correct class
        one_hot = F.one_hot(targets, num_classes=self.num_classes).permute(0, 3, 1, 2).float()
        logits = one_hot * 50.0 - (1.0 - one_hot) * 50.0

        loss = loss_fn(logits, targets)
        self.assertTrue(torch.isfinite(loss))
        self.assertLess(float(loss.item()), 0.05)

    def test_soft_dice_ignore_index_handling(self) -> None:
        """Ignore index pixels must be masked out and not cause IndexError."""
        loss_fn = SoftDiceLoss(num_classes=self.num_classes, ignore_index=self.ignore_index)
        targets = torch.randint(0, self.num_classes, (self.B, self.H, self.W))
        # Set half the pixels to ignore_index
        targets[:, :16, :] = self.ignore_index
        logits = torch.randn(self.B, self.num_classes, self.H, self.W, requires_grad=True)

        loss = loss_fn(logits, targets)
        self.assertTrue(torch.isfinite(loss))
        loss.backward()
        self.assertIsNotNone(logits.grad)
        self.assertTrue(torch.isfinite(logits.grad).all())

    def test_soft_dice_absent_class_behavior(self) -> None:
        """Classes absent from both target and prediction should have DSC=1.0 and 0 penalty."""
        loss_fn = SoftDiceLoss(num_classes=self.num_classes, ignore_index=self.ignore_index, smooth=1.0)
        # Target contains only class 0 and 1 (classes 2..7 absent)
        targets = torch.randint(0, 2, (self.B, self.H, self.W))
        one_hot = F.one_hot(targets, num_classes=self.num_classes).permute(0, 3, 1, 2).float()
        logits = one_hot * 50.0 - (1.0 - one_hot) * 50.0

        loss = loss_fn(logits, targets)
        # Loss should be very close to 0 because present classes match and absent classes have DSC=1.0
        self.assertLess(float(loss.item()), 0.05)

    def test_soft_dice_false_positive_penalty_on_absent_class(self) -> None:
        """When a class is absent in target but predicted by model, it must incur a penalty."""
        loss_fn = SoftDiceLoss(num_classes=self.num_classes, ignore_index=self.ignore_index, smooth=1.0)
        # Target only has class 0
        targets = torch.zeros(self.B, self.H, self.W, dtype=torch.long)

        # Logits predict class 0 perfectly
        one_hot_0 = F.one_hot(targets, num_classes=self.num_classes).permute(0, 3, 1, 2).float()
        logits_clean = one_hot_0 * 50.0 - (1.0 - one_hot_0) * 50.0
        loss_clean = loss_fn(logits_clean, targets)

        # Logits erroneously predict class 3 (Wetlands) on half the pixels
        logits_fp = logits_clean.clone()
        logits_fp[:, 3, :16, :] = 100.0
        loss_fp = loss_fn(logits_fp, targets)

        # Loss with false positives must be strictly greater than clean loss
        self.assertGreater(float(loss_fp.item()), float(loss_clean.item()) + 0.1)

    def test_compound_loss_components_and_gradients(self) -> None:
        """CompoundLoss should return total and sub-losses, and produce finite gradients."""
        loss_fn = CompoundLoss(
            num_classes=self.num_classes,
            ignore_index=self.ignore_index,
            ce_weights=DFC2020_INV_SQRT_CLASS_WEIGHTS,
            alpha_ce=1.0,
            beta_dice=1.0,
        )
        targets = torch.randint(0, self.num_classes, (self.B, self.H, self.W))
        targets[0, 0, 0] = self.ignore_index
        logits = torch.randn(self.B, self.num_classes, self.H, self.W, requires_grad=True)

        total_loss, metrics = loss_fn(logits, targets)

        self.assertIn("loss_total", metrics)
        self.assertIn("loss_ce", metrics)
        self.assertIn("loss_dice", metrics)
        self.assertAlmostEqual(
            metrics["loss_total"], metrics["loss_ce"] + metrics["loss_dice"], places=5
        )

        total_loss.backward()
        self.assertIsNotNone(logits.grad)
        self.assertTrue(torch.isfinite(logits.grad).all())
        self.assertGreater(float(logits.grad.norm().item()), 0.0)

    def test_class_weights_length_and_ordering(self) -> None:
        """Class weights must have exactly 8 elements with Wetlands having the highest weight."""
        self.assertEqual(len(DFC2020_INV_SQRT_CLASS_WEIGHTS), 8)
        # Class 3 (Wetlands) is the rarest class and should have the highest weight
        self.assertEqual(
            max(DFC2020_INV_SQRT_CLASS_WEIGHTS), DFC2020_INV_SQRT_CLASS_WEIGHTS[3]
        )
        # Class 0 (Forest) is the most frequent and should have the lowest weight
        self.assertEqual(
            min(DFC2020_INV_SQRT_CLASS_WEIGHTS), DFC2020_INV_SQRT_CLASS_WEIGHTS[0]
        )


if __name__ == "__main__":
    unittest.main()
