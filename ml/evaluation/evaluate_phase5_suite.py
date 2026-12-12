"""Phase V Robustness Evaluation Matrix & E5 Out-of-Fold Calibration Suite.

Scientific controls:
- Evaluates E0 (locked optical) and E1–E4 on the exact frozen val_select (690 patches)
  under clear-sky, optical-only, SAR-only, and deterministic 30% & 60% simulated optical
  cloud occlusion (using identical per-patch seeded cloud masks across all models).
- Executes E5 post-hoc calibration strictly inside the isolated val_cal (296 patches) using
  4-fold out-of-fold cross-validation so calibration metrics (ECE, NLL, Brier, reliability,
  risk-coverage, and mIoU delta) are strictly out-of-fold.
- Never touches dfc-test-new.csv (enforced via allow_test_split=False).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import time
from typing import Any

import numpy as np
import torch
from torch.utils.data import DataLoader

from ml.datasets.dfc2020_spec import CLASS_NAMES, IGNORE_INDEX, NUM_CLASSES
from ml.datasets.multimodal_dataset import (
    DFC2020MultimodalDataset,
    SARTrainStats,
    generate_synthetic_cloud_mask,
)
from ml.datasets.preprocessing import TrainBandStats
from ml.evaluation.calibration import (
    ClassWiseVectorCalibrator,
    ScalarTemperatureScaler,
    compute_calibration_report,
)
from ml.evaluation.metrics import SegmentationMetricAccumulator
from ml.models.multimodal_unet import ExperimentArch, build_multimodal_model


def _deterministic_cloud_mask(filename: str, coverage: float, h: int = 256, w: int = 256) -> np.ndarray:
    """Reproducible synthetic cloud mask per (filename, coverage) identical across all models."""
    seed_bytes = hashlib.sha256(f"{filename}|{coverage:.2f}".encode("utf-8")).digest()
    seed_int = int.from_bytes(seed_bytes[:8], "little") % (2**32)
    return generate_synthetic_cloud_mask(h, w, coverage_fraction=coverage, rng=np.random.default_rng(seed_int))


def _load_model_checkpoint(
    arch: ExperimentArch,
    checkpoint_path: Path,
    device: torch.device,
) -> tuple[torch.nn.Module, int]:
    ckpt = torch.load(checkpoint_path, map_location=device, weights_only=False)
    model = build_multimodal_model(
        arch,
        optical_channels=13,
        sar_channels=3,
        num_classes=NUM_CLASSES,
        base_channels=32,
        sar_base_channels=16,
        bilinear=True,
        dropout=0.0,
    ).to(device)
    model.load_state_dict(ckpt["model_state_dict"])
    model.eval()
    params = sum(p.numel() for p in model.parameters() if p.requires_grad)
    return model, params


@torch.no_grad()
def evaluate_condition(
    model: torch.nn.Module,
    arch: ExperimentArch,
    loader: DataLoader,
    device: torch.device,
    condition: str,
) -> dict[str, Any]:
    """Evaluate a model under one controlled stress condition on val_select (690)."""
    acc = SegmentationMetricAccumulator(num_classes=NUM_CLASSES, ignore_index=IGNORE_INDEX)
    torch.cuda.reset_peak_memory_stats(device)
    t0 = time.perf_counter()
    n_samples = 0

    for batch in loader:
        opt = batch["optical"].to(device, non_blocking=True)
        sar = batch["sar"].to(device, non_blocking=True)
        ov = batch["opt_valid"].to(device, non_blocking=True)
        sv = batch["sar_valid"].to(device, non_blocking=True)
        masks = batch["mask"].numpy()
        fnames = batch["filename"]
        bs, _, h, w = opt.shape

        if condition == "optical_only":
            sar = torch.zeros_like(sar)
            sv = torch.zeros_like(sv)
        elif condition == "sar_only":
            opt = torch.zeros_like(opt)
            ov = torch.zeros_like(ov)
        elif condition in ("sim_cloud_30pct", "sim_cloud_60pct"):
            cov = 0.30 if condition == "sim_cloud_30pct" else 0.60
            keep_list = [
                (~_deterministic_cloud_mask(str(fn), cov, h, w)).astype(np.float32)
                for fn in fnames
            ]
            keep = torch.from_numpy(np.stack(keep_list, axis=0)).unsqueeze(1).to(device)
            opt = opt * keep
            ov = ov * keep

        with torch.amp.autocast(device_type=device.type, enabled=device.type == "cuda"):
            logits = model(opt) if arch == "e0_optical" else model(optical=opt, sar=sar, opt_valid=ov, sar_valid=sv)
        preds = torch.argmax(logits, dim=1).cpu().numpy()
        acc.update(preds, masks)
        n_samples += bs

    if device.type == "cuda":
        torch.cuda.synchronize()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    metrics = acc.compute()
    metrics["condition"] = condition
    metrics["num_patches"] = n_samples
    metrics["infer_ms_per_patch"] = round(elapsed_ms / max(n_samples, 1), 3)
    metrics["peak_vram_mb"] = round(torch.cuda.max_memory_reserved(device) / (1024 * 1024), 1) if device.type == "cuda" else 0.0
    return metrics


def run_robustness_matrix(
    model_specs: list[dict[str, Any]],
    *,
    data_dir: Path = Path("data/raw/dfc2020"),
    val_select_manifest: Path = Path("data/processed/dfc2020/manifests/dfc-val-select-690.csv"),
    optical_stats_path: Path = Path("data/processed/dfc2020/train_band_stats.json"),
    sar_stats_path: Path = Path("data/processed/dfc2020/train_sar_stats.json"),
) -> dict[str, Any]:
    """Run controlled clear-sky, single-sensor, and simulated-cloud robustness evaluations."""
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    opt_stats = TrainBandStats.load(optical_stats_path)
    sar_stats = SARTrainStats.load(sar_stats_path)
    ds = DFC2020MultimodalDataset(
        data_dir=data_dir,
        split="val",
        optical_stats=opt_stats,
        sar_stats=sar_stats,
        include_sar_ratio=True,
        manifest_path=val_select_manifest,
        allow_test_split=False,
    )
    loader = DataLoader(ds, batch_size=4, shuffle=False, num_workers=2, pin_memory=device.type == "cuda")

    results: dict[str, Any] = {
        "eval_manifest": str(val_select_manifest),
        "num_patches": len(ds),
        "note": "Simulated 30% and 60% cloud masks are deterministic synthetic optical occlusions (identical per-patch masks across models) and do NOT represent verified real atmospheric clouds.",
        "models": {},
    }

    for spec in model_specs:
        exp_id = spec["exp_id"]
        arch: ExperimentArch = spec["arch"]
        ckpt_p = Path(spec["checkpoint"])
        conditions: list[str] = spec["conditions"]
        model, params = _load_model_checkpoint(arch, ckpt_p, device)
        model_res: dict[str, Any] = {
            "arch": arch,
            "checkpoint": str(ckpt_p),
            "parameters": params,
            "conditions": {},
        }
        for cond in conditions:
            m = evaluate_condition(model, arch, loader, device, cond)
            model_res["conditions"][cond] = m
            print(
                f"  [{exp_id}] {cond:16s} | mIoU={m['miou']*100:5.2f}% | F1={m['macro_f1']*100:5.2f}% | "
                f"OA={m['overall_accuracy']*100:5.2f}% | {m['infer_ms_per_patch']:.2f} ms/patch",
                flush=True,
            )
        results["models"][exp_id] = model_res
        del model
        if device.type == "cuda":
            torch.cuda.empty_cache()

    return results


@torch.no_grad()
def _collect_cal_fold_logits(
    model: torch.nn.Module,
    arch: ExperimentArch,
    loader: DataLoader,
    device: torch.device,
    subsample_stride: int = 8,
) -> tuple[list[torch.Tensor], list[torch.Tensor]]:
    """Collect per-patch subsampled valid logits [N_i, 8] and targets [N_i] on CPU for OOF calibration."""
    patch_logits: list[torch.Tensor] = []
    patch_targets: list[torch.Tensor] = []
    for batch in loader:
        opt = batch["optical"].to(device, non_blocking=True)
        sar = batch["sar"].to(device, non_blocking=True)
        ov = batch["opt_valid"].to(device, non_blocking=True)
        sv = batch["sar_valid"].to(device, non_blocking=True)
        masks = batch["mask"]
        with torch.amp.autocast(device_type=device.type, enabled=device.type == "cuda"):
            logits = model(opt) if arch == "e0_optical" else model(optical=opt, sar=sar, opt_valid=ov, sar_valid=sv)
        logits_cpu = logits.float().cpu()
        for i in range(logits_cpu.size(0)):
            m = masks[i]
            l_hwc = logits_cpu[i].permute(1, 2, 0)  # [H, W, 8]
            valid = m != IGNORE_INDEX
            lv = l_hwc[valid][::subsample_stride]
            tv = m[valid][::subsample_stride]
            patch_logits.append(lv)
            patch_targets.append(tv)
    return patch_logits, patch_targets


def run_e5_oof_calibration(
    exp_id: str,
    arch: ExperimentArch,
    checkpoint_path: Path,
    *,
    data_dir: Path = Path("data/raw/dfc2020"),
    val_cal_manifest: Path = Path("data/processed/dfc2020/manifests/dfc-val-cal-296.csv"),
    optical_stats_path: Path = Path("data/processed/dfc2020/train_band_stats.json"),
    sar_stats_path: Path = Path("data/processed/dfc2020/train_sar_stats.json"),
    num_folds: int = 4,
    save_calibrator_path: Path | None = None,
) -> dict[str, Any]:
    """Run strictly out-of-fold (4-fold) post-hoc calibration inside isolated val_cal (296 patches)."""
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    opt_stats = TrainBandStats.load(optical_stats_path)
    sar_stats = SARTrainStats.load(sar_stats_path)
    ds = DFC2020MultimodalDataset(
        data_dir=data_dir,
        split="val",
        optical_stats=opt_stats,
        sar_stats=sar_stats,
        include_sar_ratio=True,
        manifest_path=val_cal_manifest,
        allow_test_split=False,
    )
    loader = DataLoader(ds, batch_size=4, shuffle=False, num_workers=2, pin_memory=device.type == "cuda")
    model, _ = _load_model_checkpoint(arch, checkpoint_path, device)
    patch_logits, patch_targets = _collect_cal_fold_logits(model, arch, loader, device, subsample_stride=4)
    del model
    if device.type == "cuda":
        torch.cuda.empty_cache()

    n_patches = len(patch_logits)
    fold_ids = [i % num_folds for i in range(n_patches)]

    raw_all_l, raw_all_t = [], []
    temp_oof_l = []
    vec_nobias_oof_l = []
    vec_bias_oof_l = []
    learned_temps = []

    for fold in range(num_folds):
        fit_l = torch.cat([patch_logits[i] for i in range(n_patches) if fold_ids[i] != fold], dim=0).to(device)
        fit_t = torch.cat([patch_targets[i] for i in range(n_patches) if fold_ids[i] != fold], dim=0).to(device)
        eval_l = torch.cat([patch_logits[i] for i in range(n_patches) if fold_ids[i] == fold], dim=0).to(device)
        eval_t = torch.cat([patch_targets[i] for i in range(n_patches) if fold_ids[i] == fold], dim=0).to(device)

        sc = ScalarTemperatureScaler()
        t_val = sc.fit(fit_l, fit_t)
        learned_temps.append(t_val)

        vb_no = ClassWiseVectorCalibrator(num_classes=NUM_CLASSES, fit_bias=False)
        vb_no.fit(fit_l, fit_t)

        vb_yes = ClassWiseVectorCalibrator(num_classes=NUM_CLASSES, fit_bias=True)
        vb_yes.fit(fit_l, fit_t)

        with torch.no_grad():
            raw_all_l.append(eval_l.cpu())
            raw_all_t.append(eval_t.cpu())
            temp_oof_l.append(sc(eval_l).cpu())
            vec_nobias_oof_l.append(vb_no(eval_l).cpu())
            vec_bias_oof_l.append(vb_yes(eval_l).cpu())

    y_all = torch.cat(raw_all_t, dim=0)
    l_raw = torch.cat(raw_all_l, dim=0)
    l_temp = torch.cat(temp_oof_l, dim=0)
    l_vec_nb = torch.cat(vec_nobias_oof_l, dim=0)
    l_vec_b = torch.cat(vec_bias_oof_l, dim=0)

    def _miou_of_logits(l_tensor: torch.Tensor) -> float:
        acc = SegmentationMetricAccumulator(num_classes=NUM_CLASSES, ignore_index=IGNORE_INDEX)
        preds = torch.argmax(l_tensor, dim=-1).numpy()
        acc.update(preds, y_all.numpy())
        return round(float(acc.compute()["miou"]), 5)

    rep_raw = compute_calibration_report(l_raw, y_all, method="uncalibrated")
    rep_temp = compute_calibration_report(l_temp, y_all, method="scalar_temperature_oof")
    rep_vnb = compute_calibration_report(l_vec_nb, y_all, method="vector_scale_no_bias_oof")
    rep_vb = compute_calibration_report(l_vec_b, y_all, method="vector_scale_with_bias_oof")

    # Fit final reference calibrator on full val_cal only for artifact saving (not used for OOF metrics!)
    final_vec_params = None
    if save_calibrator_path is not None:
        final_cal = ClassWiseVectorCalibrator(num_classes=NUM_CLASSES, fit_bias=True)
        final_vec_params = final_cal.fit(l_raw.to(device), y_all.to(device))
        final_cal.save(save_calibrator_path)

    return {
        "exp_id": exp_id,
        "arch": arch,
        "checkpoint": str(checkpoint_path),
        "val_cal_manifest": str(val_cal_manifest),
        "num_patches": n_patches,
        "num_oof_folds": num_folds,
        "learned_fold_temperatures": learned_temps,
        "methods": {
            "uncalibrated": {**rep_raw.to_dict(), "oof_miou": _miou_of_logits(l_raw)},
            "scalar_temperature_oof": {**rep_temp.to_dict(), "oof_miou": _miou_of_logits(l_temp)},
            "vector_scale_no_bias_oof": {**rep_vnb.to_dict(), "oof_miou": _miou_of_logits(l_vec_nb)},
            "vector_scale_with_bias_oof": {**rep_vb.to_dict(), "oof_miou": _miou_of_logits(l_vec_b)},
        },
        "final_val_cal_vector_params": final_vec_params,
    }
