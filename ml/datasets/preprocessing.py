"""Preprocessing, training-only band statistics, normalization, and augmentations."""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
from pathlib import Path
from typing import Literal, Sequence

import numpy as np
import rasterio
import torch

from ml.datasets.dfc2020_spec import (
    DATASET_SUBDIR,
    S2_BAND_NAMES,
    S2_RGB_BANDS,
    SPLIT_FILES,
)

logger = logging.getLogger("satquery.preprocessing")

BandPreset = Literal["rgb", "ms13"]
NormMode = Literal["zscore", "scale_10k"]


def get_band_names(preset: BandPreset) -> tuple[str, ...]:
    """Return canonical band names for a preset ('rgb' or 'ms13')."""
    if preset == "rgb":
        return S2_RGB_BANDS
    if preset == "ms13":
        return S2_BAND_NAMES
    raise ValueError(f"Unsupported band preset: {preset!r}")


def get_band_indices(band_names: Sequence[str]) -> list[int]:
    """Return 0-based channel indices into the 13-band Sentinel-2 stack."""
    return [S2_BAND_NAMES.index(b) for b in band_names]


@dataclass(frozen=True)
class TrainBandStats:
    """Per-band statistics computed strictly on the training split."""

    band_names: tuple[str, ...]
    num_samples: int
    clip_max_dn: float | None
    mean_dn: list[float]
    std_dn: list[float]
    min_dn: list[float]
    max_dn: list[float]
    p01_dn: list[float]
    p50_dn: list[float]
    p99_dn: list[float]
    raw_unclipped_mean_dn: list[float]
    raw_unclipped_std_dn: list[float]
    raw_unclipped_max_dn: list[float]
    pct_above_10k: list[float]

    def to_dict(self) -> dict:
        return {
            "band_names": list(self.band_names),
            "num_samples": self.num_samples,
            "clip_max_dn": self.clip_max_dn,
            "mean_dn": self.mean_dn,
            "std_dn": self.std_dn,
            "min_dn": self.min_dn,
            "max_dn": self.max_dn,
            "p01_dn": self.p01_dn,
            "p50_dn": self.p50_dn,
            "p99_dn": self.p99_dn,
            "raw_unclipped_mean_dn": self.raw_unclipped_mean_dn,
            "raw_unclipped_std_dn": self.raw_unclipped_std_dn,
            "raw_unclipped_max_dn": self.raw_unclipped_max_dn,
            "pct_above_10k": self.pct_above_10k,
        }

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: Path | str) -> "TrainBandStats":
        p = Path(path)
        d = json.loads(p.read_text(encoding="utf-8"))
        return cls(
            band_names=tuple(d["band_names"]),
            num_samples=int(d["num_samples"]),
            clip_max_dn=d["clip_max_dn"],
            mean_dn=list(d["mean_dn"]),
            std_dn=list(d["std_dn"]),
            min_dn=list(d["min_dn"]),
            max_dn=list(d["max_dn"]),
            p01_dn=list(d["p01_dn"]),
            p50_dn=list(d["p50_dn"]),
            p99_dn=list(d["p99_dn"]),
            raw_unclipped_mean_dn=list(d["raw_unclipped_mean_dn"]),
            raw_unclipped_std_dn=list(d["raw_unclipped_std_dn"]),
            raw_unclipped_max_dn=list(d["raw_unclipped_max_dn"]),
            pct_above_10k=list(d["pct_above_10k"]),
        )

    def select_mean_std(self, band_names: Sequence[str]) -> tuple[np.ndarray, np.ndarray]:
        indices = [self.band_names.index(b) for b in band_names]
        mean = np.array([self.mean_dn[i] for i in indices], dtype=np.float32)
        std = np.array([self.std_dn[i] for i in indices], dtype=np.float32)
        return mean, std


def compute_train_band_stats(
    data_dir: Path,
    clip_max_dn: float | None = 10000.0,
    output_path: Path | None = None,
    quantile_subsample_step: int = 16,
) -> TrainBandStats:
    """Stream ONLY training split S2 GeoTIFFs to compute per-band statistics.

    Never reads val or test splits, preventing normalization leakage.
    """
    ds_dir = data_dir / DATASET_SUBDIR if (data_dir / DATASET_SUBDIR).is_dir() else data_dir
    train_csv = ds_dir / SPLIT_FILES["train"]
    if not train_csv.exists():
        raise FileNotFoundError(f"Training manifest not found: {train_csv}")

    s2_dir = ds_dir / "s2"
    fnames = [
        line.strip()
        for line in train_csv.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    local_s2_paths = [
        s2_dir / fn.replace("dfc", "s2")
        for fn in fnames
        if (s2_dir / fn.replace("dfc", "s2")).is_file()
    ]
    if not local_s2_paths:
        raise FileNotFoundError(f"No local training S2 GeoTIFFs found under {s2_dir}")

    n_bands = len(S2_BAND_NAMES)
    pix_count = 0

    raw_sum = np.zeros(n_bands, dtype=np.float64)
    raw_sq_sum = np.zeros(n_bands, dtype=np.float64)
    raw_max = np.full(n_bands, -np.inf, dtype=np.float64)
    above_10k = np.zeros(n_bands, dtype=np.int64)

    clip_sum = np.zeros(n_bands, dtype=np.float64)
    clip_sq_sum = np.zeros(n_bands, dtype=np.float64)
    clip_min = np.full(n_bands, np.inf, dtype=np.float64)
    clip_max = np.full(n_bands, -np.inf, dtype=np.float64)

    # Deterministic strided spatial subsample per patch to estimate quantiles in low RAM
    quantile_samples: list[np.ndarray] = []

    for p in local_s2_paths:
        with rasterio.open(p) as src:
            arr = src.read().astype(np.float64)
        flat_raw = arr.reshape(n_bands, -1)
        pix_count += flat_raw.shape[1]

        raw_sum += flat_raw.sum(axis=1)
        raw_sq_sum += np.square(flat_raw).sum(axis=1)
        raw_max = np.maximum(raw_max, flat_raw.max(axis=1))
        above_10k += (flat_raw > 10000.0).sum(axis=1)

        clipped = (
            np.clip(flat_raw, 0.0, clip_max_dn)
            if clip_max_dn is not None
            else np.maximum(flat_raw, 0.0)
        )
        clip_sum += clipped.sum(axis=1)
        clip_sq_sum += np.square(clipped).sum(axis=1)
        clip_min = np.minimum(clip_min, clipped.min(axis=1))
        clip_max = np.maximum(clip_max, clipped.max(axis=1))

        quantile_samples.append(clipped[:, ::quantile_subsample_step].astype(np.float32))

    raw_mean = raw_sum / pix_count
    raw_std = np.sqrt(np.maximum(0.0, raw_sq_sum / pix_count - np.square(raw_mean)))

    mean = clip_sum / pix_count
    std = np.sqrt(np.maximum(0.0, clip_sq_sum / pix_count - np.square(mean)))

    q_mat = np.concatenate(quantile_samples, axis=1)
    p01, p50, p99 = np.percentile(q_mat, [1.0, 50.0, 99.0], axis=1)

    stats = TrainBandStats(
        band_names=S2_BAND_NAMES,
        num_samples=len(local_s2_paths),
        clip_max_dn=clip_max_dn,
        mean_dn=[round(float(v), 4) for v in mean],
        std_dn=[round(float(v), 4) for v in std],
        min_dn=[round(float(v), 4) for v in clip_min],
        max_dn=[round(float(v), 4) for v in clip_max],
        p01_dn=[round(float(v), 4) for v in p01],
        p50_dn=[round(float(v), 4) for v in p50],
        p99_dn=[round(float(v), 4) for v in p99],
        raw_unclipped_mean_dn=[round(float(v), 4) for v in raw_mean],
        raw_unclipped_std_dn=[round(float(v), 4) for v in raw_std],
        raw_unclipped_max_dn=[round(float(v), 4) for v in raw_max],
        pct_above_10k=[
            round(100.0 * float(c) / pix_count, 5) for c in above_10k
        ],
    )
    if output_path is not None:
        stats.save(output_path)
    logger.info(
        "Computed training-only band stats from %d train patches -> %s",
        len(local_s2_paths),
        output_path,
    )
    return stats


def normalize_s2_image(
    image: np.ndarray,
    norm_mode: NormMode,
    mean_dn: np.ndarray | None = None,
    std_dn: np.ndarray | None = None,
    clip_max_dn: float | None = 10000.0,
    z_clip: float | None = 10.0,
) -> np.ndarray:
    """Normalize a [C, H, W] Sentinel-2 image into float32."""
    x = image.astype(np.float32, copy=True)
    if clip_max_dn is not None:
        np.clip(x, 0.0, clip_max_dn, out=x)
    else:
        np.maximum(x, 0.0, out=x)

    if norm_mode == "scale_10k":
        x /= 10000.0
        return x

    if norm_mode == "zscore":
        if mean_dn is None or std_dn is None:
            raise ValueError("zscore normalization requires training mean_dn and std_dn")
        if mean_dn.shape[0] != x.shape[0] or std_dn.shape[0] != x.shape[0]:
            raise ValueError(
                f"Channel mismatch: image has {x.shape[0]}, stats have {mean_dn.shape[0]}"
            )
        safe_std = np.maximum(std_dn, 1e-6).reshape(-1, 1, 1)
        x = (x - mean_dn.reshape(-1, 1, 1)) / safe_std
        if z_clip is not None:
            np.clip(x, -z_clip, z_clip, out=x)
        return x

    raise ValueError(f"Unsupported norm_mode: {norm_mode!r}")


class SynchronizedTransform:
    """Synchronized geometric augmentations for [C, H, W] image & [H, W] mask tensors."""

    def __init__(
        self,
        hflip_prob: float = 0.5,
        vflip_prob: float = 0.5,
        rot90: bool = True,
        seed: int | None = None,
    ) -> None:
        self.hflip_prob = hflip_prob
        self.vflip_prob = vflip_prob
        self.rot90 = rot90
        self._rng = np.random.default_rng(seed) if seed is not None else None

    def _rand(self) -> float:
        if self._rng is not None:
            return float(self._rng.random())
        return float(torch.rand(1).item())

    def _randint(self, high: int) -> int:
        if self._rng is not None:
            return int(self._rng.integers(0, high))
        return int(torch.randint(0, high, (1,)).item())

    def __call__(
        self, image: torch.Tensor, mask: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor]:
        if self._rand() < self.hflip_prob:
            image = torch.flip(image, dims=[-1])
            mask = torch.flip(mask, dims=[-1])
        if self._rand() < self.vflip_prob:
            image = torch.flip(image, dims=[-2])
            mask = torch.flip(mask, dims=[-2])
        if self.rot90:
            k = self._randint(4)
            if k > 0:
                image = torch.rot90(image, k=k, dims=(-2, -1))
                mask = torch.rot90(mask, k=k, dims=(-2, -1))
        return image.contiguous(), mask.contiguous()

