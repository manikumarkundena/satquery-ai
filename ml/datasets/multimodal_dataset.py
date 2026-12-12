"""Paired Sentinel-2 + Sentinel-1 DFC2020 dataset, SAR stats, and modality-dropout augmentations.

Scientific controls:
- Preserves exact dfc-train-new.csv (3,156) and dfc-val-new.csv (986) splits.
- Strictly blocks loading dfc-test-new.csv unless explicitly unlocked during frozen final evaluation.
- Training-only normalization statistics computed separately for Optical (existing train_band_stats.json)
  and SAR (VV_dB, VH_dB, optional VV-VH_dB ratio) using only training patches.
- Synchronized spatial augmentations (HFlip, VFlip, Rot90) applied identically across Optical,
  SAR, sensor validity masks, and land-cover labels.
- Simulated optical cloud occlusion is explicitly labeled as synthetic occlusion (never conflated
  with real atmospheric cloud contamination).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import random
from typing import Literal

import numpy as np
import rasterio
import torch
from torch.utils.data import Dataset

from ml.datasets.dfc2020_spec import (
    IGNORE_INDEX,
    S2_BAND_NAMES,
    map_dfc2020_mask,
)
from ml.datasets.preprocessing import TrainBandStats, normalize_s2_image

SAR_BASE_CHANNELS: tuple[str, str] = ("VV_dB", "VH_dB")
SAR_WITH_RATIO_CHANNELS: tuple[str, str, str] = ("VV_dB", "VH_dB", "VV_minus_VH_dB")

DEFAULT_SAR_CLIP_MIN_DB = -35.0
DEFAULT_SAR_CLIP_MAX_DB = 15.0


@dataclass
class SARTrainStats:
    """Training-only per-channel SAR normalization statistics (dB scale)."""

    split: str
    num_samples: int
    clip_min_db: float
    clip_max_db: float
    channel_names: list[str]
    mean_db: dict[str, float]
    std_db: dict[str, float]
    p01_db: dict[str, float]
    p50_db: dict[str, float]
    p99_db: dict[str, float]
    radiometric_convention: str = "DFC2020 Sentinel-1 IW GRD sigma0 in decibels (dB)"

    def select_mean_std(self, include_ratio: bool = True) -> tuple[np.ndarray, np.ndarray]:
        names = SAR_WITH_RATIO_CHANNELS if include_ratio else SAR_BASE_CHANNELS
        mean = np.array([self.mean_db[n] for n in names], dtype=np.float32)
        std = np.array([max(self.std_db[n], 1e-4) for n in names], dtype=np.float32)
        return mean, std

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: Path) -> "SARTrainStats":
        return cls(**json.loads(path.read_text(encoding="utf-8")))


def preprocess_sar_db_patch(
    raw_vv_vh_db: np.ndarray,
    *,
    include_ratio: bool = True,
    clip_min_db: float = DEFAULT_SAR_CLIP_MIN_DB,
    clip_max_db: float = DEFAULT_SAR_CLIP_MAX_DB,
    mean_db: np.ndarray | None = None,
    std_db: np.ndarray | None = None,
    z_clip: float = 10.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Sanitize, clip, optionally derive VV-VH ratio, and standardize a [2, H, W] SAR dB patch.

    Returns (sar_chw_float32, sar_valid_1hw_float32).
    """
    if raw_vv_vh_db.ndim != 3 or raw_vv_vh_db.shape[0] != 2:
        raise ValueError(f"Expected [2, H, W] SAR VV/VH dB array, got shape {raw_vv_vh_db.shape}")

    arr = raw_vv_vh_db.astype(np.float32, copy=True)
    finite = np.isfinite(arr[0]) & np.isfinite(arr[1])
    arr = np.where(finite[None, :, :], arr, clip_min_db)
    arr = np.clip(arr, clip_min_db, clip_max_db)

    if include_ratio:
        ratio = np.clip(arr[0] - arr[1], -15.0, 25.0)
        out = np.stack([arr[0], arr[1], ratio], axis=0).astype(np.float32)
    else:
        out = arr.astype(np.float32)

    if mean_db is not None and std_db is not None:
        out = (out - mean_db[:, None, None]) / np.maximum(std_db[:, None, None], 1e-4)
        out = np.clip(out, -z_clip, z_clip).astype(np.float32)

    valid = finite.astype(np.float32)[None, :, :]
    return out, valid


def compute_train_sar_stats(
    data_dir: Path,
    *,
    clip_min_db: float = DEFAULT_SAR_CLIP_MIN_DB,
    clip_max_db: float = DEFAULT_SAR_CLIP_MAX_DB,
    output_path: Path | None = None,
) -> SARTrainStats:
    """Compute exact training-only SAR statistics from dfc-train-new.csv (never val or test)."""
    root = data_dir / "dfc2020_s1s2" if (data_dir / "dfc2020_s1s2").is_dir() else data_dir
    train_csv = root / "dfc-train-new.csv"
    s1_dir = root / "s1"
    if not s1_dir.is_dir():
        raise FileNotFoundError(
            f"Paired Sentinel-1 directory not found at {s1_dir}. "
            "Extract s1/ from Copernicus-Bench dfc2020.zip after Stage H approval."
        )

    lines = [ln.strip() for ln in train_csv.read_text(encoding="utf-8").splitlines() if ln.strip()]
    ch_names = list(SAR_WITH_RATIO_CHANNELS)
    sums = np.zeros(3, dtype=np.float64)
    sq_sums = np.zeros(3, dtype=np.float64)
    total_px = 0
    sample_reservoir: list[np.ndarray] = []

    for idx, dfc_name in enumerate(lines):
        s1_path = s1_dir / dfc_name.replace("_dfc_", "_s1_")
        with rasterio.open(s1_path) as src:
            raw = src.read().astype(np.float32)
        patch, valid = preprocess_sar_db_patch(
            raw, include_ratio=True, clip_min_db=clip_min_db, clip_max_db=clip_max_db
        )
        vmask = valid[0] > 0.5
        vals = patch[:, vmask]
        if vals.shape[1] == 0:
            continue
        sums += vals.sum(axis=1, dtype=np.float64)
        sq_sums += np.square(vals, dtype=np.float64).sum(axis=1)
        total_px += int(vals.shape[1])
        if idx % 10 == 0:
            sample_reservoir.append(vals[:, ::32])

    means = sums / max(total_px, 1)
    stds = np.sqrt(np.maximum(sq_sums / max(total_px, 1) - np.square(means), 1e-8))
    merged = np.concatenate(sample_reservoir, axis=1) if sample_reservoir else np.zeros((3, 1))

    stats = SARTrainStats(
        split="train",
        num_samples=len(lines),
        clip_min_db=clip_min_db,
        clip_max_db=clip_max_db,
        channel_names=ch_names,
        mean_db={n: round(float(means[i]), 5) for i, n in enumerate(ch_names)},
        std_db={n: round(float(stds[i]), 5) for i, n in enumerate(ch_names)},
        p01_db={n: round(float(np.percentile(merged[i], 1)), 4) for i, n in enumerate(ch_names)},
        p50_db={n: round(float(np.percentile(merged[i], 50)), 4) for i, n in enumerate(ch_names)},
        p99_db={n: round(float(np.percentile(merged[i], 99)), 4) for i, n in enumerate(ch_names)},
    )
    if output_path is not None:
        stats.save(output_path)
    return stats


class MultimodalSynchronizedTransform:
    """Identical geometric flip/rot90 transform across optical, SAR, validity masks, and labels."""

    def __init__(self, hflip_prob: float = 0.5, vflip_prob: float = 0.5, rot90: bool = True) -> None:
        self.hflip_prob = hflip_prob
        self.vflip_prob = vflip_prob
        self.rot90 = rot90

    def __call__(
        self,
        optical: torch.Tensor,
        sar: torch.Tensor,
        opt_valid: torch.Tensor,
        sar_valid: torch.Tensor,
        mask: torch.Tensor,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        if random.random() < self.hflip_prob:
            optical = torch.flip(optical, dims=[-1])
            sar = torch.flip(sar, dims=[-1])
            opt_valid = torch.flip(opt_valid, dims=[-1])
            sar_valid = torch.flip(sar_valid, dims=[-1])
            mask = torch.flip(mask, dims=[-1])
        if random.random() < self.vflip_prob:
            optical = torch.flip(optical, dims=[-2])
            sar = torch.flip(sar, dims=[-2])
            opt_valid = torch.flip(opt_valid, dims=[-2])
            sar_valid = torch.flip(sar_valid, dims=[-2])
            mask = torch.flip(mask, dims=[-2])
        if self.rot90:
            k = random.randint(0, 3)
            if k:
                optical = torch.rot90(optical, k=k, dims=[-2, -1])
                sar = torch.rot90(sar, k=k, dims=[-2, -1])
                opt_valid = torch.rot90(opt_valid, k=k, dims=[-2, -1])
                sar_valid = torch.rot90(sar_valid, k=k, dims=[-2, -1])
                mask = torch.rot90(mask, k=k, dims=[-2, -1])
        return optical, sar, opt_valid, sar_valid, mask


def generate_synthetic_cloud_mask(
    height: int,
    width: int,
    *,
    coverage_fraction: float = 0.40,
    rng: np.random.Generator | None = None,
) -> np.ndarray:
    """Generate a synthetic elliptical/multi-blob optical occlusion mask (True = occluded).

    Strictly used for simulated cloud-occlusion training (E4 modality dropout) and
    simulated robustness stress testing — NEVER claimed equivalent to real atmospheric clouds.
    """
    gen = rng or np.random.default_rng()
    yy, xx = np.mgrid[0:height, 0:width]
    occluded = np.zeros((height, width), dtype=bool)
    n_blobs = int(gen.integers(2, 6))
    target_px = max(1, int(height * width * np.clip(coverage_fraction, 0.05, 0.90)))
    radius_base = math.sqrt(target_px / (math.pi * max(n_blobs, 1)))
    for _ in range(n_blobs):
        cy = float(gen.uniform(0, height))
        cx = float(gen.uniform(0, width))
        ry = max(8.0, radius_base * float(gen.uniform(0.7, 1.5)))
        rx = max(8.0, radius_base * float(gen.uniform(0.7, 1.5)))
        blob = (((yy - cy) / ry) ** 2 + ((xx - cx) / rx) ** 2) <= 1.0
        occluded |= blob
    return occluded


class ModalityDropoutTransform:
    """Applies training-time modality dropout & simulated optical cloud occlusion (E4)."""

    def __init__(
        self,
        *,
        opt_drop_prob: float = 0.15,
        sar_drop_prob: float = 0.10,
        partial_cloud_prob: float = 0.25,
        cloud_coverage_range: tuple[float, float] = (0.20, 0.70),
    ) -> None:
        self.opt_drop_prob = opt_drop_prob
        self.sar_drop_prob = sar_drop_prob
        self.partial_cloud_prob = partial_cloud_prob
        self.cloud_coverage_range = cloud_coverage_range

    def __call__(
        self,
        optical: torch.Tensor,
        sar: torch.Tensor,
        opt_valid: torch.Tensor,
        sar_valid: torch.Tensor,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        r = random.random()
        if r < self.opt_drop_prob:
            # Full optical dropout -> SAR-only training sample
            return torch.zeros_like(optical), sar, torch.zeros_like(opt_valid), sar_valid
        if r < self.opt_drop_prob + self.sar_drop_prob:
            # Full SAR dropout -> Optical-only training sample
            return optical, torch.zeros_like(sar), opt_valid, torch.zeros_like(sar_valid)
        if r < self.opt_drop_prob + self.sar_drop_prob + self.partial_cloud_prob:
            # Partial simulated optical cloud occlusion (SAR stays intact)
            _, h, w = optical.shape
            cov = random.uniform(*self.cloud_coverage_range)
            cloud = generate_synthetic_cloud_mask(h, w, coverage_fraction=cov)
            keep = torch.from_numpy((~cloud).astype(np.float32)).unsqueeze(0)
            return optical * keep, sar, opt_valid * keep, sar_valid
        return optical, sar, opt_valid, sar_valid


class DFC2020MultimodalDataset(Dataset):
    """Paired Sentinel-2 L1C (13 bands) + Sentinel-1 GRD sigma0 dB (2/3 ch) + DFC2020 8-class mask."""

    def __init__(
        self,
        data_dir: Path | str,
        split: Literal["train", "val", "test"],
        *,
        optical_stats: TrainBandStats,
        sar_stats: SARTrainStats | None = None,
        include_sar_ratio: bool = True,
        sar_clip_min_db: float = DEFAULT_SAR_CLIP_MIN_DB,
        sar_clip_max_db: float = DEFAULT_SAR_CLIP_MAX_DB,
        spatial_transform: MultimodalSynchronizedTransform | None = None,
        modality_dropout: ModalityDropoutTransform | None = None,
        manifest_path: Path | str | None = None,
        allow_test_split: bool = False,
        max_samples: int | None = None,
    ) -> None:
        if split == "test" and not allow_test_split:
            raise PermissionError(
                "Access to dfc-test-new.csv is strictly locked until final frozen evaluation "
                "(pass allow_test_split=True only after Stage H / final freeze approval)."
            )
        if manifest_path is not None and "test" in Path(manifest_path).name.lower() and not allow_test_split:
            raise PermissionError("Refusing to load a test manifest while allow_test_split=False.")
        base = Path(data_dir)
        self.root = base / "dfc2020_s1s2" if (base / "dfc2020_s1s2").is_dir() else base
        self.split = split
        self.optical_stats = optical_stats
        self.sar_stats = sar_stats
        self.include_sar_ratio = include_sar_ratio
        self.sar_clip_min_db = sar_clip_min_db
        self.sar_clip_max_db = sar_clip_max_db
        self.spatial_transform = spatial_transform
        self.modality_dropout = modality_dropout

        manifest = Path(manifest_path) if manifest_path is not None else (self.root / f"dfc-{split}-new.csv")
        if not manifest.is_file():
            raise FileNotFoundError(f"Split manifest not found: {manifest}")
        lines = [ln.strip() for ln in manifest.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if max_samples is not None:
            lines = lines[:max_samples]
        self.dfc_filenames = lines

        self._opt_mean, self._opt_std = optical_stats.select_mean_std(S2_BAND_NAMES)
        if sar_stats is not None:
            self._sar_mean, self._sar_std = sar_stats.select_mean_std(include_sar_ratio)
        else:
            self._sar_mean, self._sar_std = None, None

    def __len__(self) -> int:
        return len(self.dfc_filenames)

    def __getitem__(self, idx: int) -> dict[str, torch.Tensor | str]:
        dfc_fn = self.dfc_filenames[idx]
        s2_path = self.root / "s2" / dfc_fn.replace("_dfc_", "_s2_")
        s1_path = self.root / "s1" / dfc_fn.replace("_dfc_", "_s1_")
        dfc_path = self.root / "dfc" / dfc_fn

        with rasterio.open(s2_path) as src_s2:
            raw_s2 = src_s2.read().astype(np.float32)
        with rasterio.open(s1_path) as src_s1:
            raw_s1 = src_s1.read().astype(np.float32)
        with rasterio.open(dfc_path) as src_m:
            raw_mask = src_m.read(1)

        opt_norm = normalize_s2_image(
            raw_s2,
            norm_mode="zscore",
            mean_dn=self._opt_mean,
            std_dn=self._opt_std,
            clip_max_dn=10000.0,
            z_clip=10.0,
        )
        opt_valid_np = np.all(np.isfinite(raw_s2), axis=0).astype(np.float32)[None, :, :]
        sar_norm, sar_valid_np = preprocess_sar_db_patch(
            raw_s1,
            include_ratio=self.include_sar_ratio,
            clip_min_db=self.sar_clip_min_db,
            clip_max_db=self.sar_clip_max_db,
            mean_db=self._sar_mean,
            std_db=self._sar_std,
        )
        mapped_mask = map_dfc2020_mask(raw_mask).astype(np.int64)

        optical = torch.from_numpy(opt_norm)
        sar = torch.from_numpy(sar_norm)
        opt_valid = torch.from_numpy(opt_valid_np)
        sar_valid = torch.from_numpy(sar_valid_np)
        mask = torch.from_numpy(mapped_mask)

        if self.spatial_transform is not None:
            optical, sar, opt_valid, sar_valid, mask = self.spatial_transform(
                optical, sar, opt_valid, sar_valid, mask
            )
        if self.modality_dropout is not None:
            optical, sar, opt_valid, sar_valid = self.modality_dropout(
                optical, sar, opt_valid, sar_valid
            )

        return {
            "optical": optical,
            "sar": sar,
            "opt_valid": opt_valid,
            "sar_valid": sar_valid,
            "mask": mask,
            "filename": dfc_fn,
        }
