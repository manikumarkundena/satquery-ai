"""Post-hoc confidence calibration (E5) and reliability / risk-coverage evaluation.

Motivated directly by the Phase IV 986-patch validation audit showing that weighted
Cross-Entropy + Soft Dice produces class-asymmetric overconfidence (+16.44 pp on Wetlands,
+12.66 pp on Barren, -9.68 pp on Croplands), where scalar temperature scaling worsens ECE.

Implements:
- CalibrationMetrics: 15-bin ECE, NLL, multiclass Brier score, per-class reliability curves,
  and Risk-Coverage (coverage vs. accuracy under confidence thresholding).
- ScalarTemperatureScaler (baseline reference)
- ClassWiseVectorCalibrator (per-class scale + bias fitted via L-BFGS on a dedicated
  calibration partition isolated from model selection and untouched final test data).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from ml.datasets.dfc2020_spec import CLASS_NAMES, NUM_CLASSES


@dataclass
class CalibrationReport:
    """Comprehensive calibration and uncertainty-filtering report."""

    method: str
    num_pixels: int
    ece_15bin: float
    nll: float
    brier_score: float
    mean_confidence: float
    overall_accuracy: float
    reliability_bins: list[dict[str, float | int]]
    per_class_calibration: list[dict[str, float | int | str]]
    risk_coverage_curve: list[dict[str, float]]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_calibration_report(
    logits_nc: torch.Tensor,
    targets_n: torch.Tensor,
    *,
    method: str = "uncalibrated",
    num_bins: int = 15,
    thresholds: tuple[float, ...] = (0.0, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90),
) -> CalibrationReport:
    """Compute ECE, NLL, Brier score, reliability bins, per-class precision vs conf, and risk-coverage."""
    logits = logits_nc.detach().float()
    targets = targets_n.detach().long()
    n = int(targets.numel())
    if n == 0:
        raise ValueError("Cannot compute calibration metrics on zero valid pixels.")

    log_probs = F.log_softmax(logits, dim=-1)
    probs = torch.exp(log_probs)
    conf, preds = probs.max(dim=-1)
    correct = (preds == targets).float()

    ar = torch.arange(n, device=logits.device)
    nll = float(-log_probs[ar, targets].mean().item())
    p_y = probs[ar, targets]
    brier = float(((probs * probs).sum(dim=-1) - 2.0 * p_y + 1.0).mean().item())

    # 15-bin ECE & reliability diagram
    bins = torch.clamp((conf * num_bins).long(), 0, num_bins - 1)
    ece = 0.0
    rel_bins: list[dict[str, float | int]] = []
    for b in range(num_bins):
        mask = bins == b
        cnt = int(mask.sum().item())
        lo = round(b / num_bins, 4)
        hi = round((b + 1) / num_bins, 4)
        if cnt == 0:
            rel_bins.append({"bin": b, "low": lo, "high": hi, "count": 0, "avg_conf": 0.0, "avg_acc": 0.0})
            continue
        avg_c = float(conf[mask].mean().item())
        avg_a = float(correct[mask].mean().item())
        ece += (cnt / n) * abs(avg_a - avg_c)
        rel_bins.append(
            {
                "bin": b,
                "low": lo,
                "high": hi,
                "count": cnt,
                "avg_conf": round(avg_c, 5),
                "avg_acc": round(avg_a, 5),
            }
        )

    # Per-class calibration gap (mean predicted confidence vs empirical precision)
    per_cls: list[dict[str, float | int | str]] = []
    for c in range(min(NUM_CLASSES, logits.size(-1))):
        m = preds == c
        cnt = int(m.sum().item())
        if cnt == 0:
            per_cls.append(
                {
                    "class_id": c,
                    "class_name": CLASS_NAMES[c],
                    "predicted_pixels": 0,
                    "mean_confidence": 0.0,
                    "empirical_precision": 0.0,
                    "overconfidence_gap": 0.0,
                }
            )
            continue
        mc = float(conf[m].mean().item())
        ep = float(correct[m].mean().item())
        per_cls.append(
            {
                "class_id": c,
                "class_name": CLASS_NAMES[c],
                "predicted_pixels": cnt,
                "mean_confidence": round(mc, 4),
                "empirical_precision": round(ep, 4),
                "overconfidence_gap": round(mc - ep, 4),
            }
        )

    # Risk-Coverage curve (coverage vs accuracy under confidence thresholding)
    rc_curve: list[dict[str, float]] = []
    for thr in thresholds:
        keep = conf >= thr
        k_cnt = int(keep.sum().item())
        cov = k_cnt / n
        acc_kept = float(correct[keep].mean().item()) if k_cnt > 0 else 0.0
        rc_curve.append(
            {
                "confidence_threshold": thr,
                "coverage": round(cov, 4),
                "accuracy_on_retained": round(acc_kept, 4),
                "error_rate_on_retained": round(1.0 - acc_kept, 4) if k_cnt > 0 else 0.0,
            }
        )

    return CalibrationReport(
        method=method,
        num_pixels=n,
        ece_15bin=round(ece, 5),
        nll=round(nll, 5),
        brier_score=round(brier, 5),
        mean_confidence=round(float(conf.mean().item()), 5),
        overall_accuracy=round(float(correct.mean().item()), 5),
        reliability_bins=rel_bins,
        per_class_calibration=per_cls,
        risk_coverage_curve=rc_curve,
    )


class ScalarTemperatureScaler(nn.Module):
    """Single scalar temperature T > 0 (preserves argmax predictions identically)."""

    def __init__(self) -> None:
        super().__init__()
        self.log_temp = nn.Parameter(torch.zeros(1))

    def forward(self, logits: torch.Tensor) -> torch.Tensor:
        temp = torch.exp(self.log_temp).clamp(0.1, 10.0)
        return logits / temp

    def fit(self, logits_nc: torch.Tensor, targets_n: torch.Tensor, max_iter: int = 50) -> float:
        """Fit scalar T on dedicated calibration logits via L-BFGS minimizing NLL."""
        device = logits_nc.device
        self.to(device)
        opt = torch.optim.LBFGS([self.log_temp], lr=0.1, max_iter=max_iter)

        def closure() -> torch.Tensor:
            opt.zero_grad()
            loss = F.cross_entropy(self.forward(logits_nc), targets_n)
            loss.backward()
            return loss

        opt.step(closure)
        return round(float(torch.exp(self.log_temp).item()), 4)


class ClassWiseVectorCalibrator(nn.Module):
    """Class-wise vector scaling (per-class scale + bias) addressing asymmetric class overconfidence.

    NOTE: Because per-class bias can shift argmax boundaries, callers MUST evaluate both
    calibration metrics (ECE, NLL, Brier) and segmentation mIoU on an independent held-out split
    before enabling bias terms in production. Setting fit_bias=False preserves argmax ranking
    only when scales are equal; fit_bias=True corrects weighted-CE class logit priors.
    """

    def __init__(self, num_classes: int = NUM_CLASSES, fit_bias: bool = True) -> None:
        super().__init__()
        self.num_classes = num_classes
        self.fit_bias = fit_bias
        self.log_scales = nn.Parameter(torch.zeros(num_classes))
        self.biases = nn.Parameter(torch.zeros(num_classes), requires_grad=fit_bias)

    def forward(self, logits: torch.Tensor) -> torch.Tensor:
        scales = torch.exp(self.log_scales).clamp(0.2, 5.0)
        if logits.ndim == 4:
            return logits * scales[None, :, None, None] + self.biases[None, :, None, None]
        return logits * scales[None, :] + self.biases[None, :]

    def fit(
        self,
        logits_nc: torch.Tensor,
        targets_n: torch.Tensor,
        *,
        l2_reg: float = 1e-3,
        max_iter: int = 80,
    ) -> dict[str, Any]:
        """Fit class-wise scales and biases on dedicated calibration logits via L-BFGS."""
        device = logits_nc.device
        self.to(device)
        params = [p for p in self.parameters() if p.requires_grad]
        opt = torch.optim.LBFGS(params, lr=0.1, max_iter=max_iter)

        def closure() -> torch.Tensor:
            opt.zero_grad()
            scaled = self.forward(logits_nc)
            nll = F.cross_entropy(scaled, targets_n)
            reg = l2_reg * (
                torch.sum(self.log_scales ** 2) + torch.sum(self.biases ** 2)
            )
            loss = nll + reg
            loss.backward()
            return loss

        opt.step(closure)
        return {
            "scales": [round(float(x), 4) for x in torch.exp(self.log_scales).detach().cpu().tolist()],
            "biases": [round(float(x), 4) for x in self.biases.detach().cpu().tolist()],
            "fit_bias": self.fit_bias,
        }

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "num_classes": self.num_classes,
            "fit_bias": self.fit_bias,
            "log_scales": self.log_scales.detach().cpu().tolist(),
            "biases": self.biases.detach().cpu().tolist(),
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return path
