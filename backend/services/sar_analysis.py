"""Sentinel-1 RTC SAR windowed acquisition, dB calibration, backscatter stats, and visualization.

Scientifically grounded processing:
- Source: Microsoft Planetary Computer `sentinel-1-rtc` (C-band 5.405 GHz IW GRD-RTC,
  Radiometrically Terrain Corrected gamma0 linear power float32 on projected 10 m UTM grid).
- Calibration: valid pixels (finite, != nodata -32768, > 0) converted to decibels:
    gamma0_dB = 10 * log10(gamma0_linear)
- Reprojection/resampling (when aligning to Sentinel-2 optical grid) is ALWAYS performed
  in linear power space before dB log conversion to preserve physical backscatter energy.
- SAR bands are strictly isolated from the locked 13-band optical Sentinel-2 U-Net.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import logging
import math
from pathlib import Path
import time
from typing import Any
import uuid

import numpy as np
from PIL import Image
from pyproj import Transformer
import rasterio
from rasterio.crs import CRS
from rasterio.features import geometry_mask
from rasterio.transform import Affine
from rasterio.warp import Resampling, calculate_default_transform, reproject, transform_bounds
from rasterio.windows import Window, from_bounds, transform as window_transform
from shapely.geometry import shape
from shapely.ops import transform as shapely_transform

from backend.core.config import Settings, get_settings
from backend.schemas.multimodal import (
    SARAnalysisRequest,
    SARAnalysisResponse,
    SARPolarizationStats,
    SARSceneResult,
)
from backend.services.aoi_validation import validate_aoi_geometry
from backend.services.geospatial_output import validate_metric_georeferencing
from backend.services.raster_cache import build_cache_key, get_raster_cache
from backend.services.sar_client import SARCompatibilityError, Sentinel1STACClient

logger = logging.getLogger("satquery.sar.analysis")

_SAR_GDAL_ENV = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.tiff",
    "GDAL_HTTP_MAX_RETRY": "4",
    "GDAL_HTTP_RETRY_DELAY": "1",
    "GDAL_HTTP_TIMEOUT": "45",
    "GDAL_HTTP_CONNECTTIMEOUT": "12",
    "GDAL_HTTP_MULTIPLEX": "NO",
    "VSI_CACHE": "TRUE",
    "VSI_CACHE_SIZE": "33554432",
}


@dataclass(frozen=True)
class AcquiredSARStack:
    """Georeferenced linear-power & dB Sentinel-1 RTC rasters over an AOI."""

    vv_linear: np.ndarray | None
    vh_linear: np.ndarray | None
    vv_db: np.ndarray | None
    vh_db: np.ndarray | None
    vv_vh_ratio_db: np.ndarray | None
    valid_mask: np.ndarray
    crs: CRS
    transform: Affine
    polarizations: tuple[str, ...]
    acquisition_time_sec: float
    cache_band_hits: int = 0
    cache_band_fetches: int = 0


def _compute_db_stats(name: str, db_arr: np.ndarray, valid_mask: np.ndarray) -> SARPolarizationStats:
    vals = db_arr[valid_mask]
    vals = vals[np.isfinite(vals)]
    if vals.size == 0:
        raise ValueError(f"No finite valid backscatter pixels for {name}.")
    return SARPolarizationStats(
        name=name,
        mean_db=round(float(np.mean(vals)), 3),
        median_db=round(float(np.median(vals)), 3),
        std_db=round(float(np.std(vals)), 3),
        min_db=round(float(np.min(vals)), 3),
        max_db=round(float(np.max(vals)), 3),
        p10_db=round(float(np.percentile(vals, 10)), 3),
        p90_db=round(float(np.percentile(vals, 90)), 3),
    )


def _normalize_u8(arr: np.ndarray, vmin: float, vmax: float) -> np.ndarray:
    norm = np.clip((arr - vmin) / max(vmax - vmin, 1e-6), 0.0, 1.0)
    return (norm * 255.0).astype(np.uint8)


def _write_sar_wgs84_png(
    rgba_utm: np.ndarray,
    *,
    output_path: Path,
    crs: CRS,
    transform: Affine,
) -> list[list[float]]:
    """Reproject an [4, H, W] uint8 RGBA SAR raster from UTM to EPSG:4326 PNG for MapLibre."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _, h, w = rgba_utm.shape
    left, bottom, right, top = rasterio.windows.bounds(Window(0, 0, w, h), transform)
    dst_crs = CRS.from_epsg(4326)
    dst_tf, dst_w, dst_h = calculate_default_transform(
        crs, dst_crs, w, h, left=left, bottom=bottom, right=right, top=top
    )
    dst_rgba = np.zeros((4, dst_h, dst_w), dtype=np.uint8)
    for ch in range(4):
        reproject(
            source=rgba_utm[ch],
            destination=dst_rgba[ch],
            src_transform=transform,
            src_crs=crs,
            dst_transform=dst_tf,
            dst_crs=dst_crs,
            resampling=Resampling.bilinear if ch < 3 else Resampling.nearest,
            src_nodata=0,
            dst_nodata=0,
        )
    img = Image.fromarray(np.transpose(dst_rgba, (1, 2, 0)), mode="RGBA")
    img.save(output_path, format="PNG")
    w_lon, s_lat, e_lon, n_lat = transform_bounds(crs, dst_crs, left, bottom, right, top)
    return [
        [round(w_lon, 6), round(n_lat, 6)],
        [round(e_lon, 6), round(n_lat, 6)],
        [round(e_lon, 6), round(s_lat, 6)],
        [round(w_lon, 6), round(s_lat, 6)],
    ]


def _build_sar_rgba(
    *,
    vv_db: np.ndarray | None,
    vh_db: np.ndarray | None,
    ratio_db: np.ndarray | None,
    valid_mask: np.ndarray,
    mode: str,
) -> np.ndarray:
    """Render physically scaled SAR dB visualization ([4, H, W] uint8 RGBA)."""
    ref = vv_db if vv_db is not None else vh_db
    assert ref is not None
    h, w = ref.shape
    rgba = np.zeros((4, h, w), dtype=np.uint8)
    alpha = np.where(valid_mask, 225, 0).astype(np.uint8)

    if mode == "dual_pol_rgb" and vv_db is not None and vh_db is not None and ratio_db is not None:
        # Standard Sentinel-1 dual-pol false-color RGB:
        # R = VV [-22, 0 dB], G = VH [-28, -5 dB], B = VV/VH ratio [2, 14 dB]
        # Water -> dark navy/blue, Vegetation -> green, Urban double-bounce -> bright yellow/white
        r = _normalize_u8(np.nan_to_num(vv_db, nan=-25.0), -22.0, 0.0)
        g = _normalize_u8(np.nan_to_num(vh_db, nan=-30.0), -28.0, -5.0)
        b = _normalize_u8(np.nan_to_num(ratio_db, nan=2.0), 2.0, 14.0)
        rgba[0], rgba[1], rgba[2], rgba[3] = r, g, b, alpha
    elif mode == "vh_db" and vh_db is not None:
        gray = _normalize_u8(np.nan_to_num(vh_db, nan=-30.0), -28.0, -4.0)
        rgba[0], rgba[1], rgba[2], rgba[3] = gray, gray, gray, alpha
    elif mode == "vv_vh_ratio" and ratio_db is not None:
        # Cool-to-warm blue/cyan/amber map for polarization ratio
        v = np.clip((np.nan_to_num(ratio_db, nan=0.0) - 0.0) / 14.0, 0.0, 1.0)
        rgba[0] = (v * 245).astype(np.uint8)
        rgba[1] = (np.sin(v * math.pi) * 200 + 30).astype(np.uint8)
        rgba[2] = ((1.0 - v) * 230).astype(np.uint8)
        rgba[3] = alpha
    else:
        src = vv_db if vv_db is not None else vh_db
        assert src is not None
        gray = _normalize_u8(np.nan_to_num(src, nan=-25.0), -22.0, 2.0)
        rgba[0], rgba[1], rgba[2], rgba[3] = gray, gray, gray, alpha

    return rgba


def _write_sar_geotiff(
    *,
    output_path: Path,
    vv_db: np.ndarray | None,
    vh_db: np.ndarray | None,
    ratio_db: np.ndarray | None,
    valid_mask: np.ndarray,
    crs: CRS,
    transform: Affine,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    bands: list[tuple[str, np.ndarray]] = []
    if vv_db is not None:
        bands.append(("VV_dB", np.where(valid_mask, vv_db, -9999.0).astype(np.float32)))
    if vh_db is not None:
        bands.append(("VH_dB", np.where(valid_mask, vh_db, -9999.0).astype(np.float32)))
    if ratio_db is not None:
        bands.append(("VV_VH_ratio_dB", np.where(valid_mask, ratio_db, -9999.0).astype(np.float32)))
    assert bands
    h, w = bands[0][1].shape
    with rasterio.open(
        output_path,
        "w",
        driver="GTiff",
        height=h,
        width=w,
        count=len(bands),
        dtype="float32",
        crs=crs,
        transform=transform,
        nodata=-9999.0,
        compress="deflate",
    ) as dst:
        for idx, (desc, arr) in enumerate(bands, start=1):
            dst.write(arr, idx)
            dst.set_band_description(idx, desc)


def acquire_s1_rtc_aoi_stack(
    scene: SARSceneResult,
    aoi_geojson_wgs84: dict[str, Any],
    sar_client: Sentinel1STACClient,
    *,
    target_crs: CRS | None = None,
    target_transform: Affine | None = None,
    target_height: int | None = None,
    target_width: int | None = None,
    bypass_cache: bool = False,
) -> AcquiredSARStack:
    """Acquire Sentinel-1 RTC VV/VH linear power for an AOI (optionally aligned to a target grid)."""
    t0 = time.perf_counter()
    if not scene.compatible_for_rtc_analysis:
        raise SARCompatibilityError(
            "Sentinel-1 scene is incompatible for calibrated RTC analysis: "
            + " ".join(scene.compatibility_notes)
        )

    avail_pols = [p for p in ("vv", "vh") if p in scene.assets]
    if not avail_pols:
        raise SARCompatibilityError(
            f"Sentinel-1 scene {scene.scene_id} does not contain VV or VH assets."
        )

    cache = get_raster_cache()
    grid_tag = (
        f"aligned_{target_crs.to_string()}_{target_height}x{target_width}"
        if target_crs is not None and target_height and target_width
        else "native_10m_rtc"
    )
    fp = f"s1_rtc_linear_{grid_tag}_v1"

    def _fetch_pol(pol: str) -> tuple[str, np.ndarray, CRS, Affine, bool]:
        key = build_cache_key(
            scene_id=scene.scene_id,
            aoi_geojson=aoi_geojson_wgs84,
            target_gsd_m=10.0,
            preprocessing_fingerprint=fp,
            layer_name=f"S1_{pol.upper()}",
        )

        def _loader() -> dict[str, Any]:
            asset = scene.assets[pol]
            nodata_val = float(asset.nodata) if asset.nodata is not None else -32768.0
            last_err: Exception | None = None
            for attempt in range(3):
                try:
                    signed_href = sar_client.sign_asset_href(asset.href)
                    with rasterio.Env(**_SAR_GDAL_ENV):
                        with rasterio.open(signed_href) as src:
                            if src.crs is None:
                                raise SARCompatibilityError(
                                    f"Sentinel-1 asset {pol.upper()} has no CRS metadata."
                                )
                            tr = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
                            aoi_src_geom = shapely_transform(tr.transform, shape(aoi_geojson_wgs84))
                            minx, miny, maxx, maxy = aoi_src_geom.bounds

                            if (
                                target_crs is not None
                                and target_transform is not None
                                and target_height is not None
                                and target_width is not None
                            ):
                                t_bounds = rasterio.windows.bounds(
                                    Window(0, 0, target_width, target_height), target_transform
                                )
                                s_minx, s_miny, s_maxx, s_maxy = transform_bounds(
                                    target_crs, src.crs, *t_bounds
                                )
                                margin = max(abs(src.res[0]), abs(src.res[1])) * 3.0
                                win = from_bounds(
                                    s_minx - margin,
                                    s_miny - margin,
                                    s_maxx + margin,
                                    s_maxy + margin,
                                    src.transform,
                                ).round_offsets().round_lengths()
                                try:
                                    clipped = win.intersection(Window(0, 0, src.width, src.height))
                                except rasterio.errors.WindowError as exc:
                                    raise SARCompatibilityError(
                                        f"AOI does not overlap Sentinel-1 scene {scene.scene_id}."
                                    ) from exc
                                src_arr = src.read(1, window=clipped).astype(np.float32)
                                src_tf = window_transform(clipped, src.transform)
                                src_clean = np.where(
                                    np.isfinite(src_arr) & (src_arr != nodata_val) & (src_arr > 0.0),
                                    src_arr,
                                    np.nan,
                                ).astype(np.float32)
                                dst_arr = np.full((target_height, target_width), np.nan, dtype=np.float32)
                                reproject(
                                    source=src_clean,
                                    destination=dst_arr,
                                    src_transform=src_tf,
                                    src_crs=src.crs,
                                    dst_transform=target_transform,
                                    dst_crs=target_crs,
                                    resampling=Resampling.bilinear,
                                    src_nodata=np.nan,
                                    dst_nodata=np.nan,
                                )
                                return {
                                    "array": dst_arr,
                                    "crs": target_crs,
                                    "transform": target_transform,
                                    "meta": {"scene_id": scene.scene_id, "pol": pol.upper()},
                                }

                            raw_win = from_bounds(minx, miny, maxx, maxy, src.transform)
                            snapped = Window(
                                col_off=math.floor(raw_win.col_off),
                                row_off=math.floor(raw_win.row_off),
                                width=math.ceil(raw_win.col_off + raw_win.width) - math.floor(raw_win.col_off),
                                height=math.ceil(raw_win.row_off + raw_win.height) - math.floor(raw_win.row_off),
                            )
                            try:
                                clipped = snapped.intersection(Window(0, 0, src.width, src.height))
                            except rasterio.errors.WindowError as exc:
                                raise SARCompatibilityError(
                                    f"AOI does not overlap Sentinel-1 scene {scene.scene_id}."
                                ) from exc
                            arr = src.read(1, window=clipped).astype(np.float32)
                            clean = np.where(
                                np.isfinite(arr) & (arr != nodata_val) & (arr > 0.0),
                                arr,
                                np.nan,
                            ).astype(np.float32)
                            out_tf = window_transform(clipped, src.transform)
                            return {
                                "array": clean,
                                "crs": src.crs,
                                "transform": out_tf,
                                "meta": {"scene_id": scene.scene_id, "pol": pol.upper()},
                            }
                except SARCompatibilityError:
                    raise
                except Exception as exc:
                    last_err = exc
                    logger.warning(
                        "Sentinel-1 %s COG read failed (attempt %d/3): %s",
                        pol.upper(),
                        attempt + 1,
                        exc,
                    )
                    time.sleep(0.75 * (attempt + 1))
            raise RuntimeError(
                f"Failed to acquire Sentinel-1 {pol.upper()} raster for {scene.scene_id} after 3 attempts: {last_err}"
            )

        payload, tag = cache.get_or_compute(key, _loader, bypass_cache=bypass_cache)
        from_cache = tag in ("memory_cache", "disk_cache", "inflight_dedup")
        return pol, payload["array"], payload["crs"], payload["transform"], from_cache

    lin_arrays: dict[str, np.ndarray] = {}
    out_crs: CRS | None = None
    out_tf: Affine | None = None
    hits = 0
    fetches = 0

    with ThreadPoolExecutor(max_workers=len(avail_pols)) as ex:
        for pol, arr, crs, tf, from_cache in ex.map(_fetch_pol, avail_pols):
            lin_arrays[pol] = arr
            out_crs = crs
            out_tf = tf
            if from_cache:
                hits += 1
            else:
                fetches += 1

    assert out_crs is not None and out_tf is not None
    ref_arr = next(iter(lin_arrays.values()))
    h, w = ref_arr.shape

    tr_aoi = Transformer.from_crs("EPSG:4326", out_crs, always_xy=True)
    aoi_utm = shapely_transform(tr_aoi.transform, shape(aoi_geojson_wgs84))
    inside_aoi = geometry_mask(
        [aoi_utm],
        out_shape=(h, w),
        transform=out_tf,
        invert=True,
        all_touched=False,
    )

    valid_mask = inside_aoi.copy()
    for arr in lin_arrays.values():
        valid_mask &= np.isfinite(arr) & (arr > 0.0)

    if not valid_mask.any():
        raise SARCompatibilityError(
            f"Sentinel-1 scene {scene.scene_id} has zero valid positive backscatter pixels inside the AOI."
        )

    vv_lin = lin_arrays.get("vv")
    vh_lin = lin_arrays.get("vh")
    vv_db = np.where(valid_mask, 10.0 * np.log10(np.maximum(vv_lin, 1e-10)), np.nan).astype(np.float32) if vv_lin is not None else None
    vh_db = np.where(valid_mask, 10.0 * np.log10(np.maximum(vh_lin, 1e-10)), np.nan).astype(np.float32) if vh_lin is not None else None
    ratio_db = (vv_db - vh_db).astype(np.float32) if (vv_db is not None and vh_db is not None) else None

    return AcquiredSARStack(
        vv_linear=vv_lin,
        vh_linear=vh_lin,
        vv_db=vv_db,
        vh_db=vh_db,
        vv_vh_ratio_db=ratio_db,
        valid_mask=valid_mask,
        crs=out_crs,
        transform=out_tf,
        polarizations=tuple(p.upper() for p in avail_pols),
        acquisition_time_sec=round(time.perf_counter() - t0, 2),
        cache_band_hits=hits,
        cache_band_fetches=fetches,
    )


class SARAnalysisService:
    """Executes calibrated Sentinel-1 RTC backscatter analysis and artifact generation."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    @property
    def output_root(self) -> Path:
        out = self.settings.output_dir
        return out if out.is_absolute() else (self.settings.repo_root / out)

    def run_sar_analysis(
        self,
        request: SARAnalysisRequest,
        sar_client: Sentinel1STACClient,
        *,
        progress_callback=None,
    ) -> SARAnalysisResponse:
        t_start = time.perf_counter()

        def _progress(pct: int, msg: str) -> None:
            if progress_callback:
                progress_callback(pct, msg)

        _progress(10, "Validating AOI bounds for Sentinel-1 SAR acquisition")
        normalized_aoi, _ = validate_aoi_geometry(
            request.aoi,
            min_area_km2=self.settings.aoi_min_area_km2,
            max_area_km2=self.settings.inference_max_area_km2,
            max_vertices=self.settings.aoi_max_vertices,
        )

        _progress(20, f"Fetching Sentinel-1 STAC metadata ({request.scene_id})")
        scene = sar_client.get_scene(request.collection, request.scene_id)

        _progress(40, "Acquiring Sentinel-1 RTC VV/VH backscatter via windowed COG reads")
        stack = acquire_s1_rtc_aoi_stack(
            scene,
            normalized_aoi,
            sar_client,
            bypass_cache=request.force_recompute,
        )

        pixel_area_m2 = validate_metric_georeferencing(stack.crs, stack.transform)
        valid_px = int(stack.valid_mask.sum())
        total_px = int(stack.valid_mask.size)
        excluded_px = total_px - valid_px
        valid_area_km2 = round((valid_px * pixel_area_m2) / 1_000_000.0, 5)

        vv_stats = _compute_db_stats("VV", stack.vv_db, stack.valid_mask) if stack.vv_db is not None else None
        vh_stats = _compute_db_stats("VH", stack.vh_db, stack.valid_mask) if stack.vh_db is not None else None
        ratio_stats = (
            _compute_db_stats("VV/VH Ratio", stack.vv_vh_ratio_db, stack.valid_mask)
            if stack.vv_vh_ratio_db is not None
            else None
        )

        # Physically grounded C-band radar indicators (explicitly non-ground-truth)
        low_water_pct = None
        low_water_km2 = None
        high_urban_pct = None
        high_urban_km2 = None
        if stack.vv_db is not None and stack.vh_db is not None:
            low_mask = stack.valid_mask & (stack.vv_db < -16.0) & (stack.vh_db < -22.0)
            low_px = int(low_mask.sum())
            low_water_pct = round(100.0 * low_px / valid_px, 2)
            low_water_km2 = round((low_px * pixel_area_m2) / 1_000_000.0, 5)
        elif stack.vv_db is not None:
            low_mask = stack.valid_mask & (stack.vv_db < -16.0)
            low_px = int(low_mask.sum())
            low_water_pct = round(100.0 * low_px / valid_px, 2)
            low_water_km2 = round((low_px * pixel_area_m2) / 1_000_000.0, 5)

        if stack.vv_db is not None:
            high_mask = stack.valid_mask & (stack.vv_db > -5.0)
            high_px = int(high_mask.sum())
            high_urban_pct = round(100.0 * high_px / valid_px, 2)
            high_urban_km2 = round((high_px * pixel_area_m2) / 1_000_000.0, 5)

        _progress(78, "Generating georeferenced SAR dB overlays and GeoTIFF")
        sar_id = f"sar_{uuid.uuid4().hex[:12]}"
        out_dir = self.output_root / sar_id
        out_dir.mkdir(parents=True, exist_ok=True)

        main_rgba = _build_sar_rgba(
            vv_db=stack.vv_db,
            vh_db=stack.vh_db,
            ratio_db=stack.vv_vh_ratio_db,
            valid_mask=stack.valid_mask,
            mode=request.visualization_mode,
        )
        corners = _write_sar_wgs84_png(
            main_rgba,
            output_path=out_dir / "overlay.png",
            crs=stack.crs,
            transform=stack.transform,
        )

        vv_url = None
        vh_url = None
        if stack.vv_db is not None:
            vv_rgba = _build_sar_rgba(
                vv_db=stack.vv_db,
                vh_db=stack.vh_db,
                ratio_db=stack.vv_vh_ratio_db,
                valid_mask=stack.valid_mask,
                mode="vv_db",
            )
            _write_sar_wgs84_png(
                vv_rgba, output_path=out_dir / "vv_overlay.png", crs=stack.crs, transform=stack.transform
            )
            vv_url = f"/api/v1/multimodal/sar/{sar_id}/vv_overlay.png"
        if stack.vh_db is not None:
            vh_rgba = _build_sar_rgba(
                vv_db=stack.vv_db,
                vh_db=stack.vh_db,
                ratio_db=stack.vv_vh_ratio_db,
                valid_mask=stack.valid_mask,
                mode="vh_db",
            )
            _write_sar_wgs84_png(
                vh_rgba, output_path=out_dir / "vh_overlay.png", crs=stack.crs, transform=stack.transform
            )
            vh_url = f"/api/v1/multimodal/sar/{sar_id}/vh_overlay.png"

        _write_sar_geotiff(
            output_path=out_dir / "sar_vv_vh_db.tif",
            vv_db=stack.vv_db,
            vh_db=stack.vh_db,
            ratio_db=stack.vv_vh_ratio_db,
            valid_mask=stack.valid_mask,
            crs=stack.crs,
            transform=stack.transform,
        )

        warnings: list[str] = list(scene.compatibility_notes)
        if len(stack.polarizations) < 2:
            warnings.append(
                f"Only single polarization ({', '.join(stack.polarizations)}) was available; VV/VH cross-pol ratio was omitted."
            )
        warnings.append(
            "Radar speckle, incidence-angle geometry, wind-roughened water surfaces, and steep terrain layover/shadow can affect backscatter thresholds."
        )

        _progress(100, "Sentinel-1 SAR backscatter analysis complete")
        h, w = stack.valid_mask.shape
        response = SARAnalysisResponse(
            sar_analysis_id=sar_id,
            scene_id=scene.scene_id,
            collection=scene.collection,
            platform=scene.platform,
            acquisition_date=scene.acquisition_date,
            orbit_direction=scene.orbit_direction,
            relative_orbit=scene.relative_orbit,
            instrument_mode=scene.instrument_mode,
            polarizations_used=list(stack.polarizations),
            calibration_formula="gamma0_dB = 10 * log10(gamma0_linear_rtc); VV/VH ratio (dB) = VV_dB - VH_dB",
            crs=stack.crs.to_string(),
            pixel_size_m=round(abs(stack.transform.a), 2),
            raster_width=w,
            raster_height=h,
            valid_pixels=valid_px,
            excluded_pixels=excluded_px,
            valid_area_km2=valid_area_km2,
            vv_stats=vv_stats,
            vh_stats=vh_stats,
            vv_vh_ratio_stats=ratio_stats,
            low_backscatter_water_like_pct=low_water_pct,
            low_backscatter_water_like_area_km2=low_water_km2,
            high_backscatter_urban_like_pct=high_urban_pct,
            high_backscatter_urban_like_area_km2=high_urban_km2,
            overlay_url=f"/api/v1/multimodal/sar/{sar_id}/overlay.png",
            vv_overlay_url=vv_url,
            vh_overlay_url=vh_url,
            geotiff_url=f"/api/v1/multimodal/sar/{sar_id}/sar_vv_vh_db.tif",
            overlay_corners=corners,
            acquisition_time_sec=stack.acquisition_time_sec,
            total_time_sec=round(time.perf_counter() - t_start, 2),
            cache_band_hits=stack.cache_band_hits,
            cache_band_fetches=stack.cache_band_fetches,
            quality_warnings=warnings,
        )
        from backend.services.repository import save_sar_analysis

        return save_sar_analysis(response, normalized_aoi)
