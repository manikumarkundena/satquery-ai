"""PyTorch Dataset for Copernicus-Bench DFC2020-S2 land-cover segmentation."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Literal

import numpy as np
import rasterio
import torch
from torch.utils.data import Dataset

from ml.datasets.dfc2020_spec import (
    DATASET_SUBDIR,
    OFFICIAL_SPLIT_COUNTS,
    SPLIT_FILES,
    map_dfc2020_mask,
)
from ml.datasets.preprocessing import (
    BandPreset,
    NormMode,
    TrainBandStats,
    get_band_indices,
    get_band_names,
    normalize_s2_image,
)

SplitName = Literal["train", "val", "test"]


class DFC2020SegmentationDataset(Dataset):
    """Streaming PyTorch Dataset over Copernicus-Bench DFC2020-S2 GeoTIFF pairs."""

    def __init__(
        self,
        data_dir: Path | str,
        split: SplitName,
        band_preset: BandPreset = "rgb",
        norm_mode: NormMode = "zscore",
        train_stats: TrainBandStats | None = None,
        clip_max_dn: float | None = 10000.0,
        z_clip: float | None = 10.0,
        transform: Callable[[torch.Tensor, torch.Tensor], tuple[torch.Tensor, torch.Tensor]] | None = None,
        strict: bool = False,
        max_samples: int | None = None,
    ) -> None:
        if split not in SPLIT_FILES:
            raise ValueError(f"Invalid split {split!r}; expected one of {tuple(SPLIT_FILES)}")
        root = Path(data_dir)
        self.dataset_dir = root / DATASET_SUBDIR if (root / DATASET_SUBDIR).is_dir() else root
        self.split = split
        self.band_preset = band_preset
        self.band_names = get_band_names(band_preset)
        self.band_indices_0 = get_band_indices(self.band_names)
        self.band_indices_1 = [i + 1 for i in self.band_indices_0]
        self.norm_mode = norm_mode
        self.clip_max_dn = clip_max_dn
        self.z_clip = z_clip
        self.transform = transform

        if self.norm_mode == "zscore":
            if train_stats is None:
                raise ValueError("train_stats must be provided when norm_mode='zscore'")
            self.mean_dn, self.std_dn = train_stats.select_mean_std(self.band_names)
        else:
            self.mean_dn, self.std_dn = None, None

        csv_path = self.dataset_dir / SPLIT_FILES[split]
        if not csv_path.exists():
            raise FileNotFoundError(f"Official split manifest not found: {csv_path}")

        manifest_fnames = [
            line.strip()
            for line in csv_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

        s2_dir = self.dataset_dir / "s2"
        dfc_dir = self.dataset_dir / "dfc"

        self.samples: list[tuple[str, Path, Path]] = []
        missing: list[str] = []
        for fn in manifest_fnames:
            dfc_path = dfc_dir / fn
            s2_path = s2_dir / fn.replace("dfc", "s2")
            if dfc_path.is_file() and s2_path.is_file():
                self.samples.append((fn, s2_path, dfc_path))
            else:
                missing.append(fn)

        if strict and (missing or len(self.samples) != OFFICIAL_SPLIT_COUNTS[split]):
            raise FileNotFoundError(
                f"Strict split check failed for {split!r}: found {len(self.samples)}/"
                f"{OFFICIAL_SPLIT_COUNTS[split]} pairs (missing {len(missing)})."
            )

        if not self.samples:
            raise FileNotFoundError(
                f"No image-label pairs found for split {split!r} under {self.dataset_dir}"
            )

        if max_samples is not None:
            self.samples = self.samples[:max_samples]

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, index: int) -> dict[str, torch.Tensor | str]:
        fn, s2_path, dfc_path = self.samples[index]
        with rasterio.open(s2_path) as s2_src:
            img_raw = s2_src.read(self.band_indices_1)
        with rasterio.open(dfc_path) as dfc_src:
            mask_raw = dfc_src.read(1)

        img_norm = normalize_s2_image(
            img_raw,
            norm_mode=self.norm_mode,
            mean_dn=self.mean_dn,
            std_dn=self.std_dn,
            clip_max_dn=self.clip_max_dn,
            z_clip=self.z_clip,
        )
        mask_mapped = map_dfc2020_mask(mask_raw).astype(np.int64, copy=False)

        image_t = torch.from_numpy(img_norm)
        mask_t = torch.from_numpy(mask_mapped)

        if self.transform is not None:
            image_t, mask_t = self.transform(image_t, mask_t)

        return {"image": image_t, "mask": mask_t, "id": fn}

