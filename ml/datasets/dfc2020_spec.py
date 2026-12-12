"""Canonical specification for the Copernicus-Bench DFC2020-S2 dataset."""

from __future__ import annotations

from dataclasses import dataclass
import numpy as np

# Official TorchGeo Copernicus-Bench DFC2020-S2 archive metadata
COPERNICUS_BENCH_DFC2020_URL = (
    "https://huggingface.co/datasets/wangyi111/Copernicus-Bench/resolve/"
    "9d252acd3aa0e3da3128e05c6f028647f0e48e5f/l2_dfc2020_s1s2/dfc2020.zip"
)
COPERNICUS_BENCH_DFC2020_SHA256 = (
    "5fef94b3481489941f3d409db25615212cc17f906cee48fdbe29b7bccedbc9fd"
)
COPERNICUS_BENCH_DFC2020_SIZE_BYTES = 8_755_471_893
DATASET_SUBDIR = "dfc2020_s1s2"

SPLIT_FILES: dict[str, str] = {
    "train": "dfc-train-new.csv",
    "val": "dfc-val-new.csv",
    "test": "dfc-test-new.csv",
}

OFFICIAL_SPLIT_COUNTS: dict[str, int] = {
    "train": 3156,
    "val": 986,
    "test": 986,
}

# Sentinel-2 L1C TOA 13-band order verified in DFC2020 GeoTIFFs
S2_BAND_NAMES: tuple[str, ...] = (
    "B01",  # 442.7 nm, 60m native (Coastal aerosol)
    "B02",  # 492.4 nm, 10m native (Blue)
    "B03",  # 559.8 nm, 10m native (Green)
    "B04",  # 664.6 nm, 10m native (Red)
    "B05",  # 704.1 nm, 20m native (Vegetation Red Edge 1)
    "B06",  # 740.5 nm, 20m native (Vegetation Red Edge 2)
    "B07",  # 782.8 nm, 20m native (Vegetation Red Edge 3)
    "B08",  # 832.8 nm, 10m native (NIR)
    "B8A",  # 864.7 nm, 20m native (Narrow NIR)
    "B09",  # 945.1 nm, 60m native (Water vapour)
    "B10",  # 1373.5 nm, 60m native (SWIR - Cirrus)
    "B11",  # 1613.7 nm, 20m native (SWIR 1)
    "B12",  # 2202.4 nm, 20m native (SWIR 2)
)

S2_RGB_BANDS: tuple[str, str, str] = ("B04", "B03", "B02")
# 0-based channel indices for (R, G, B) inside 13-band stack
S2_RGB_INDICES: tuple[int, int, int] = (3, 2, 1)

# 10m high-res + 20m red-edge/SWIR bands useful for L2A compatibility (10 bands, excl. B01, B09, B10)
S2_10BAND_NAMES: tuple[str, ...] = (
    "B02",
    "B03",
    "B04",
    "B05",
    "B06",
    "B07",
    "B08",
    "B8A",
    "B11",
    "B12",
)

RAW_CLASS_NAMES: dict[int, str] = {
    0: "Background",
    1: "Forest",
    2: "Shrubland",
    3: "Savanna",
    4: "Grassland",
    5: "Wetlands",
    6: "Croplands",
    7: "Urban/Built-up",
    8: "Snow/Ice",
    9: "Barren",
    10: "Water",
}

IGNORE_INDEX = 255
NUM_CLASSES = 8

# Canonical mapping from raw DFC2020 labels (0..10) to contiguous 0..7 training IDs.
# Background (0), Savanna (3), and Snow/Ice (8) are mapped to IGNORE_INDEX (255).
RAW_TO_TRAIN_CLASS_MAP: dict[int, int] = {
    0: IGNORE_INDEX,
    1: 0,
    2: 1,
    3: IGNORE_INDEX,
    4: 2,
    5: 3,
    6: 4,
    7: 5,
    8: IGNORE_INDEX,
    9: 6,
    10: 7,
}

CLASS_NAMES: tuple[str, ...] = (
    "Forest",
    "Shrubland",
    "Grassland",
    "Wetlands",
    "Croplands",
    "Urban/Built-up",
    "Barren",
    "Water",
)

# Standard DFC2020 palette for the 8 active classes
CLASS_COLORS_HEX: tuple[str, ...] = (
    "#009900",  # 0: Forest
    "#c6b044",  # 1: Shrubland
    "#b6ff05",  # 2: Grassland
    "#27ff87",  # 3: Wetlands
    "#c24f44",  # 4: Croplands
    "#a5a5a5",  # 5: Urban/Built-up
    "#f9ffa4",  # 6: Barren
    "#1c0dff",  # 7: Water
)


@dataclass(frozen=True)
class DatasetProvenance:
    """Provenance and licensing metadata for DFC2020."""

    name: str = "Copernicus-Bench DFC2020-S2"
    upstream_contest: str = "IEEE GRSS Data Fusion Contest 2020 (DFC2020)"
    license: str = "CC BY 4.0"
    citation: str = (
        "Wang et al. (2025), Copernicus-Bench (arXiv:2503.11849); "
        "Schmitt et al. (2020), IEEE GRSS Data Fusion Contest 2020"
    )
    patch_size_px: int = 256
    gsd_meters: float = 10.0


# Precomputed lookup table for fast, safe vectorized mask mapping
_LUT = np.full(256, IGNORE_INDEX, dtype=np.uint8)
for _raw_id, _train_id in RAW_TO_TRAIN_CLASS_MAP.items():
    _LUT[_raw_id] = _train_id


def map_dfc2020_mask(raw_mask: np.ndarray) -> np.ndarray:
    """Map raw DFC2020 class IDs (0..10) to contiguous 0..7 labels with ignore=255.

    Any unexpected values outside 0..10 are mapped to IGNORE_INDEX (255).
    """
    out = np.full(raw_mask.shape, IGNORE_INDEX, dtype=np.uint8)
    valid = (raw_mask >= 0) & (raw_mask < len(_LUT))
    out[valid] = _LUT[raw_mask[valid]]
    return out

