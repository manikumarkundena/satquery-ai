"""Clean inference-service interface for the locked 13-band Sentinel-2 U-Net baseline.

This module strictly preserves the locked validation champion checkpoint
(checkpoints/unet_ms13_wce_dice_e10/best.pt) and enforces band/radiometric
compatibility gates before executing tiled GPU/CPU segmentation inference.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import logging
import math
from pathlib import Path
import time
from typing import Iterable, Sequence

import numpy as np
import torch

from ml.datasets.dfc2020_spec import (
    CLASS_COLORS_HEX,
    CLASS_NAMES,
    IGNORE_INDEX,
    NUM_CLASSES,
    S2_BAND_NAMES,
)
from ml.datasets.preprocessing import TrainBandStats, normalize_s2_image
from ml.models.unet import UNet

logger = logging.getLogger("satquery.ml.inference")

DEFAULT_CHECKPOINT_PATH = Path("checkpoints/unet_ms13_wce_dice_e10/best.pt")
DEFAULT_SUMMARY_PATH = Path("experiments/unet_ms13_wce_dice_e10/summary.json")
DEFAULT_CONFIG_PATH = Path("experiments/unet_ms13_wce_dice_e10/config.json")
DEFAULT_STATS_PATH = Path("data/processed/dfc2020/train_band_stats.json")


@dataclass(frozen=True)
class LockedModelMetadata:
    """Immutable metadata describing the locked validation champion."""

    run_name: str
    checkpoint_path: str
    checkpoint_exists: bool
    architecture: str
    in_channels: int
    num_classes: int
    expected_bands: tuple[str, ...]
    class_names: tuple[str, ...]
    class_colors_hex: tuple[str, ...]
    expected_patch_size: int
    normalization_mode: str
    training_domain: str
    validation_miou: float | None
    validation_macro_f1: float | None
    validation_overall_accuracy: float | None
    best_epoch: int | None
    stats_path: str
    stats_loaded: bool


@dataclass(frozen=True)
class BandCompatibilityReport:
    """Result of auditing a satellite scene against the locked 13-band model."""

    compatible: bool
    ready_for_real_inference: bool
    processing_level: str
    processing_baseline: str | None
    expected_bands: tuple[str, ...]
    available_bands: tuple[str, ...]
    missing_bands: tuple[str, ...]
    has_radiometric_offset: bool
    blockers: tuple[str, ...] = field(default_factory=tuple)
    warnings: tuple[str, ...] = field(default_factory=tuple)
    recommended_action: str = ""


@dataclass(frozen=True)
class TiledInferenceResult:
    """Output of running the locked 13-band U-Net over a real georeferenced AOI."""

    class_mask: np.ndarray  # [H, W] uint8 with values 0..7 or IGNORE_INDEX (255)
    device: str
    tile_size: int
    tile_stride: int
    num_tiles: int
    inference_time_ms: float
    tensor_shape: tuple[int, int, int]
    band_order: tuple[str, ...]
    harmonized_dn_range: tuple[float, float]
    normalized_z_range: tuple[float, float]
    per_band_harmonized_mean: dict[str, float]
    max_confidence: np.ndarray | None = None  # [H, W] float32 uncalibrated max softmax probability
    confidence_margin: np.ndarray | None = None  # [H, W] float32 (top1 - top2) uncalibrated margin
    mean_confidence: float | None = None
    low_confidence_pct: float | None = None
    confidence_calibrated: bool = False


def _make_cosine_blend_window(size: int) -> np.ndarray:
    """2D raised-cosine taper window for seam-free overlapping tile blending."""
    axis = np.hanning(size + 2)[1:-1].astype(np.float32)
    axis = np.clip(axis, 0.05, 1.0)
    return np.outer(axis, axis)


def _compute_tile_starts(length: int, tile_size: int, stride: int) -> list[int]:
    if length <= tile_size:
        return [0]
    starts = list(range(0, length - tile_size + 1, stride))
    if starts[-1] != length - tile_size:
        starts.append(length - tile_size)
    return starts


class SegmentationInferenceService:
    """Inference-service facade for the locked 13-band U-Net baseline.

    Supports live tiled inference strictly on scientifically compatible 13-band
    Sentinel-2 L1C TOA scenes while explicitly rejecting 12-band L2A scenes
    or any input missing required spectral bands (never fabricating B10).
    """

    def __init__(
        self,
        repo_root: Path | None = None,
        checkpoint_path: Path | None = None,
        stats_path: Path | None = None,
        summary_path: Path | None = None,
        config_path: Path | None = None,
    ) -> None:
        self.repo_root = (repo_root or Path.cwd()).resolve()
        self.checkpoint_path = self._resolve(checkpoint_path or DEFAULT_CHECKPOINT_PATH)
        self.stats_path = self._resolve(stats_path or DEFAULT_STATS_PATH)
        self.summary_path = self._resolve(summary_path or DEFAULT_SUMMARY_PATH)
        self.config_path = self._resolve(config_path or DEFAULT_CONFIG_PATH)

        self._model: UNet | None = None
        self._device: torch.device | None = None
        self._stats: TrainBandStats | None = None

    def _resolve(self, p: Path) -> Path:
        return p if p.is_absolute() else (self.repo_root / p)

    def get_metadata(self) -> LockedModelMetadata:
        """Read locked baseline metadata without mutating checkpoints or configs."""
        val_miou: float | None = None
        val_f1: float | None = None
        val_oa: float | None = None
        best_epoch: int | None = None
        run_name = "unet_ms13_wce_dice_e10"
        norm_mode = "zscore"

        if self.summary_path.is_file():
            try:
                summary = json.loads(self.summary_path.read_text(encoding="utf-8"))
                run_name = str(summary.get("run_name", run_name))
                best_epoch = summary.get("best_epoch")
                bvm = summary.get("best_val_metrics", {})
                if "miou" in bvm:
                    val_miou = round(float(bvm["miou"]), 6)
                if "macro_f1" in bvm:
                    val_f1 = round(float(bvm["macro_f1"]), 6)
                if "overall_accuracy" in bvm:
                    val_oa = round(float(bvm["overall_accuracy"]), 6)
            except Exception as exc:  # pragma: no cover
                logger.warning(
                    "Failed to parse experiment summary %s: %s", self.summary_path, exc
                )

        if self.config_path.is_file():
            try:
                cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
                norm_mode = str(cfg.get("norm_mode", norm_mode))
            except Exception as exc:  # pragma: no cover
                logger.warning(
                    "Failed to parse experiment config %s: %s", self.config_path, exc
                )

        return LockedModelMetadata(
            run_name=run_name,
            checkpoint_path=str(self.checkpoint_path.relative_to(self.repo_root))
            if self.checkpoint_path.is_relative_to(self.repo_root)
            else str(self.checkpoint_path),
            checkpoint_exists=self.checkpoint_path.is_file(),
            architecture="UNet(in_channels=13, num_classes=8, base_channels=32, bilinear=True)",
            in_channels=len(S2_BAND_NAMES),
            num_classes=NUM_CLASSES,
            expected_bands=S2_BAND_NAMES,
            class_names=CLASS_NAMES,
            class_colors_hex=CLASS_COLORS_HEX,
            expected_patch_size=256,
            normalization_mode=norm_mode,
            training_domain="Sentinel-2 L1C TOA (DFC2020 reprocessed, pre-PB04.00 DN scaling)",
            validation_miou=val_miou,
            validation_macro_f1=val_f1,
            validation_overall_accuracy=val_oa,
            best_epoch=best_epoch,
            stats_path=str(self.stats_path.relative_to(self.repo_root))
            if self.stats_path.is_relative_to(self.repo_root)
            else str(self.stats_path),
            stats_loaded=self.stats_path.is_file(),
        )

    @staticmethod
    def check_scene_compatibility(
        available_bands: Iterable[str],
        processing_level: str,
        processing_baseline: str | None = None,
        asset_protocols: Sequence[str] | None = None,
    ) -> BandCompatibilityReport:
        """Audit whether a real Sentinel-2 scene is compatible with the locked 13-band model.

        Strictly rejects 12-band L2A scenes or any scene missing B10.
        Approves real 13-band L1C TOA scenes with explicit PB04.00+ offset harmonization notice.
        """
        avail_set = {b.upper() for b in available_bands}
        ordered_avail = tuple(b for b in S2_BAND_NAMES if b in avail_set)
        missing = tuple(b for b in S2_BAND_NAMES if b not in avail_set)

        level_norm = processing_level.upper().strip()
        blockers: list[str] = []
        warnings: list[str] = []

        if missing:
            blockers.append(
                f"Missing required Sentinel-2 band(s): {', '.join(missing)}. "
                "The locked MS13 U-Net requires all 13 bands in order "
                "(B01..B12 including B10 Cirrus); fabricating or zero-padding B10 is prohibited."
            )

        if "L2A" in level_norm:
            blockers.append(
                "Radiometric domain mismatch: scene is Sentinel-2 Level-2A (Bottom-of-Atmosphere "
                "surface reflectance), whereas the locked checkpoint was trained on Sentinel-2 "
                "Level-1C (Top-of-Atmosphere reflectance, DFC2020)."
            )
        elif level_norm not in ("L1C", "LEVEL-1C"):
            blockers.append(
                f"Unverified Sentinel-2 processing level '{processing_level}'. "
                "Only verified 13-band Level-1C (TOA) scenes are compatible with the locked baseline."
            )

        has_offset = False
        if processing_baseline:
            try:
                pb_val = float(processing_baseline)
                if pb_val >= 4.0:
                    has_offset = True
                    warnings.append(
                        f"ESA Processing Baseline {processing_baseline} applies a +1000 DN "
                        "radiometric offset (scale=0.0001, offset=-0.1). Preprocessing "
                        "automatically subtracts 1000 DN (clamped >= 0) before applying "
                        "pre-PB04.00 training normalization statistics."
                    )
            except ValueError:
                warnings.append(
                    f"Unrecognized processing baseline '{processing_baseline}'; radiometric "
                    "offset will be verified conservatively."
                )

        if asset_protocols and not any(
            proto.lower() in ("https", "http") for proto in asset_protocols
        ):
            warnings.append(
                "Scene STAC assets list non-HTTP URIs; backend resolves verified public HTTPS "
                "L1C mirrors (AWS sentinel-s2-l1c / GCS gcp-public-data-sentinel-2)."
            )

        compatible = len(blockers) == 0
        if compatible:
            rec = (
                "Scene is scientifically compatible with the locked 13-band MS13 U-Net "
                "(all 13 L1C TOA bands present including B10). Ready for live windowed "
                "acquisition, PB04.00 offset harmonization, 10 m UTM resampling, and tiled inference."
            )
        elif "L2A" in level_norm:
            rec = (
                "Select a scene from the 'sentinel-2-l1c' (13-band TOA) collection to run "
                "scientifically valid live inference with the locked MS13 U-Net, or train a "
                "dedicated 12-band L2A BOA model in a future approved milestone."
            )
        else:
            rec = (
                "Select a complete 13-band Sentinel-2 Level-1C scene containing all bands "
                "B01..B12 including B10 (Cirrus)."
            )

        return BandCompatibilityReport(
            compatible=compatible,
            ready_for_real_inference=compatible,
            processing_level=level_norm or "UNKNOWN",
            processing_baseline=processing_baseline,
            expected_bands=S2_BAND_NAMES,
            available_bands=ordered_avail,
            missing_bands=missing,
            has_radiometric_offset=has_offset,
            blockers=tuple(blockers),
            warnings=tuple(warnings),
            recommended_action=rec,
        )

    def load_model(self, device: str | None = None) -> UNet:
        """Lazily load the locked checkpoint in eval mode without modifying weights."""
        if self._model is not None:
            return self._model

        if not self.checkpoint_path.is_file():
            raise FileNotFoundError(
                f"Locked baseline checkpoint not found: {self.checkpoint_path}"
            )

        target_device = torch.device(
            device if device else ("cuda" if torch.cuda.is_available() else "cpu")
        )
        ckpt = torch.load(
            self.checkpoint_path, map_location=target_device, weights_only=False
        )
        model = UNet(
            in_channels=len(S2_BAND_NAMES),
            num_classes=NUM_CLASSES,
            base_channels=32,
            bilinear=True,
            dropout=0.0,
        )
        model.load_state_dict(ckpt["model_state_dict"])
        model.to(target_device)
        model.eval()

        self._model = model
        self._device = target_device
        if self.stats_path.is_file():
            self._stats = TrainBandStats.load(self.stats_path)
        logger.info(
            "Loaded locked baseline %s on %s", self.checkpoint_path.name, target_device
        )
        return self._model

    @torch.no_grad()
    def predict_validated_13band_patch(self, raw_patch_chw: np.ndarray) -> np.ndarray:
        """Run inference strictly on an already-validated [13, H, W] L1C TOA array."""
        if raw_patch_chw.ndim != 3 or raw_patch_chw.shape[0] != len(S2_BAND_NAMES):
            raise ValueError(
                f"Expected [13, H, W] array matching {S2_BAND_NAMES}, got shape {raw_patch_chw.shape}"
            )
        model = self.load_model()
        assert self._device is not None
        if self._stats is None:
            raise FileNotFoundError(
                f"Training normalization stats not found: {self.stats_path}"
            )
        mean_dn, std_dn = self._stats.select_mean_std(S2_BAND_NAMES)
        norm = normalize_s2_image(
            raw_patch_chw,
            norm_mode="zscore",
            mean_dn=mean_dn,
            std_dn=std_dn,
            clip_max_dn=10000.0,
            z_clip=10.0,
        )
        tensor = torch.from_numpy(norm).unsqueeze(0).to(self._device)
        logits = model(tensor)
        preds = torch.argmax(logits, dim=1).squeeze(0).cpu().numpy().astype(np.uint8)
        return preds

    @torch.no_grad()
    def predict_tiled_13band_raster(
        self,
        harmonized_stack_chw: np.ndarray,
        valid_mask_hw: np.ndarray,
        *,
        tile_size: int = 256,
        tile_stride: int = 192,
        batch_size: int = 4,
    ) -> TiledInferenceResult:
        """Run overlapping 256x256 cosine-blended inference over an arbitrary-size 13-band L1C AOI.

        Applies exact training-only Z-score normalization (clip [0, 10000], z_clip [-10, 10])
        and masks all invalid/cloud/out-of-AOI pixels to IGNORE_INDEX (255).
        """
        if (
            harmonized_stack_chw.ndim != 3
            or harmonized_stack_chw.shape[0] != len(S2_BAND_NAMES)
        ):
            raise ValueError(
                f"Expected [13, H, W] stack matching {S2_BAND_NAMES}, "
                f"got shape {harmonized_stack_chw.shape}"
            )

        _, orig_h, orig_w = harmonized_stack_chw.shape
        if valid_mask_hw.shape != (orig_h, orig_w):
            raise ValueError(
                f"valid_mask shape {valid_mask_hw.shape} != raster spatial shape {(orig_h, orig_w)}"
            )
        if not np.all(np.isfinite(harmonized_stack_chw)):
            raise ValueError("Harmonized 13-band stack contains NaN or Inf values.")

        model = self.load_model()
        assert self._device is not None
        if self._stats is None:
            raise FileNotFoundError(
                f"Training normalization stats not found: {self.stats_path}"
            )

        # Compute pre-normalization diagnostics on valid pixels
        if valid_mask_hw.any():
            valid_vals = harmonized_stack_chw[:, valid_mask_hw]
            dn_min = float(valid_vals.min())
            dn_max = float(valid_vals.max())
            per_band_means = {
                band: round(float(valid_vals[idx].mean()), 2)
                for idx, band in enumerate(S2_BAND_NAMES)
            }
        else:
            dn_min = float(harmonized_stack_chw.min())
            dn_max = float(harmonized_stack_chw.max())
            per_band_means = {
                band: round(float(harmonized_stack_chw[idx].mean()), 2)
                for idx, band in enumerate(S2_BAND_NAMES)
            }

        mean_dn, std_dn = self._stats.select_mean_std(S2_BAND_NAMES)
        norm_chw = normalize_s2_image(
            harmonized_stack_chw,
            norm_mode="zscore",
            mean_dn=mean_dn,
            std_dn=std_dn,
            clip_max_dn=10000.0,
            z_clip=10.0,
        )
        z_min = float(norm_chw.min())
        z_max = float(norm_chw.max())

        # Reflection-pad if smaller than tile_size so every patch is exact [13, 256, 256]
        pad_h = max(0, tile_size - orig_h)
        pad_w = max(0, tile_size - orig_w)
        if pad_h > 0 or pad_w > 0:
            pad_mode = "reflect" if (orig_h > 1 and orig_w > 1) else "edge"
            padded = np.pad(
                norm_chw, ((0, 0), (0, pad_h), (0, pad_w)), mode=pad_mode
            )
        else:
            padded = norm_chw

        _, pad_total_h, pad_total_w = padded.shape
        y_starts = _compute_tile_starts(pad_total_h, tile_size, tile_stride)
        x_starts = _compute_tile_starts(pad_total_w, tile_size, tile_stride)
        coords = [(y, x) for y in y_starts for x in x_starts]

        blend_window = _make_cosine_blend_window(tile_size)
        prob_acc = np.zeros((NUM_CLASSES, pad_total_h, pad_total_w), dtype=np.float32)
        weight_acc = np.zeros((pad_total_h, pad_total_w), dtype=np.float32)

        use_amp = self._device.type == "cuda"
        t0 = time.perf_counter()

        for batch_idx in range(0, len(coords), batch_size):
            batch_coords = coords[batch_idx : batch_idx + batch_size]
            batch_np = np.stack(
                [
                    padded[:, y : y + tile_size, x : x + tile_size]
                    for y, x in batch_coords
                ],
                axis=0,
            )
            batch_tensor = torch.from_numpy(batch_np).to(self._device, non_blocking=True)
            with torch.amp.autocast(device_type=self._device.type, enabled=use_amp):
                logits = model(batch_tensor)
            probs = torch.softmax(logits.float(), dim=1).cpu().numpy()

            for k, (y, x) in enumerate(batch_coords):
                prob_acc[:, y : y + tile_size, x : x + tile_size] += (
                    probs[k] * blend_window[None, :, :]
                )
                weight_acc[y : y + tile_size, x : x + tile_size] += blend_window

        if self._device.type == "cuda":
            torch.cuda.synchronize()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        # Crop back to exact original AOI spatial dimensions
        prob_cropped = prob_acc[:, :orig_h, :orig_w]
        weight_cropped = np.maximum(weight_acc[:orig_h, :orig_w], 1e-6)
        prob_cropped /= weight_cropped[None, :, :]

        class_mask = np.argmax(prob_cropped, axis=0).astype(np.uint8)
        class_mask[~valid_mask_hw] = IGNORE_INDEX

        # Per-pixel uncalibrated softmax confidence & top1-top2 margin
        sorted_probs = np.sort(prob_cropped, axis=0)
        max_conf = sorted_probs[-1].astype(np.float32)
        margin = (sorted_probs[-1] - sorted_probs[-2]).astype(np.float32)
        max_conf[~valid_mask_hw] = np.nan
        margin[~valid_mask_hw] = np.nan
        if valid_mask_hw.any():
            valid_c = max_conf[valid_mask_hw]
            mean_conf = round(float(np.mean(valid_c)), 4)
            low_conf_pct = round(100.0 * float(np.mean(valid_c < 0.60)), 2)
        else:
            mean_conf = None
            low_conf_pct = None

        if not math.isfinite(elapsed_ms):
            elapsed_ms = 0.0

        return TiledInferenceResult(
            class_mask=class_mask,
            device=str(self._device),
            tile_size=tile_size,
            tile_stride=tile_stride,
            num_tiles=len(coords),
            inference_time_ms=round(elapsed_ms, 2),
            tensor_shape=(len(S2_BAND_NAMES), orig_h, orig_w),
            band_order=S2_BAND_NAMES,
            harmonized_dn_range=(round(dn_min, 2), round(dn_max, 2)),
            normalized_z_range=(round(z_min, 3), round(z_max, 3)),
            per_band_harmonized_mean=per_band_means,
            max_confidence=max_conf,
            confidence_margin=margin,
            mean_confidence=mean_conf,
            low_confidence_pct=low_conf_pct,
            confidence_calibrated=False,
        )
