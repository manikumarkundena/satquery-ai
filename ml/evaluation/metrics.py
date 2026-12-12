"""Semantic segmentation metrics excluding ignored pixels."""

from __future__ import annotations

from typing import Any, Sequence
import numpy as np

from ml.datasets.dfc2020_spec import CLASS_NAMES, IGNORE_INDEX, NUM_CLASSES


class SegmentationMetricAccumulator:
    """Streaming confusion-matrix accumulator for semantic segmentation."""

    def __init__(
        self,
        num_classes: int = NUM_CLASSES,
        ignore_index: int = IGNORE_INDEX,
        class_names: Sequence[str] = CLASS_NAMES,
    ) -> None:
        if len(class_names) != num_classes:
            raise ValueError(
                f"Expected {num_classes} class names, got {len(class_names)}"
            )
        self.num_classes = num_classes
        self.ignore_index = ignore_index
        self.class_names = tuple(class_names)
        self.confusion_matrix = np.zeros((num_classes, num_classes), dtype=np.int64)
        self.ignored_pixels = 0
        self.total_pixels = 0

    def update(self, preds: np.ndarray, targets: np.ndarray) -> None:
        """Accumulate batch predictions [B, H, W] or [H, W] and targets."""
        if preds.shape != targets.shape:
            raise ValueError(f"Shape mismatch: preds={preds.shape}, targets={targets.shape}")

        preds_flat = preds.reshape(-1)
        targets_flat = targets.reshape(-1)
        self.total_pixels += int(targets_flat.size)

        valid_mask = (
            (targets_flat != self.ignore_index)
            & (targets_flat >= 0)
            & (targets_flat < self.num_classes)
        )
        self.ignored_pixels += int(targets_flat.size - valid_mask.sum())

        if not np.any(valid_mask):
            return

        t = targets_flat[valid_mask].astype(np.int64, copy=False)
        p = preds_flat[valid_mask].astype(np.int64, copy=False)
        valid_pred = (p >= 0) & (p < self.num_classes)
        if not np.all(valid_pred):
            t = t[valid_pred]
            p = p[valid_pred]

        indices = t * self.num_classes + p
        cm_batch = np.bincount(indices, minlength=self.num_classes * self.num_classes)
        self.confusion_matrix += cm_batch.reshape(self.num_classes, self.num_classes)

    def compute(self) -> dict[str, Any]:
        cm = self.confusion_matrix
        total_valid = int(cm.sum())
        tp = np.diag(cm).astype(np.float64)
        fp = cm.sum(axis=0).astype(np.float64) - tp
        fn = cm.sum(axis=1).astype(np.float64) - tp
        support = cm.sum(axis=1).astype(np.int64)
        pred_count = cm.sum(axis=0).astype(np.int64)

        union = tp + fp + fn
        iou = np.where(union > 0, tp / np.maximum(union, 1.0), np.nan)
        precision = np.where((tp + fp) > 0, tp / np.maximum(tp + fp, 1.0), np.nan)
        recall = np.where((tp + fn) > 0, tp / np.maximum(tp + fn, 1.0), np.nan)
        f1_denom = 2.0 * tp + fp + fn
        f1 = np.where(f1_denom > 0, (2.0 * tp) / np.maximum(f1_denom, 1.0), np.nan)

        overall_acc = float(tp.sum() / total_valid) if total_valid > 0 else 0.0
        miou = float(np.nanmean(iou)) if not np.all(np.isnan(iou)) else 0.0
        macro_precision = (
            float(np.nanmean(precision)) if not np.all(np.isnan(precision)) else 0.0
        )
        macro_recall = float(np.nanmean(recall)) if not np.all(np.isnan(recall)) else 0.0
        macro_f1 = float(np.nanmean(f1)) if not np.all(np.isnan(f1)) else 0.0

        per_class: dict[str, dict[str, Any]] = {}
        for idx, name in enumerate(self.class_names):
            sup_px = int(support[idx])
            per_class[name] = {
                "class_id": idx,
                "iou": None if np.isnan(iou[idx]) else round(float(iou[idx]), 6),
                "precision": (
                    None if np.isnan(precision[idx]) else round(float(precision[idx]), 6)
                ),
                "recall": None if np.isnan(recall[idx]) else round(float(recall[idx]), 6),
                "f1": None if np.isnan(f1[idx]) else round(float(f1[idx]), 6),
                "support_pixels": sup_px,
                "support_pct": round(100.0 * sup_px / max(1, total_valid), 4),
                "predicted_pixels": int(pred_count[idx]),
            }

        return {
            "overall_accuracy": round(overall_acc, 6),
            "miou": round(miou, 6),
            "macro_precision": round(macro_precision, 6),
            "macro_recall": round(macro_recall, 6),
            "macro_f1": round(macro_f1, 6),
            "valid_pixels": total_valid,
            "ignored_pixels": int(self.ignored_pixels),
            "total_pixels": int(self.total_pixels),
            "classes_with_union_support": int(np.sum(~np.isnan(iou))),
            "classes_with_gt_support": int(np.sum(support > 0)),
            "per_class": per_class,
            "confusion_matrix": cm.tolist(),
        }

