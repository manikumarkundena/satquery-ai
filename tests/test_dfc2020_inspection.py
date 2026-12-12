"""Automated tests for Milestone 1: DFC2020 specification & inspection pipeline."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
import rasterio
from rasterio.transform import from_origin

from ml.datasets.dfc2020_spec import (
    CLASS_NAMES,
    DATASET_SUBDIR,
    IGNORE_INDEX,
    NUM_CLASSES,
    S2_BAND_NAMES,
    SPLIT_FILES,
    map_dfc2020_mask,
)
from ml.datasets.download_dfc2020 import _select_evenly_spaced
from ml.datasets.inspect_dataset import inspect_dfc2020_dataset


def _write_geotiff(
    path: Path,
    array: np.ndarray,
    crs: str = "EPSG:4326",
    transform=None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if transform is None:
        transform = from_origin(0.0, 0.0, 1.0, 1.0)
    count, height, width = array.shape
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=height,
        width=width,
        count=count,
        dtype=array.dtype,
        crs=crs,
        transform=transform,
    ) as dst:
        dst.write(array)


class TestDFC2020Spec(unittest.TestCase):
    def test_mask_mapping_values(self) -> None:
        raw = np.array([[0, 1, 2, 3, 4, 5], [6, 7, 8, 9, 10, 99]], dtype=np.int32)
        mapped = map_dfc2020_mask(raw)
        expected = np.array(
            [[255, 0, 1, 255, 2, 3], [4, 5, 255, 6, 7, 255]], dtype=np.uint8
        )
        np.testing.assert_array_equal(mapped, expected)
        self.assertEqual(NUM_CLASSES, len(CLASS_NAMES))
        self.assertEqual(IGNORE_INDEX, 255)


class TestDFC2020InspectionPipeline(unittest.TestCase):
    def _create_synthetic_dataset(
        self,
        root: Path,
        duplicate_content: bool = False,
        overlap_geo: bool = False,
    ) -> Path:
        ds_dir = root / DATASET_SUBDIR
        s2_dir = ds_dir / "s2"
        dfc_dir = ds_dir / "dfc"

        rng = np.random.default_rng(42)
        split_entries = {
            "train": ["ROIs0000_test_dfc_0_p1.tif", "ROIs0000_test_dfc_0_p2.tif"],
            "val": ["ROIs0000_test_dfc_0_p3.tif"],
            "test": ["ROIs0000_test_dfc_0_p4.tif"],
        }
        for split, csv_name in SPLIT_FILES.items():
            (ds_dir / csv_name).parent.mkdir(parents=True, exist_ok=True)
            (ds_dir / csv_name).write_text(
                "\n".join(split_entries[split]) + "\n", encoding="utf-8"
            )

        # Distinct non-overlapping UTM boxes unless overlap_geo=True
        offsets = {
            "ROIs0000_test_dfc_0_p1.tif": (500000.0, 5000000.0),
            "ROIs0000_test_dfc_0_p2.tif": (505000.0, 5000000.0),
            "ROIs0000_test_dfc_0_p3.tif": (510000.0, 5000000.0),
            "ROIs0000_test_dfc_0_p4.tif": (
                (500000.0, 5000000.0) if overlap_geo else (515000.0, 5000000.0)
            ),
        }

        base_img = rng.integers(100, 4000, size=(len(S2_BAND_NAMES), 32, 32), dtype=np.uint16)
        for idx, (split, fnames) in enumerate(split_entries.items()):
            for j, fn in enumerate(fnames):
                s2_fn = fn.replace("dfc", "s2")
                if duplicate_content and fn in ("ROIs0000_test_dfc_0_p1.tif", "ROIs0000_test_dfc_0_p3.tif"):
                    img = base_img.copy()
                else:
                    img = rng.integers(
                        100 + idx * 50 + j * 10,
                        5000,
                        size=(len(S2_BAND_NAMES), 32, 32),
                        dtype=np.uint16,
                    )
                lbl = np.full((1, 32, 32), 1, dtype=np.int32)
                lbl[0, :10, :] = 10
                lbl[0, 10:15, :] = 7

                x0, y0 = offsets[fn]
                transform = from_origin(x0, y0, 10.0, 10.0)
                _write_geotiff(s2_dir / s2_fn, img, crs="EPSG:32632", transform=transform)
                _write_geotiff(dfc_dir / fn, lbl, crs="EPSG:32632", transform=transform)

        return root

    def test_synthetic_inspection_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._create_synthetic_dataset(Path(tmp))
            report_path = Path(tmp) / "report.json"
            preview_path = Path(tmp) / "preview.png"
            report = inspect_dfc2020_dataset(
                data_dir=root,
                report_path=report_path,
                preview_path=preview_path,
            )
            self.assertTrue(report_path.exists())
            self.assertTrue(preview_path.exists())
            loaded = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertFalse(loaded["manifest_integrity"]["has_filename_leakage"])
            self.assertFalse(loaded["leakage_checks"]["has_content_leakage"])
            self.assertFalse(
                loaded["leakage_checks"]["geospatial_overlap"]["has_spatial_overlap"]
            )
            self.assertEqual(loaded["splits"]["train"]["inspected_local_pairs"], 2)
            self.assertEqual(loaded["splits"]["val"]["inspected_local_pairs"], 1)
            self.assertEqual(loaded["splits"]["test"]["inspected_local_pairs"], 1)

    def test_detects_content_and_spatial_leakage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._create_synthetic_dataset(
                Path(tmp), duplicate_content=True, overlap_geo=True
            )
            report = inspect_dfc2020_dataset(data_dir=root)
            self.assertTrue(report["leakage_checks"]["has_content_leakage"])
            self.assertTrue(
                report["leakage_checks"]["geospatial_overlap"]["has_spatial_overlap"]
            )

    def test_deterministic_sampling(self) -> None:
        items = [f"item_{i}.tif" for i in range(100)]
        first = _select_evenly_spaced(items, 12)
        second = _select_evenly_spaced(items, 12)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 12)
        self.assertEqual(len(set(first)), 12)

    def test_real_downloaded_sample_if_present(self) -> None:
        real_root = Path("data/raw/dfc2020")
        if not (real_root / DATASET_SUBDIR / SPLIT_FILES["train"]).exists():
            self.skipTest("Real DFC2020 sample data not downloaded locally")
        report = inspect_dfc2020_dataset(data_dir=real_root, max_samples_per_split=16)
        self.assertTrue(report["manifest_integrity"]["matches_expected_counts"])
        self.assertFalse(report["manifest_integrity"]["has_filename_leakage"])
        self.assertFalse(report["leakage_checks"]["has_content_leakage"])
        total_inspected = 0
        for split in ("train", "val", "test"):
            sr = report["splits"][split]
            self.assertEqual(sr["inspected_local_pairs"], 16)
            total_inspected += sr["inspected_local_pairs"]
            self.assertEqual(sr["unexpected_raw_labels"], [])
            self.assertEqual(sr["crs_mismatch_count"], 0)
            self.assertEqual(sr["transform_mismatch_count"], 0)
            self.assertEqual(sr["bounds_mismatch_count"], 0)
            self.assertEqual(sr["spatial_shape_mismatch_count"], 0)
            self.assertEqual(sr["band_stats"]["nan_or_inf_count"], 0)
            self.assertIn("(13, 256, 256)", sr["s2_shapes"])
            self.assertIn("(256, 256)", sr["dfc_shapes"])
        self.assertEqual(total_inspected, 48)


if __name__ == "__main__":
    unittest.main()

