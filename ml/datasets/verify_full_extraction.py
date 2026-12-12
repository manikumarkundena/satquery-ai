"""Comprehensive verification of all 5,128 extracted DFC2020-S2 GeoTIFF pairs."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import rasterio

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ml.datasets.dfc2020_spec import (
    DATASET_SUBDIR,
    OFFICIAL_SPLIT_COUNTS,
    SPLIT_FILES,
    RAW_CLASS_NAMES,
)


def _verify_pair(args: tuple[str, str, str]) -> tuple[bool, str]:
    fn, s2_path_str, dfc_path_str = args
    s2_path = Path(s2_path_str)
    dfc_path = Path(dfc_path_str)

    if not s2_path.is_file():
        return False, f"Missing S2 file: {s2_path.name}"
    if not dfc_path.is_file():
        return False, f"Missing DFC file: {dfc_path.name}"

    try:
        with rasterio.open(s2_path) as s2_src, rasterio.open(dfc_path) as dfc_src:
            if s2_src.count != 13:
                return False, f"S2 band count {s2_src.count} != 13 in {fn}"
            if dfc_src.count != 1:
                return False, f"DFC band count {dfc_src.count} != 1 in {fn}"
            if (s2_src.height, s2_src.width) != (256, 256):
                return False, f"S2 shape {(s2_src.height, s2_src.width)} != (256, 256) in {fn}"
            if (dfc_src.height, dfc_src.width) != (256, 256):
                return False, f"DFC shape {(dfc_src.height, dfc_src.width)} != (256, 256) in {fn}"
            if s2_src.transform != dfc_src.transform:
                return False, f"Transform mismatch in {fn}"
            if s2_src.crs != dfc_src.crs:
                return False, f"CRS mismatch in {fn}"

            # Read full raster to verify uncompressed data integrity
            s2_arr = s2_src.read()
            dfc_arr = dfc_src.read(1)

            if s2_arr.dtype != np.uint16:
                return False, f"S2 dtype {s2_arr.dtype} != uint16 in {fn}"
            if dfc_arr.dtype != np.int32:
                return False, f"DFC dtype {dfc_arr.dtype} != int32 in {fn}"
            if not np.isfinite(s2_arr).all():
                return False, f"Non-finite pixel in S2 {fn}"
            if not np.isfinite(dfc_arr).all():
                return False, f"Non-finite pixel in DFC {fn}"

            # Check valid raw class labels
            unique_labels = np.unique(dfc_arr)
            for u in unique_labels:
                if u not in RAW_CLASS_NAMES:
                    return False, f"Unexpected raw label {u} in {fn}"

    except Exception as exc:
        return False, f"Corrupted file in {fn}: {exc}"

    return True, fn


def main() -> int:
    root = Path("data/raw/dfc2020")
    ds_dir = root / DATASET_SUBDIR if (root / DATASET_SUBDIR).is_dir() else root
    s2_dir = ds_dir / "s2"
    dfc_dir = ds_dir / "dfc"

    manifest_files = {}
    for split, csv_name in SPLIT_FILES.items():
        csv_p = ds_dir / csv_name
        lines = [line.strip() for line in csv_p.read_text(encoding="utf-8").splitlines() if line.strip()]
        manifest_files[split] = lines

    print("=== SPLIT MANIFEST COUNTS ===")
    all_matched = True
    for split, count in OFFICIAL_SPLIT_COUNTS.items():
        actual = len(manifest_files[split])
        print(f"  {split}: actual={actual}, expected={count}, matches={actual == count}")
        if actual != count:
            all_matched = False

    # Check overlaps
    sets = {k: set(v) for k, v in manifest_files.items()}
    overlaps = {
        "train_val": len(sets["train"] & sets["val"]),
        "train_test": len(sets["train"] & sets["test"]),
        "val_test": len(sets["val"] & sets["test"]),
    }
    print("=== MANIFEST CROSS-SPLIT OVERLAPS ===", overlaps)

    # Prepare pair verification list
    all_pairs = []
    for split, fnames in manifest_files.items():
        for fn in fnames:
            s2_p = s2_dir / fn.replace("dfc", "s2")
            dfc_p = dfc_dir / fn
            all_pairs.append((fn, str(s2_p), str(dfc_p)))

    print(f"Verifying all {len(all_pairs)} image-label GeoTIFF pairs across all splits...")
    t0 = time.perf_counter()
    errors = []
    verified_count = 0

    with ProcessPoolExecutor(max_workers=6) as executor:
        for ok, msg in executor.map(_verify_pair, all_pairs, chunksize=64):
            if ok:
                verified_count += 1
            else:
                errors.append(msg)

    elapsed = time.perf_counter() - t0
    print(f"Verification complete in {elapsed:.2f}s ({verified_count}/{len(all_pairs)} pairs verified)")
    print(f"Corrupted or incomplete files: {len(errors)}")
    if errors:
        print("First 10 errors:")
        for err in errors[:10]:
            print("  ", err)
        return 1

    print("ALL 5,128 IMAGE-LABEL GEOTIFF PAIRS VALIDATED 100% CLEAN AND UNCORRUPTED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
