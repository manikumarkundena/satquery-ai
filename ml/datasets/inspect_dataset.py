"""Reproducible streaming dataset inspection pipeline for Copernicus-Bench DFC2020-S2.

Validates split manifests, checks for filename/content/geospatial leakage across
splits, streams GeoTIFF rasters to compute band statistics and class distributions
without loading the dataset into memory, and writes a JSON report plus an optional
RGB + ground-truth preview figure.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
import hashlib
import json
import logging
from pathlib import Path
import sys
from typing import Any

import matplotlib
matplotlib.use("Agg")
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch
import matplotlib.pyplot as plt
import numpy as np
import rasterio
from shapely.geometry import box

# Allow direct execution as `python ml/datasets/inspect_dataset.py`
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ml.datasets.dfc2020_spec import (  # noqa: E402
    CLASS_COLORS_HEX,
    CLASS_NAMES,
    DATASET_SUBDIR,
    IGNORE_INDEX,
    NUM_CLASSES,
    OFFICIAL_SPLIT_COUNTS,
    RAW_CLASS_NAMES,
    S2_BAND_NAMES,
    S2_RGB_INDICES,
    SPLIT_FILES,
    map_dfc2020_mask,
)

logger = logging.getLogger("satquery.inspect_dataset")


@dataclass
class BandStatsAccumulator:
    """Streaming per-band summary statistics using float64 sums."""

    num_bands: int
    pixel_count: int = 0
    band_sum: np.ndarray = field(init=False)
    band_sq_sum: np.ndarray = field(init=False)
    band_min: np.ndarray = field(init=False)
    band_max: np.ndarray = field(init=False)
    above_10k_count: np.ndarray = field(init=False)
    nan_or_inf_count: int = 0

    def __post_init__(self) -> None:
        self.band_sum = np.zeros(self.num_bands, dtype=np.float64)
        self.band_sq_sum = np.zeros(self.num_bands, dtype=np.float64)
        self.band_min = np.full(self.num_bands, np.inf, dtype=np.float64)
        self.band_max = np.full(self.num_bands, -np.inf, dtype=np.float64)
        self.above_10k_count = np.zeros(self.num_bands, dtype=np.int64)

    def update(self, arr: np.ndarray) -> None:
        if arr.shape[0] != self.num_bands:
            raise ValueError(
                f"Expected {self.num_bands} bands, got {arr.shape[0]}"
            )
        f64 = arr.astype(np.float64, copy=False)
        non_finite = int(np.size(f64) - np.isfinite(f64).sum())
        self.nan_or_inf_count += non_finite

        flat = f64.reshape(self.num_bands, -1)
        self.pixel_count += flat.shape[1]
        self.band_sum += flat.sum(axis=1)
        self.band_sq_sum += np.square(flat).sum(axis=1)
        self.band_min = np.minimum(self.band_min, flat.min(axis=1))
        self.band_max = np.maximum(self.band_max, flat.max(axis=1))
        self.above_10k_count += (flat > 10000.0).sum(axis=1)

    def finalize(self) -> dict[str, Any]:
        if self.pixel_count == 0:
            return {"pixel_count": 0, "bands": {}}
        mean = self.band_sum / self.pixel_count
        var = np.maximum(0.0, self.band_sq_sum / self.pixel_count - np.square(mean))
        std = np.sqrt(var)
        bands: dict[str, dict[str, float | int]] = {}
        for idx, name in enumerate(S2_BAND_NAMES[: self.num_bands]):
            bands[name] = {
                "min": float(self.band_min[idx]),
                "max": float(self.band_max[idx]),
                "mean_dn": round(float(mean[idx]), 3),
                "std_dn": round(float(std[idx]), 3),
                "mean_scaled_10k": round(float(mean[idx] / 10000.0), 5),
                "std_scaled_10k": round(float(std[idx] / 10000.0), 5),
                "pct_above_10000": round(
                    100.0 * float(self.above_10k_count[idx]) / self.pixel_count, 4
                ),
            }
        return {
            "pixel_count_per_band": int(self.pixel_count),
            "nan_or_inf_count": int(self.nan_or_inf_count),
            "bands": bands,
        }


def _is_dummy_pixel_bounds(crs_str: str | None, res: tuple[float, float], bounds: Any) -> bool:
    """Detect stripped/pixel-grid transforms (e.g. EPSG:4326, res=(1,1), bounds=[0,256])."""
    return (
        crs_str == "EPSG:4326"
        and tuple(round(float(r), 6) for r in res) == (1.0, 1.0)
        and round(float(bounds.left), 6) == 0.0
        and round(float(bounds.top), 6) == 0.0
        and round(float(bounds.right), 6) > 1.0
        and round(float(bounds.bottom), 6) > 1.0
    )


def _resolve_dataset_dir(data_dir: Path) -> Path:
    if (data_dir / DATASET_SUBDIR).is_dir():
        return data_dir / DATASET_SUBDIR
    return data_dir


def _load_split_manifests(dataset_dir: Path) -> dict[str, list[str]]:
    manifests: dict[str, list[str]] = {}
    for split, csv_name in SPLIT_FILES.items():
        csv_path = dataset_dir / csv_name
        if not csv_path.exists():
            raise FileNotFoundError(f"Missing official split CSV: {csv_path}")
        manifests[split] = [
            line.strip()
            for line in csv_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    return manifests


def _check_split_filename_overlap(manifests: dict[str, list[str]]) -> dict[str, Any]:
    split_sets = {split: set(names) for split, names in manifests.items()}
    overlaps = {
        "train_val": sorted(split_sets["train"] & split_sets["val"]),
        "train_test": sorted(split_sets["train"] & split_sets["test"]),
        "val_test": sorted(split_sets["val"] & split_sets["test"]),
    }
    internal_dups = {
        split: len(names) - len(split_sets[split])
        for split, names in manifests.items()
    }
    return {
        "official_counts": {k: len(v) for k, v in manifests.items()},
        "expected_official_counts": OFFICIAL_SPLIT_COUNTS,
        "matches_expected_counts": all(
            len(manifests[k]) == OFFICIAL_SPLIT_COUNTS[k] for k in SPLIT_FILES
        ),
        "internal_duplicate_filenames": internal_dups,
        "cross_split_filename_overlaps": {k: len(v) for k, v in overlaps.items()},
        "has_filename_leakage": any(len(v) > 0 for v in overlaps.values()),
    }


def _check_geospatial_overlap(
    geoms_by_split: dict[str, list[tuple[str, str, Any]]],
) -> dict[str, Any]:
    """Check bounding-box intersection across splits when real geocoordinates exist."""
    overlaps: dict[str, int] = {}
    pairs = [("train", "val"), ("train", "test"), ("val", "test")]
    for a, b in pairs:
        count = 0
        for _, crs_a, geom_a in geoms_by_split.get(a, []):
            for _, crs_b, geom_b in geoms_by_split.get(b, []):
                if crs_a == crs_b and geom_a.intersects(geom_b):
                    count += 1
        overlaps[f"{a}_{b}"] = count
    return {
        "cross_split_bbox_intersections": overlaps,
        "has_spatial_overlap": any(v > 0 for v in overlaps.values()),
    }


def inspect_dfc2020_dataset(
    data_dir: Path,
    report_path: Path | None = None,
    preview_path: Path | None = None,
    max_samples_per_split: int | None = None,
) -> dict[str, Any]:
    """Run streaming validation & statistical inspection on DFC2020-S2."""
    dataset_dir = _resolve_dataset_dir(data_dir)
    if not dataset_dir.exists():
        raise FileNotFoundError(f"Dataset directory does not exist: {dataset_dir}")

    manifests = _load_split_manifests(dataset_dir)
    manifest_checks = _check_split_filename_overlap(manifests)

    s2_dir = dataset_dir / "s2"
    dfc_dir = dataset_dir / "dfc"

    split_reports: dict[str, Any] = {}
    hashes_by_split: dict[str, dict[str, str]] = {s: {} for s in SPLIT_FILES}
    real_geoms_by_split: dict[str, list[tuple[str, str, Any]]] = {s: [] for s in SPLIT_FILES}
    preview_candidates: list[tuple[str, Path, Path]] = []

    for split, all_fnames in manifests.items():
        present_fnames = [
            fn
            for fn in all_fnames
            if (dfc_dir / fn).is_file() and (s2_dir / fn.replace("dfc", "s2")).is_file()
        ]
        if max_samples_per_split is not None:
            present_fnames = present_fnames[:max_samples_per_split]

        missing_pairs = len(all_fnames) - len(
            [
                fn
                for fn in all_fnames
                if (dfc_dir / fn).is_file() and (s2_dir / fn.replace("dfc", "s2")).is_file()
            ]
        )

        band_acc = BandStatsAccumulator(num_bands=len(S2_BAND_NAMES))
        raw_class_counts: Counter[int] = Counter()
        mapped_class_counts: Counter[int] = Counter()
        unexpected_raw_labels: set[int] = set()
        s2_shapes: Counter[str] = Counter()
        s2_dtypes: Counter[str] = Counter()
        dfc_shapes: Counter[str] = Counter()
        dfc_dtypes: Counter[str] = Counter()
        crs_values: Counter[str] = Counter()
        dummy_transform_count = 0
        real_transform_count = 0
        crs_mismatch_count = 0
        transform_mismatch_count = 0
        bounds_mismatch_count = 0
        spatial_shape_mismatch_count = 0
        s2_nodata_values: Counter[str] = Counter()
        dfc_nodata_values: Counter[str] = Counter()
        anomalies: list[str] = []

        for fn in present_fnames:
            dfc_path = dfc_dir / fn
            s2_path = s2_dir / fn.replace("dfc", "s2")

            if len(preview_candidates) < 4 and split == "val":
                preview_candidates.append((fn, s2_path, dfc_path))

            with rasterio.open(s2_path) as s2_src, rasterio.open(dfc_path) as dfc_src:
                s2_arr = s2_src.read()
                dfc_arr = dfc_src.read(1)
                hashes_by_split[split][fn] = hashlib.sha256(s2_arr.tobytes()).hexdigest()

                s2_shapes[str(s2_arr.shape)] += 1
                s2_dtypes[str(s2_arr.dtype)] += 1
                dfc_shapes[str(dfc_arr.shape)] += 1
                dfc_dtypes[str(dfc_arr.dtype)] += 1
                s2_nodata_values[str(s2_src.nodata)] += 1
                dfc_nodata_values[str(dfc_src.nodata)] += 1

                if s2_arr.shape[1:] != dfc_arr.shape:
                    spatial_shape_mismatch_count += 1
                    anomalies.append(
                        f"Shape mismatch in {fn}: s2={s2_arr.shape}, dfc={dfc_arr.shape}"
                    )

                s2_crs = s2_src.crs.to_string() if s2_src.crs else None
                dfc_crs = dfc_src.crs.to_string() if dfc_src.crs else None
                crs_values[str(s2_crs)] += 1
                if s2_crs != dfc_crs:
                    crs_mismatch_count += 1
                    anomalies.append(f"CRS mismatch in {fn}: s2={s2_crs}, dfc={dfc_crs}")

                if s2_src.transform != dfc_src.transform:
                    transform_mismatch_count += 1
                    anomalies.append(
                        f"Transform mismatch in {fn}: s2={s2_src.transform}, dfc={dfc_src.transform}"
                    )
                if s2_src.bounds != dfc_src.bounds:
                    bounds_mismatch_count += 1
                    anomalies.append(
                        f"Bounds mismatch in {fn}: s2={s2_src.bounds}, dfc={dfc_src.bounds}"
                    )

                if _is_dummy_pixel_bounds(s2_crs, s2_src.res, s2_src.bounds):
                    dummy_transform_count += 1
                else:
                    real_transform_count += 1
                    if s2_crs is not None:
                        b = s2_src.bounds
                        real_geoms_by_split[split].append(
                            (fn, s2_crs, box(b.left, b.bottom, b.right, b.top))
                        )

                band_acc.update(s2_arr)

                u_raw, c_raw = np.unique(dfc_arr, return_counts=True)
                for val, cnt in zip(u_raw.tolist(), c_raw.tolist()):
                    raw_class_counts[int(val)] += int(cnt)
                    if int(val) not in RAW_CLASS_NAMES:
                        unexpected_raw_labels.add(int(val))

                mapped = map_dfc2020_mask(dfc_arr)
                u_map, c_map = np.unique(mapped, return_counts=True)
                for val, cnt in zip(u_map.tolist(), c_map.tolist()):
                    mapped_class_counts[int(val)] += int(cnt)

        total_label_pixels = sum(mapped_class_counts.values())
        total_valid_pixels = sum(
            cnt for cls_id, cnt in mapped_class_counts.items() if cls_id != IGNORE_INDEX
        )

        raw_dist = {
            f"{k}:{RAW_CLASS_NAMES.get(k, 'Unknown')}": {
                "pixels": int(raw_class_counts[k]),
                "pct": round(100.0 * raw_class_counts[k] / max(1, total_label_pixels), 4),
            }
            for k in sorted(raw_class_counts)
        }

        mapped_dist = {
            CLASS_NAMES[cls_id]: {
                "train_id": cls_id,
                "pixels": int(mapped_class_counts.get(cls_id, 0)),
                "pct_of_valid": round(
                    100.0 * mapped_class_counts.get(cls_id, 0) / max(1, total_valid_pixels),
                    4,
                ),
            }
            for cls_id in range(NUM_CLASSES)
        }
        mapped_dist["Ignored(255)"] = {
            "train_id": IGNORE_INDEX,
            "pixels": int(mapped_class_counts.get(IGNORE_INDEX, 0)),
            "pct_of_total": round(
                100.0
                * mapped_class_counts.get(IGNORE_INDEX, 0)
                / max(1, total_label_pixels),
                4,
            ),
        }

        split_reports[split] = {
            "official_manifest_count": len(all_fnames),
            "inspected_local_pairs": len(present_fnames),
            "missing_local_pairs": missing_pairs,
            "s2_shapes": dict(s2_shapes),
            "s2_dtypes": dict(s2_dtypes),
            "dfc_shapes": dict(dfc_shapes),
            "dfc_dtypes": dict(dfc_dtypes),
            "crs_counts": dict(crs_values),
            "crs_mismatch_count": crs_mismatch_count,
            "transform_mismatch_count": transform_mismatch_count,
            "bounds_mismatch_count": bounds_mismatch_count,
            "spatial_shape_mismatch_count": spatial_shape_mismatch_count,
            "s2_nodata_values": dict(s2_nodata_values),
            "dfc_nodata_values": dict(dfc_nodata_values),
            "dummy_pixel_transform_count": dummy_transform_count,
            "real_georeferenced_transform_count": real_transform_count,
            "unexpected_raw_labels": sorted(unexpected_raw_labels),
            "band_stats": band_acc.finalize(),
            "raw_label_distribution": raw_dist,
            "mapped_8class_distribution": mapped_dist,
            "anomalies": anomalies,
        }

    # Content-hash duplicate check across splits
    cross_split_hash_dups: dict[str, int] = {}
    for a, b in [("train", "val"), ("train", "test"), ("val", "test")]:
        set_a = set(hashes_by_split[a].values())
        set_b = set(hashes_by_split[b].values())
        cross_split_hash_dups[f"{a}_{b}"] = len(set_a & set_b)

    geo_overlap = _check_geospatial_overlap(real_geoms_by_split)

    # Fall back to any split for preview if val had fewer than 4
    if len(preview_candidates) < 4:
        for split in SPLIT_FILES:
            for fn in manifests[split]:
                dfc_path = dfc_dir / fn
                s2_path = s2_dir / fn.replace("dfc", "s2")
                if dfc_path.is_file() and s2_path.is_file():
                    item = (fn, s2_path, dfc_path)
                    if item not in preview_candidates:
                        preview_candidates.append(item)
                if len(preview_candidates) >= 4:
                    break

    if preview_path is not None and preview_candidates:
        _render_preview(preview_candidates, preview_path)

    report: dict[str, Any] = {
        "dataset_dir": str(dataset_dir),
        "manifest_integrity": manifest_checks,
        "leakage_checks": {
            "cross_split_filename_overlaps": manifest_checks[
                "cross_split_filename_overlaps"
            ],
            "cross_split_sha256_duplicates": cross_split_hash_dups,
            "has_content_leakage": any(v > 0 for v in cross_split_hash_dups.values()),
            "geospatial_overlap": geo_overlap,
            "georeferencing_note": (
                "All inspected patches carry stripped pixel-grid transforms "
                "(EPSG:4326, res=(1,1), bounds=[0,256]); spatial distance between "
                "official Copernicus-Bench splits cannot be derived from TIFF headers."
                if all(
                    sr["real_georeferenced_transform_count"] == 0
                    for sr in split_reports.values()
                )
                else "Georeferenced transforms detected and checked for split bbox overlap."
            ),
        },
        "splits": split_reports,
        "preview_image": str(preview_path) if (preview_path and preview_candidates) else None,
    }

    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    return report


def _render_preview(
    samples: list[tuple[str, Path, Path]],
    output_path: Path,
) -> None:
    """Render an RGB + mapped ground-truth preview contact sheet."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    n = len(samples)
    fig, axes = plt.subplots(n, 2, figsize=(9, 4 * n), squeeze=False)

    cmap = ListedColormap(list(CLASS_COLORS_HEX)).with_extremes(bad="#000000")

    for row, (fn, s2_path, dfc_path) in enumerate(samples):
        with rasterio.open(s2_path) as s2_src:
            # Read 1-based band indices for R(B04), G(B03), B(B02)
            rgb = s2_src.read([i + 1 for i in S2_RGB_INDICES]).astype(np.float32)
            rgb = np.transpose(rgb, (1, 2, 0))
            # Robust 2-98 percentile stretch for visualization
            p2, p98 = np.percentile(rgb, (2, 98))
            rgb_vis = np.clip((rgb - p2) / max(p98 - p2, 1e-6), 0.0, 1.0)

        with rasterio.open(dfc_path) as dfc_src:
            mapped = map_dfc2020_mask(dfc_src.read(1)).astype(np.float32)
            mapped[mapped == IGNORE_INDEX] = np.nan

        axes[row, 0].imshow(rgb_vis)
        axes[row, 0].set_title(f"S2 RGB: {fn}", fontsize=9)
        axes[row, 0].axis("off")

        axes[row, 1].imshow(
            mapped, cmap=cmap, vmin=0, vmax=NUM_CLASSES - 1, interpolation="nearest"
        )
        axes[row, 1].set_title("DFC2020 Ground Truth (8 classes)", fontsize=9)
        axes[row, 1].axis("off")

    legend_handles = [
        Patch(facecolor=CLASS_COLORS_HEX[i], edgecolor="black", label=CLASS_NAMES[i])
        for i in range(NUM_CLASSES)
    ]
    fig.legend(
        handles=legend_handles,
        loc="lower center",
        ncol=4,
        frameon=True,
        fontsize=8,
    )
    fig.suptitle("Copernicus-Bench DFC2020-S2 Sample Inspection", fontsize=12)
    plt.tight_layout(rect=(0.0, 0.06, 1.0, 0.97))
    fig.savefig(output_path, dpi=150)
    plt.close(fig)


def print_summary(report: dict[str, Any]) -> None:
    print("===== DFC2020 DATASET INSPECTION SUMMARY =====")
    print("Dataset dir:", report["dataset_dir"])
    mi = report["manifest_integrity"]
    print("Official manifest counts:", mi["official_counts"])
    print("Filename leakage detected:", mi["has_filename_leakage"])
    lc = report["leakage_checks"]
    print("Content SHA-256 leakage detected:", lc["has_content_leakage"])
    print("Georeferencing note:", lc["georeferencing_note"])

    for split, sr in report["splits"].items():
        print(
            f"\n[{split.upper()}] inspected={sr['inspected_local_pairs']} / "
            f"official={sr['official_manifest_count']} "
            f"(missing_local={sr['missing_local_pairs']})"
        )
        print(
            f"  S2 shapes={sr['s2_shapes']} dtypes={sr['s2_dtypes']} "
            f"CRS={sr['crs_counts']}"
        )
        print(f"  DFC shapes={sr['dfc_shapes']} dtypes={sr['dfc_dtypes']}")
        print(f"  Unexpected raw labels: {sr['unexpected_raw_labels']}")
        if sr["inspected_local_pairs"] > 0:
            active = {
                k: f"{v['pct_of_valid']}%"
                for k, v in sr["mapped_8class_distribution"].items()
                if k != "Ignored(255)" and v["pixels"] > 0
            }
            print("  8-class distribution (% valid pixels):", active)
    print("==============================================")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Inspect Copernicus-Bench DFC2020-S2")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("data/raw/dfc2020"),
        help="Root directory containing dfc2020_s1s2/ (default: data/raw/dfc2020)",
    )
    parser.add_argument(
        "--report-path",
        type=Path,
        default=Path("experiments/dfc2020_inspection_report.json"),
        help="Output JSON report path",
    )
    parser.add_argument(
        "--preview-path",
        type=Path,
        default=Path("experiments/dfc2020_sample_preview.png"),
        help="Output RGB + mask preview PNG path",
    )
    parser.add_argument(
        "--max-samples-per-split",
        type=int,
        default=None,
        help="Optional cap on local samples inspected per split",
    )
    parser.add_argument("--no-preview", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = parse_args(argv)
    report = inspect_dfc2020_dataset(
        data_dir=args.data_dir,
        report_path=args.report_path,
        preview_path=None if args.no_preview else args.preview_path,
        max_samples_per_split=args.max_samples_per_split,
    )
    print_summary(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
