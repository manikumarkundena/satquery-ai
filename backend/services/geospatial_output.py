"""Geospatial output generation (GeoTIFF + WGS84 RGBA map overlay) & CRS-safe area guards."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
import rasterio
from rasterio.crs import CRS
from rasterio.transform import Affine
from rasterio.warp import Resampling, calculate_default_transform, reproject

from ml.datasets.dfc2020_spec import CLASS_COLORS_HEX, CLASS_NAMES, IGNORE_INDEX


class GeospatialMetadataError(ValueError):
    """Raised when raster CRS or geotransform is missing, identity, or non-metric."""


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.lstrip("#")
    return (
        int(cleaned[0:2], 16),
        int(cleaned[2:4], 16),
        int(cleaned[4:6], 16),
    )


def validate_metric_georeferencing(crs: CRS | None, transform: Affine) -> float:
    """Validate that a raster has a real projected metric CRS and non-identity transform.

    Explicitly rejects benchmark rasters with identity geotransforms or missing CRS
    so physical land-cover area is never fabricated.

    Returns pixel area in square meters.
    """
    if crs is None:
        raise GeospatialMetadataError(
            "Cannot compute physical land-cover area: raster has no CRS."
        )
    if transform == Affine.identity():
        raise GeospatialMetadataError(
            "Cannot compute physical land-cover area: raster uses an identity geotransform "
            "(e.g. stripped benchmark patch). Real georeferenced imagery is required."
        )
    if crs.is_geographic:
        raise GeospatialMetadataError(
            f"Cannot compute metric pixel area directly in geographic CRS ({crs}). "
            "Reproject to a metric projected CRS (e.g. UTM or equal-area) first."
        )

    pixel_width = abs(float(transform.a))
    pixel_height = abs(float(transform.e))
    if pixel_width <= 0.0 or pixel_height <= 0.0:
        raise GeospatialMetadataError(
            f"Invalid pixel resolution in transform: width={pixel_width}, height={pixel_height}."
        )
    return pixel_width * pixel_height


def compute_georeferenced_class_areas(
    class_mask: np.ndarray,
    *,
    crs: CRS | None,
    transform: Affine,
) -> dict[str, Any]:
    """Compute physical per-class area statistics strictly from a valid metric raster."""
    pixel_area_m2 = validate_metric_georeferencing(crs, transform)

    valid_mask = class_mask != IGNORE_INDEX
    valid_pixels = int(valid_mask.sum())
    ignored_pixels = int((~valid_mask).sum())

    per_class: list[dict[str, Any]] = []
    for class_id, (class_name, color_hex) in enumerate(
        zip(CLASS_NAMES, CLASS_COLORS_HEX)
    ):
        px = int(((class_mask == class_id) & valid_mask).sum())
        area_m2 = px * pixel_area_m2
        pct = (100.0 * px / valid_pixels) if valid_pixels > 0 else 0.0
        per_class.append(
            {
                "class_id": class_id,
                "class_name": class_name,
                "color_hex": color_hex,
                "pixels": px,
                "area_m2": round(area_m2, 2),
                "area_hectares": round(area_m2 / 10_000.0, 4),
                "area_km2": round(area_m2 / 1_000_000.0, 6),
                "percentage_valid": round(pct, 3),
            }
        )

    return {
        "crs": str(crs),
        "pixel_area_m2": pixel_area_m2,
        "valid_pixels": valid_pixels,
        "ignored_pixels": ignored_pixels,
        "valid_area_km2": round((valid_pixels * pixel_area_m2) / 1_000_000.0, 6),
        "ignored_area_km2": round((ignored_pixels * pixel_area_m2) / 1_000_000.0, 6),
        "classes": per_class,
    }


def write_segmentation_geotiff(
    class_mask: np.ndarray,
    *,
    output_path: Path,
    crs: CRS,
    transform: Affine,
) -> Path:
    """Write a georeferenced uint8 GeoTIFF segmentation mask preserving CRS & transform."""
    validate_metric_georeferencing(crs, transform)
    if class_mask.ndim != 2:
        raise ValueError(f"Expected 2D [H, W] class mask, got shape {class_mask.shape}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    height, width = class_mask.shape
    profile = {
        "driver": "GTiff",
        "height": height,
        "width": width,
        "count": 1,
        "dtype": "uint8",
        "crs": crs,
        "transform": transform,
        "nodata": IGNORE_INDEX,
        "compress": "deflate",
        "tiled": True,
    }
    with rasterio.open(output_path, "w", **profile) as dst:
        dst.write(class_mask.astype(np.uint8), 1)
    return output_path


def write_wgs84_overlay_png(
    class_mask: np.ndarray,
    *,
    output_path: Path,
    crs: CRS,
    transform: Affine,
) -> tuple[Path, list[list[float]]]:
    """Reproject UTM class mask to EPSG:4326 (nearest neighbor) and save transparent RGBA PNG.

    Returns (output_path, [[west, north], [east, north], [east, south], [west, south]])
    for exact MapLibre GL 'image' source alignment.
    """
    validate_metric_georeferencing(crs, transform)
    height, width = class_mask.shape
    bounds = rasterio.transform.array_bounds(height, width, transform)
    dst_crs = CRS.from_epsg(4326)

    dst_transform, dst_width, dst_height = calculate_default_transform(
        crs, dst_crs, width, height, *bounds
    )
    warped = np.full((dst_height, dst_width), IGNORE_INDEX, dtype=np.uint8)
    reproject(
        source=class_mask.astype(np.uint8),
        destination=warped,
        src_transform=transform,
        src_crs=crs,
        dst_transform=dst_transform,
        dst_crs=dst_crs,
        resampling=Resampling.nearest,
        src_nodata=IGNORE_INDEX,
        dst_nodata=IGNORE_INDEX,
    )

    rgba = np.zeros((dst_height, dst_width, 4), dtype=np.uint8)
    for class_id, hex_color in enumerate(CLASS_COLORS_HEX):
        r, g, b = _hex_to_rgb(hex_color)
        mask = warped == class_id
        rgba[mask] = (r, g, b, 235)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, mode="RGBA").save(output_path, format="PNG")

    west, south, east, north = rasterio.transform.array_bounds(
        dst_height, dst_width, dst_transform
    )
    corners_wgs84 = [
        [round(float(west), 7), round(float(north), 7)],
        [round(float(east), 7), round(float(north), 7)],
        [round(float(east), 7), round(float(south), 7)],
        [round(float(west), 7), round(float(south), 7)],
    ]
    return output_path, corners_wgs84



def write_confidence_geotiff(
    confidence_hw: np.ndarray,
    *,
    output_path: Path,
    crs: CRS,
    transform: Affine,
) -> Path:
    """Persist per-pixel uncalibrated max softmax confidence [0..1] float32 GeoTIFF."""
    validate_metric_georeferencing(crs, transform)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    arr = np.where(np.isfinite(confidence_hw), confidence_hw, -1.0).astype(np.float32)
    h, w = arr.shape
    with rasterio.open(
        output_path,
        "w",
        driver="GTiff",
        height=h,
        width=w,
        count=1,
        dtype="float32",
        crs=crs,
        transform=transform,
        nodata=-1.0,
        compress="deflate",
    ) as dst:
        dst.write(arr, 1)
        dst.set_band_description(1, "uncalibrated_max_softmax_confidence")
    return output_path


def write_class_highlight_png(
    class_mask: np.ndarray,
    *,
    target_class_id: int,
    output_path: Path,
    crs: CRS,
    transform: Affine,
) -> tuple[Path, list[list[float]]]:
    """Render an RGBA overlay highlighting one predicted land-cover class in vivid color."""
    validate_metric_georeferencing(crs, transform)
    height, width = class_mask.shape
    bounds = rasterio.transform.array_bounds(height, width, transform)
    dst_crs = CRS.from_epsg(4326)

    dst_transform, dst_width, dst_height = calculate_default_transform(
        crs, dst_crs, width, height, *bounds
    )
    warped = np.full((dst_height, dst_width), IGNORE_INDEX, dtype=np.uint8)
    reproject(
        source=class_mask.astype(np.uint8),
        destination=warped,
        src_transform=transform,
        src_crs=crs,
        dst_transform=dst_transform,
        dst_crs=dst_crs,
        resampling=Resampling.nearest,
        src_nodata=IGNORE_INDEX,
        dst_nodata=IGNORE_INDEX,
    )

    rgba = np.zeros((dst_height, dst_width, 4), dtype=np.uint8)
    # Subtle dark tint for valid non-target pixels so highlighted class pops cleanly
    other_valid = (warped != IGNORE_INDEX) & (warped != target_class_id)
    rgba[other_valid] = (15, 23, 42, 75)

    r, g, b = _hex_to_rgb(CLASS_COLORS_HEX[target_class_id])
    # Bright cyan-blue boost for Water so it stands out cleanly on dark & satellite maps
    if target_class_id == 7:
        r, g, b = (56, 189, 248)
    rgba[warped == target_class_id] = (r, g, b, 245)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, mode="RGBA").save(output_path, format="PNG")

    west, south, east, north = rasterio.transform.array_bounds(
        dst_height, dst_width, dst_transform
    )
    corners_wgs84 = [
        [round(float(west), 7), round(float(north), 7)],
        [round(float(east), 7), round(float(north), 7)],
        [round(float(east), 7), round(float(south), 7)],
        [round(float(west), 7), round(float(south), 7)],
    ]
    return output_path, corners_wgs84



def write_confidence_geotiff(
    confidence_hw: np.ndarray,
    *,
    output_path: Path,
    crs: CRS,
    transform: Affine,
) -> Path:
    """Persist per-pixel uncalibrated max softmax confidence [0..1] float32 GeoTIFF."""
    validate_metric_georeferencing(crs, transform)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    arr = np.where(np.isfinite(confidence_hw), confidence_hw, -1.0).astype(np.float32)
    h, w = arr.shape
    with rasterio.open(
        output_path,
        "w",
        driver="GTiff",
        height=h,
        width=w,
        count=1,
        dtype="float32",
        crs=crs,
        transform=transform,
        nodata=-1.0,
        compress="deflate",
    ) as dst:
        dst.write(arr, 1)
        dst.set_band_description(1, "uncalibrated_max_softmax_confidence")
    return output_path


def write_spectral_index_overlay_png(
    index_arr: np.ndarray,
    valid_mask: np.ndarray,
    *,
    index_type: str,
    output_path: Path,
    crs: CRS,
    transform: Affine,
) -> tuple[Path, list[list[float]]]:
    """Reproject continuous spectral index [-1, 1] to EPSG:4326 and render scientific RGBA PNG."""
    validate_metric_georeferencing(crs, transform)
    height, width = index_arr.shape
    bounds = rasterio.transform.array_bounds(height, width, transform)
    dst_crs = CRS.from_epsg(4326)

    dst_transform, dst_width, dst_height = calculate_default_transform(
        crs, dst_crs, width, height, *bounds
    )
    src_val = np.where(valid_mask, np.clip(index_arr, -1.0, 1.0), -9999.0).astype(np.float32)
    warped = np.full((dst_height, dst_width), -9999.0, dtype=np.float32)
    reproject(
        source=src_val,
        destination=warped,
        src_transform=transform,
        src_crs=crs,
        dst_transform=dst_transform,
        dst_crs=dst_crs,
        resampling=Resampling.nearest,
        src_nodata=-9999.0,
        dst_nodata=-9999.0,
    )

    rgba = np.zeros((dst_height, dst_width, 4), dtype=np.uint8)
    valid_w = warped > -2.0

    if index_type == "NDVI":
        # Water/barren -> sparse -> moderate -> dense vegetation
        stops = [
            (-1.0, (30, 58, 138)),
            (0.0, (148, 163, 184)),
            (0.2, (217, 179, 92)),
            (0.45, (101, 163, 13)),
            (0.75, (21, 128, 61)),
            (1.0, (6, 78, 59)),
        ]
    elif index_type == "NDWI":
        # Dry land -> moist -> open water
        stops = [
            (-1.0, (120, 53, 15)),
            (-0.2, (180, 130, 80)),
            (0.0, (148, 163, 184)),
            (0.15, (56, 189, 248)),
            (0.4, (2, 132, 199)),
            (1.0, (30, 58, 138)),
        ]
    else:  # NDBI
        # Vegetation/water -> mixed -> dense built-up
        stops = [
            (-1.0, (21, 128, 61)),
            (-0.2, (100, 116, 139)),
            (0.0, (203, 213, 225)),
            (0.15, (245, 158, 11)),
            (0.35, (234, 88, 12)),
            (1.0, (185, 28, 28)),
        ]

    vals = warped[valid_w]
    xs = np.array([s[0] for s in stops], dtype=np.float32)
    rs = np.interp(vals, xs, [s[1][0] for s in stops]).astype(np.uint8)
    gs = np.interp(vals, xs, [s[1][1] for s in stops]).astype(np.uint8)
    bs = np.interp(vals, xs, [s[1][2] for s in stops]).astype(np.uint8)
    rgba[valid_w] = np.stack([rs, gs, bs, np.full_like(rs, 230)], axis=-1)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, mode="RGBA").save(output_path, format="PNG")

    west, south, east, north = rasterio.transform.array_bounds(
        dst_height, dst_width, dst_transform
    )
    corners_wgs84 = [
        [round(float(west), 7), round(float(north), 7)],
        [round(float(east), 7), round(float(north), 7)],
        [round(float(east), 7), round(float(south), 7)],
        [round(float(west), 7), round(float(south), 7)],
    ]
    return output_path, corners_wgs84



def write_confidence_geotiff(
    confidence_hw: np.ndarray,
    *,
    output_path: Path,
    crs: CRS,
    transform: Affine,
) -> Path:
    """Persist per-pixel uncalibrated max softmax confidence [0..1] float32 GeoTIFF."""
    validate_metric_georeferencing(crs, transform)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    arr = np.where(np.isfinite(confidence_hw), confidence_hw, -1.0).astype(np.float32)
    h, w = arr.shape
    with rasterio.open(
        output_path,
        "w",
        driver="GTiff",
        height=h,
        width=w,
        count=1,
        dtype="float32",
        crs=crs,
        transform=transform,
        nodata=-1.0,
        compress="deflate",
    ) as dst:
        dst.write(arr, 1)
        dst.set_band_description(1, "uncalibrated_max_softmax_confidence")
    return output_path


def write_change_mask_overlay_png(
    change_code: np.ndarray,
    *,
    output_path: Path,
    crs: CRS,
    transform: Affine,
    palette: dict[int, tuple[int, int, int, int]],
) -> tuple[Path, list[list[float]]]:
    """Render a categorical change-detection RGBA overlay in EPSG:4326."""
    validate_metric_georeferencing(crs, transform)
    height, width = change_code.shape
    bounds = rasterio.transform.array_bounds(height, width, transform)
    dst_crs = CRS.from_epsg(4326)

    dst_transform, dst_width, dst_height = calculate_default_transform(
        crs, dst_crs, width, height, *bounds
    )
    warped = np.full((dst_height, dst_width), IGNORE_INDEX, dtype=np.uint8)
    reproject(
        source=change_code.astype(np.uint8),
        destination=warped,
        src_transform=transform,
        src_crs=crs,
        dst_transform=dst_transform,
        dst_crs=dst_crs,
        resampling=Resampling.nearest,
        src_nodata=IGNORE_INDEX,
        dst_nodata=IGNORE_INDEX,
    )

    rgba = np.zeros((dst_height, dst_width, 4), dtype=np.uint8)
    for code, color in palette.items():
        rgba[warped == code] = color

    output_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, mode="RGBA").save(output_path, format="PNG")

    west, south, east, north = rasterio.transform.array_bounds(
        dst_height, dst_width, dst_transform
    )
    corners_wgs84 = [
        [round(float(west), 7), round(float(north), 7)],
        [round(float(east), 7), round(float(north), 7)],
        [round(float(east), 7), round(float(south), 7)],
        [round(float(west), 7), round(float(south), 7)],
    ]
    return output_path, corners_wgs84



def write_confidence_geotiff(
    confidence_hw: np.ndarray,
    *,
    output_path: Path,
    crs: CRS,
    transform: Affine,
) -> Path:
    """Persist per-pixel uncalibrated max softmax confidence [0..1] float32 GeoTIFF."""
    validate_metric_georeferencing(crs, transform)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    arr = np.where(np.isfinite(confidence_hw), confidence_hw, -1.0).astype(np.float32)
    h, w = arr.shape
    with rasterio.open(
        output_path,
        "w",
        driver="GTiff",
        height=h,
        width=w,
        count=1,
        dtype="float32",
        crs=crs,
        transform=transform,
        nodata=-1.0,
        compress="deflate",
    ) as dst:
        dst.write(arr, 1)
        dst.set_band_description(1, "uncalibrated_max_softmax_confidence")
    return output_path


def write_confidence_geotiff(
    confidence_hw: np.ndarray,
    *,
    output_path: Path,
    crs: CRS,
    transform: Affine,
) -> Path:
    """Persist per-pixel uncalibrated max softmax confidence [0..1] float32 GeoTIFF."""
    validate_metric_georeferencing(crs, transform)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    arr = np.where(np.isfinite(confidence_hw), confidence_hw, -1.0).astype(np.float32)
    h, w = arr.shape
    with rasterio.open(
        output_path,
        "w",
        driver="GTiff",
        height=h,
        width=w,
        count=1,
        dtype="float32",
        crs=crs,
        transform=transform,
        nodata=-1.0,
        compress="deflate",
    ) as dst:
        dst.write(arr, 1)
        dst.set_band_description(1, "uncalibrated_max_softmax_confidence")
    return output_path
