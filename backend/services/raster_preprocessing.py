"""Real Sentinel-2 L1C/L2A windowed raster acquisition, caching, and preprocessing.

Implements:
- Windowed HTTP Range reads (/vsicurl/) with HTTP/2 multiplexing & GDAL VSI block caching
- Bounded concurrent band + cloud-mask retrieval with HTTP connection pooling
- Persistent per-band AOI raster caching (memory LRU + bounded disk cache) with
  single-flight in-flight deduplication across segmentation and spectral indices
- Automatic AWS sentinel-s2-l1c -> Google Cloud gcp-public-data-sentinel-2 failover
- Exact 10m UTM target grid snapping & bilinear resampling for 20m/60m spectral bands
- L1C cloud/cirrus/snow masking (QI_DATA/MSK_CLASSI_B00.jp2 when available) with nearest resampling
- Exact AOI polygon raster masking & authoritative STAC raster:bands radiometric harmonization
- Strict 13-band ordering validation (never fabricating or zero-padding B10)
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import logging
import math
import threading
import time
from typing import Any, Mapping

import httpx
import numpy as np
from pyproj import Transformer
import rasterio
from rasterio.crs import CRS
from rasterio.features import geometry_mask
from rasterio.transform import Affine
from rasterio.warp import Resampling, reproject
from rasterio.windows import Window, from_bounds, transform as window_transform
from shapely.geometry import shape
from shapely.ops import transform as shapely_transform

from backend.core.config import get_settings
from backend.schemas.stac import SceneResult
from backend.services.raster_cache import (
    build_cache_key,
    get_raster_cache,
)
from ml.datasets.dfc2020_spec import S2_BAND_NAMES

logger = logging.getLogger("satquery.preprocessing.live")

S2_NATIVE_RESOLUTION_M: dict[str, int] = {
    "B01": 60,
    "B02": 10,
    "B03": 10,
    "B04": 10,
    "B05": 20,
    "B06": 20,
    "B07": 20,
    "B08": 10,
    "B8A": 20,
    "B09": 60,
    "B10": 60,
    "B11": 20,
    "B12": 20,
}

# Sentinel-2 L2A SCL values representing clouds, shadows, saturated, or nodata pixels
SCL_INVALID_CLASSES: frozenset[int] = frozenset({0, 1, 3, 8, 9, 10})

_GDAL_CURL_ENV = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".jp2,.tif,.tiff",
    "GDAL_HTTP_MAX_RETRY": "3",
    "GDAL_HTTP_RETRY_DELAY": "1",
    "GDAL_HTTP_TIMEOUT": "25",
    "GDAL_HTTP_CONNECTTIMEOUT": "10",
    "GDAL_HTTP_MULTIPLEX": "YES",
    "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES",
    "VSI_CACHE": "TRUE",
    "VSI_CACHE_SIZE": "33554432",
}

# Reusable keep-alive HTTP client & GCS granule manifest cache
_HTTP_CLIENT_LOCK = threading.Lock()
_SHARED_HTTP_CLIENT: httpx.Client | None = None
_GCS_MANIFEST_CACHE: dict[tuple[str, str], dict[str, str]] = {}
_GCS_MANIFEST_LOCK = threading.Lock()


def _get_http_client() -> httpx.Client:
    global _SHARED_HTTP_CLIENT
    if _SHARED_HTTP_CLIENT is None:
        with _HTTP_CLIENT_LOCK:
            if _SHARED_HTTP_CLIENT is None:
                _SHARED_HTTP_CLIENT = httpx.Client(
                    timeout=12.0,
                    limits=httpx.Limits(max_connections=16, max_keepalive_connections=8),
                )
    return _SHARED_HTTP_CLIENT


class PreprocessingCompatibilityError(ValueError):
    """Raised when input bands or metadata violate the locked model's preprocessing contract."""


class LiveAcquisitionError(RuntimeError):
    """Raised when remote Sentinel-2 L1C raster assets cannot be acquired or aligned."""


@dataclass(frozen=True)
class ResamplingPlan:
    """Explicit resampling plan for aligning Sentinel-2 bands to a 10m UTM grid."""

    target_gsd_meters: float = 10.0
    continuous_resampling: str = "bilinear"
    mask_resampling: str = "nearest"
    patch_size_px: int = 256
    tile_overlap_px: int = 64
    pb04_offset_dn: float = 1000.0


@dataclass(frozen=True)
class AcquiredL1CStack:
    """Georeferenced, harmonized 13-band L1C stack aligned to the AOI's 10m UTM grid."""

    harmonized_stack_chw: np.ndarray  # [13, H, W] float32 in exact S2_BAND_NAMES order
    valid_mask_hw: np.ndarray  # [H, W] bool (inside AOI, non-nodata, cloud-free)
    cloud_masked_pixels: int
    crs: CRS
    transform: Affine
    pb04_offset_applied: bool
    radiometric_offset_source: str
    cloud_mask_source: str
    asset_source_mirror: str
    acquisition_time_sec: float
    cache_band_hits: int = 0
    cache_band_fetches: int = 0


@dataclass(frozen=True)
class AcquiredBandSubset:
    """Georeferenced subset of harmonized reflectance bands [0..1] for spectral indices."""

    reflectance_bands: dict[str, np.ndarray]  # band -> [H, W] float32 reflectance [0..1]
    valid_mask_hw: np.ndarray
    cloud_masked_pixels: int
    crs: CRS
    transform: Affine
    radiometric_offset_source: str
    cloud_mask_source: str
    asset_source_mirror: str
    acquisition_time_sec: float
    cache_band_hits: int = 0
    cache_band_fetches: int = 0


@dataclass(frozen=True)
class _TargetGrid:
    crs: CRS
    transform: Affine
    height: int
    width: int
    bounds: tuple[float, float, float, float]


def apply_pb04_radiometric_harmonization(
    raw_dn: np.ndarray,
    *,
    processing_baseline: str | None,
    nodata_value: int | float = 0,
    scale: float | None = None,
    offset: float | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Harmonize Sentinel-2 DN values to pre-PB04.00 scale while tracking valid pixels.

    Uses authoritative per-band STAC `scale` and `offset` metadata when provided:
      DN_eq = max(0, (DN * scale + offset) / 0.0001)
    Falls back to ESA Processing Baseline >= 4.0 (-1000 DN) only when metadata is absent.

    Returns (harmonized_float32, valid_mask_bool).
    """
    arr = raw_dn.astype(np.float32, copy=True)
    valid_mask = np.isfinite(arr) & (arr != float(nodata_value))

    if scale is not None and offset is not None:
        refl = arr * float(scale) + float(offset)
        dn_eq = np.maximum(0.0, refl / 0.0001)
        arr = np.where(valid_mask, dn_eq, 0.0).astype(np.float32)
        return arr, valid_mask

    apply_offset = False
    if processing_baseline is not None:
        try:
            apply_offset = float(processing_baseline) >= 4.0
        except ValueError:
            apply_offset = False

    if apply_offset:
        arr = np.where(valid_mask, np.maximum(0.0, arr - 1000.0), 0.0).astype(np.float32)
    else:
        arr = np.where(valid_mask, np.maximum(0.0, arr), 0.0).astype(np.float32)

    return arr, valid_mask


def validate_band_stack_for_ms13(band_arrays: Mapping[str, np.ndarray]) -> np.ndarray:
    """Assemble and validate an exact [13, H, W] stack in canonical S2_BAND_NAMES order.

    Strictly forbids missing bands (e.g. B10) or mismatched spatial dimensions.
    """
    missing = [b for b in S2_BAND_NAMES if b not in band_arrays]
    if missing:
        raise PreprocessingCompatibilityError(
            f"Cannot build 13-band stack; missing band(s): {', '.join(missing)}. "
            "Synthetic or zero-filled substitution is strictly prohibited."
        )

    ref_shape = band_arrays[S2_BAND_NAMES[0]].shape
    if len(ref_shape) != 2:
        raise PreprocessingCompatibilityError(
            f"Expected 2D [H, W] band arrays, got shape {ref_shape} for {S2_BAND_NAMES[0]}."
        )

    ordered: list[np.ndarray] = []
    for band in S2_BAND_NAMES:
        arr = band_arrays[band]
        if arr.shape != ref_shape:
            raise PreprocessingCompatibilityError(
                f"Band {band} shape {arr.shape} does not match reference shape {ref_shape}. "
                "Resample all bands to the common 10m target grid before stacking."
            )
        ordered.append(arr.astype(np.float32, copy=False))

    return np.stack(ordered, axis=0)


def _discover_gcs_l1c_urls(
    mgrs_tile: str | None, product_uri: str | None
) -> dict[str, str]:
    """Query public Google Cloud Sentinel-2 JSON API with keep-alive pooling and caching."""
    if not mgrs_tile or not product_uri or len(mgrs_tile) < 5:
        return {}
    cache_k = (mgrs_tile, product_uri)
    with _GCS_MANIFEST_LOCK:
        if cache_k in _GCS_MANIFEST_CACHE:
            return _GCS_MANIFEST_CACHE[cache_k]

    utm = mgrs_tile[:2].zfill(2)
    lat_band = mgrs_tile[2]
    sq = mgrs_tile[3:5]
    prefix = f"tiles/{utm}/{lat_band}/{sq}/{product_uri}/GRANULE/"
    list_url = (
        "https://storage.googleapis.com/storage/v1/b/gcp-public-data-sentinel-2/o"
        f"?prefix={prefix}&maxResults=100"
    )
    try:
        client = _get_http_client()
        resp = client.get(list_url)
        if resp.status_code != 200:
            return {}
        items = resp.json().get("items") or []
    except Exception as exc:
        logger.debug("GCS L1C index lookup skipped (%s): %s", product_uri, exc)
        return {}

    urls: dict[str, str] = {}
    base = "https://storage.googleapis.com/gcp-public-data-sentinel-2/"
    for it in items:
        name = str(it.get("name") or "")
        if "/IMG_DATA/" in name and name.endswith(".jp2"):
            for b in S2_BAND_NAMES:
                if name.endswith(f"_{b}.jp2"):
                    urls[b] = base + name
                    break
        elif name.endswith("/QI_DATA/MSK_CLASSI_B00.jp2"):
            urls["MSK_CLASSI"] = base + name

    with _GCS_MANIFEST_LOCK:
        _GCS_MANIFEST_CACHE[cache_k] = urls
    return urls


def _preprocessing_fingerprint(scene: SceneResult) -> str:
    return f"s2_{scene.processing_level}_{scene.processing_baseline or 'none'}_10m_bilinear_v1"


def _resolve_target_grid_and_ref_band(
    scene: SceneResult,
    aoi_geojson_wgs84: dict[str, Any],
    ref_band: str,
    ref_primary_url: str,
    ref_fallback_url: str | None = None,
    *,
    bypass_cache: bool = False,
) -> tuple[_TargetGrid, Any, np.ndarray | None, str | None, bool]:
    """Determine exact snapped 10m UTM target grid, reusing cached grid/ref band when present.

    On a cold miss, reads the reference 10m band window in the SAME open raster handle so
    we avoid opening the reference band twice!
    Returns (target_grid, aoi_utm_geom, preloaded_ref_array_or_None, mirror_or_None, ref_from_cache).
    """
    cache = get_raster_cache()
    fp = _preprocessing_fingerprint(scene)
    ref_key = build_cache_key(
        scene_id=scene.scene_id,
        aoi_geojson=aoi_geojson_wgs84,
        target_gsd_m=10.0,
        preprocessing_fingerprint=fp,
        layer_name=ref_band,
    )

    if not bypass_cache:
        cached_ref = cache.get(ref_key)
        if cached_ref is not None and cached_ref.get("crs") is not None and cached_ref.get("transform") is not None:
            arr = cached_ref["array"]
            crs = cached_ref["crs"]
            tf = cached_ref["transform"]
            h, w = arr.shape
            bounds = rasterio.windows.bounds(Window(0, 0, w, h), tf)
            transformer = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
            aoi_utm = shapely_transform(transformer.transform, shape(aoi_geojson_wgs84))
            grid = _TargetGrid(crs=crs, transform=tf, height=h, width=w, bounds=bounds)
            mirror = str((cached_ref.get("meta") or {}).get("mirror") or "disk/memory cache")
            return grid, aoi_utm, arr, mirror, True

    candidates: list[tuple[str, str]] = [("AWS sentinel-s2-l1c", ref_primary_url)]
    if ref_fallback_url:
        candidates.append(("GCS gcp-public-data-sentinel-2", ref_fallback_url))

    last_err: Exception | None = None
    for mirror_name, url in candidates:
        for attempt in range(2):
            try:
                with rasterio.Env(**_GDAL_CURL_ENV):
                    with rasterio.open(f"/vsicurl/{url}") as ref_src:
                        target_crs = ref_src.crs
                        transformer = Transformer.from_crs("EPSG:4326", target_crs, always_xy=True)
                        aoi_utm_geom = shapely_transform(transformer.transform, shape(aoi_geojson_wgs84))
                        minx, miny, maxx, maxy = aoi_utm_geom.bounds

                        raw_win = from_bounds(minx, miny, maxx, maxy, ref_src.transform)
                        snapped = Window(
                            col_off=math.floor(raw_win.col_off),
                            row_off=math.floor(raw_win.row_off),
                            width=math.ceil(raw_win.col_off + raw_win.width) - math.floor(raw_win.col_off),
                            height=math.ceil(raw_win.row_off + raw_win.height) - math.floor(raw_win.row_off),
                        )
                        try:
                            clipped = snapped.intersection(Window(0, 0, ref_src.width, ref_src.height))
                        except rasterio.errors.WindowError as exc:
                            raise LiveAcquisitionError(
                                f"AOI does not overlap Sentinel-2 tile {scene.scene_id} extent."
                            ) from exc

                        target_width = int(clipped.width)
                        target_height = int(clipped.height)
                        if target_width <= 0 or target_height <= 0:
                            raise LiveAcquisitionError(
                                f"AOI intersection with tile {scene.scene_id} is empty."
                            )
                        target_transform = window_transform(clipped, ref_src.transform)
                        target_bounds = rasterio.windows.bounds(clipped, ref_src.transform)

                        # Read the reference band immediately in this single open handle!
                        ref_arr = ref_src.read(1, window=clipped).astype(np.float32)

                        # Persist into AOI raster cache immediately
                        cache.get_or_compute(
                            ref_key,
                            lambda: {
                                "array": ref_arr,
                                "crs": target_crs,
                                "transform": target_transform,
                                "meta": {
                                    "scene_id": scene.scene_id,
                                    "band": ref_band,
                                    "mirror": mirror_name,
                                },
                            },
                            bypass_cache=bypass_cache,
                        )
                        grid = _TargetGrid(
                            crs=target_crs,
                            transform=target_transform,
                            height=target_height,
                            width=target_width,
                            bounds=target_bounds,
                        )
                        return grid, aoi_utm_geom, ref_arr, mirror_name, False
            except LiveAcquisitionError:
                raise
            except Exception as exc:
                last_err = exc
                logger.warning(
                    "Reference band %s inspection failed on %s (attempt %d/2): %s",
                    ref_band,
                    mirror_name,
                    attempt + 1,
                    exc,
                )
                time.sleep(0.4 * (attempt + 1))

    raise LiveAcquisitionError(
        f"Could not open 10m reference band {ref_band} for {scene.scene_id}: {last_err}"
    )


def _read_and_align_single_band(
    band_name: str,
    primary_url: str,
    fallback_url: str | None,
    *,
    target_crs: CRS,
    target_transform: Affine,
    target_height: int,
    target_width: int,
    target_bounds: tuple[float, float, float, float],
) -> tuple[str, np.ndarray, str]:
    """Window-read a single remote JP2/COG band and reproject onto the exact 10m target grid."""
    candidates: list[tuple[str, str]] = [("AWS sentinel-s2-l1c", primary_url)]
    if fallback_url:
        candidates.append(("GCS gcp-public-data-sentinel-2", fallback_url))

    last_err: Exception | None = None
    for mirror_name, url in candidates:
        vsi_url = f"/vsicurl/{url}"
        for attempt in range(3):
            try:
                with rasterio.Env(**_GDAL_CURL_ENV):
                    with rasterio.open(vsi_url) as src:
                        margin = max(abs(src.res[0]), abs(src.res[1])) * 2.0
                        minx, miny, maxx, maxy = target_bounds
                        win = from_bounds(
                            minx - margin,
                            miny - margin,
                            maxx + margin,
                            maxy + margin,
                            src.transform,
                        )
                        win = win.round_offsets().round_lengths()
                        full_win = Window(0, 0, src.width, src.height)
                        clipped = win.intersection(full_win)
                        src_arr = src.read(1, window=clipped)
                        src_tf = window_transform(clipped, src.transform)

                        if (
                            src.crs == target_crs
                            and math.isclose(abs(src.res[0]), abs(target_transform.a), rel_tol=1e-4)
                            and src_arr.shape == (target_height, target_width)
                            and src_tf == target_transform
                        ):
                            return band_name, src_arr.astype(np.float32), mirror_name

                        dst_arr = np.zeros((target_height, target_width), dtype=np.float32)
                        reproject(
                            source=src_arr.astype(np.float32),
                            destination=dst_arr,
                            src_transform=src_tf,
                            src_crs=src.crs,
                            dst_transform=target_transform,
                            dst_crs=target_crs,
                            resampling=Resampling.bilinear,
                            src_nodata=0.0,
                            dst_nodata=0.0,
                        )
                        return band_name, dst_arr, mirror_name
            except Exception as exc:
                last_err = exc
                logger.warning(
                    "Band %s read failed on %s (attempt %d/3): %s",
                    band_name,
                    mirror_name,
                    attempt + 1,
                    exc,
                )
                time.sleep(0.4 * (attempt + 1))

    raise LiveAcquisitionError(
        f"Failed to acquire Sentinel-2 band {band_name} after retries: {last_err}"
    )


def _cached_band_read(
    scene: SceneResult,
    aoi_geojson_wgs84: dict[str, Any],
    band_name: str,
    primary_url: str,
    fallback_url: str | None,
    grid: _TargetGrid,
    *,
    bypass_cache: bool = False,
) -> tuple[str, np.ndarray, str, bool]:
    """Fetch a single band through PersistentAOIRasterCache with single-flight dedup."""
    cache = get_raster_cache()
    key = build_cache_key(
        scene_id=scene.scene_id,
        aoi_geojson=aoi_geojson_wgs84,
        target_gsd_m=10.0,
        preprocessing_fingerprint=_preprocessing_fingerprint(scene),
        layer_name=band_name,
    )

    def _loader() -> dict[str, Any]:
        _, arr, mirror = _read_and_align_single_band(
            band_name,
            primary_url,
            fallback_url,
            target_crs=grid.crs,
            target_transform=grid.transform,
            target_height=grid.height,
            target_width=grid.width,
            target_bounds=grid.bounds,
        )
        return {
            "array": arr,
            "crs": grid.crs,
            "transform": grid.transform,
            "meta": {"scene_id": scene.scene_id, "band": band_name, "mirror": mirror},
        }

    payload, src_tag = cache.get_or_compute(key, _loader, bypass_cache=bypass_cache)
    mirror = str((payload.get("meta") or {}).get("mirror") or "cache")
    from_cache = src_tag in ("memory_cache", "disk_cache", "inflight_dedup")
    return band_name, payload["array"], mirror, from_cache


def _read_l1c_cloud_mask(
    mask_url: str,
    *,
    target_crs: CRS,
    target_transform: Affine,
    target_height: int,
    target_width: int,
    target_bounds: tuple[float, float, float, float],
) -> np.ndarray | None:
    """Read 3-band L1C QI_DATA/MSK_CLASSI_B00.jp2 (opaque cloud, cirrus, snow/ice) on 10m grid."""
    try:
        with rasterio.Env(**_GDAL_CURL_ENV):
            with rasterio.open(f"/vsicurl/{mask_url}") as src:
                margin = max(abs(src.res[0]), abs(src.res[1])) * 2.0
                minx, miny, maxx, maxy = target_bounds
                win = from_bounds(
                    minx - margin,
                    miny - margin,
                    maxx + margin,
                    maxy + margin,
                    src.transform,
                )
                win = win.round_offsets().round_lengths()
                clipped = win.intersection(Window(0, 0, src.width, src.height))
                raw = src.read(window=clipped)
                combined = np.any(raw > 0, axis=0).astype(np.uint8)
                src_tf = window_transform(clipped, src.transform)

                dst = np.zeros((target_height, target_width), dtype=np.uint8)
                reproject(
                    source=combined,
                    destination=dst,
                    src_transform=src_tf,
                    src_crs=src.crs,
                    dst_transform=target_transform,
                    dst_crs=target_crs,
                    resampling=Resampling.nearest,
                )
                return dst > 0
    except Exception as exc:
        logger.warning("Optional L1C cloud mask (%s) skipped: %s", mask_url, exc)
        return None


def _cached_l1c_cloud_mask(
    scene: SceneResult,
    aoi_geojson_wgs84: dict[str, Any],
    mask_url: str,
    grid: _TargetGrid,
    *,
    bypass_cache: bool = False,
) -> np.ndarray | None:
    cache = get_raster_cache()
    key = build_cache_key(
        scene_id=scene.scene_id,
        aoi_geojson=aoi_geojson_wgs84,
        target_gsd_m=10.0,
        preprocessing_fingerprint=_preprocessing_fingerprint(scene),
        layer_name="MSK_CLASSI",
    )
    if not bypass_cache:
        cached = cache.get(key)
        if cached is not None:
            return cached["array"].astype(bool)

    arr = _read_l1c_cloud_mask(
        mask_url,
        target_crs=grid.crs,
        target_transform=grid.transform,
        target_height=grid.height,
        target_width=grid.width,
        target_bounds=grid.bounds,
    )
    if arr is None:
        return None
    cache.get_or_compute(
        key,
        lambda: {
            "array": arr.astype(np.uint8),
            "crs": grid.crs,
            "transform": grid.transform,
            "meta": {"scene_id": scene.scene_id, "layer": "MSK_CLASSI"},
        },
        bypass_cache=True,
    )
    return arr


def acquire_l1c_aoi_stack(
    scene: SceneResult,
    aoi_geojson_wgs84: dict[str, Any],
    *,
    bypass_cache: bool = False,
) -> AcquiredL1CStack:
    """Acquire, align, cloud-mask, and harmonize a live 13-band Sentinel-2 L1C stack for an AOI.

    Uses bounded concurrency, single-handle reference band extraction, GDAL HTTP multiplexing,
    and persistent per-band AOI raster caching shared with spectral index tools.
    """
    t0 = time.perf_counter()
    settings = get_settings()

    if not scene.compatibility.ready_for_real_inference:
        raise PreprocessingCompatibilityError(
            "Scene failed compatibility check: "
            + " ".join(scene.compatibility.blockers)
        )

    band_urls: dict[str, str] = {}
    for asset in scene.assets.values():
        if asset.band_name and asset.public_https:
            band_urls[asset.band_name] = asset.href

    missing = [b for b in S2_BAND_NAMES if b not in band_urls]
    if missing:
        raise PreprocessingCompatibilityError(
            f"Scene {scene.scene_id} is missing public HTTPS URLs for bands: {', '.join(missing)}."
        )

    # Run GCS mirror lookup concurrently with 10m reference band B04 resolution/read
    max_workers = max(2, min(8, int(settings.raster_max_concurrent_bands)))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        gcs_future = executor.submit(
            _discover_gcs_l1c_urls, scene.mgrs_tile, scene.product_uri
        )
        grid, aoi_utm_geom, ref_arr, ref_mirror, ref_cached = _resolve_target_grid_and_ref_band(
            scene,
            aoi_geojson_wgs84,
            "B04",
            band_urls["B04"],
            None,
            bypass_cache=bypass_cache,
        )
        gcs_urls = gcs_future.result()

        logger.info(
            "Acquiring 13 L1C bands for %s: grid=%dx%d @ %.1fm (%s, workers=%d)",
            scene.scene_id,
            grid.height,
            grid.width,
            abs(grid.transform.a),
            grid.crs,
            max_workers,
        )

        raw_bands: dict[str, np.ndarray] = {}
        mirrors_used: set[str] = set()
        cache_hits = 0
        cache_fetches = 0

        if ref_arr is not None:
            raw_bands["B04"] = ref_arr
            if ref_mirror:
                mirrors_used.add(ref_mirror)
            if ref_cached:
                cache_hits += 1
            else:
                cache_fetches += 1

        remaining_bands = [b for b in S2_BAND_NAMES if b not in raw_bands]

        # Submit remaining bands AND optional L1C cloud mask concurrently in the same pool!
        band_futures = [
            executor.submit(
                _cached_band_read,
                scene,
                aoi_geojson_wgs84,
                b,
                band_urls[b],
                gcs_urls.get(b),
                grid,
                bypass_cache=bypass_cache,
            )
            for b in remaining_bands
        ]
        cloud_future = (
            executor.submit(
                _cached_l1c_cloud_mask,
                scene,
                aoi_geojson_wgs84,
                gcs_urls["MSK_CLASSI"],
                grid,
                bypass_cache=bypass_cache,
            )
            if "MSK_CLASSI" in gcs_urls
            else None
        )

        for fut in band_futures:
            bname, arr, mirror, from_cache = fut.result()
            raw_bands[bname] = arr
            mirrors_used.add(mirror)
            if from_cache:
                cache_hits += 1
            else:
                cache_fetches += 1

        cloud_arr = cloud_future.result() if cloud_future is not None else None

    # Harmonize radiometry using authoritative per-band STAC scale/offset metadata
    band_asset_meta = {
        asset.band_name: asset
        for asset in scene.assets.values()
        if asset.band_name
    }
    harmonized_bands: dict[str, np.ndarray] = {}
    all_bands_valid = np.ones((grid.height, grid.width), dtype=bool)
    used_stac_meta = True
    pb04_applied = False
    for bname in S2_BAND_NAMES:
        meta = band_asset_meta.get(bname)
        b_scale = meta.scale if meta else None
        b_offset = meta.offset if meta else None
        b_nodata = meta.nodata if (meta and meta.nodata is not None) else 0
        if b_scale is None or b_offset is None:
            used_stac_meta = False
        elif b_offset < 0:
            pb04_applied = True
        harm, valid_b = apply_pb04_radiometric_harmonization(
            raw_bands[bname],
            processing_baseline=scene.processing_baseline,
            nodata_value=b_nodata,
            scale=b_scale,
            offset=b_offset,
        )
        harmonized_bands[bname] = harm
        all_bands_valid &= valid_b

    if not used_stac_meta and scene.processing_baseline is not None:
        try:
            pb04_applied = pb04_applied or (float(scene.processing_baseline) >= 4.0)
        except ValueError:
            pass
    offset_source = (
        "stac_raster_bands_metadata"
        if used_stac_meta
        else "processing_baseline_fallback"
    )

    inside_aoi = geometry_mask(
        [aoi_utm_geom],
        out_shape=(grid.height, grid.width),
        transform=grid.transform,
        invert=True,
        all_touched=False,
    )

    cloud_mask_source = "none (nodata-only; L1C scene metadata cloud_cover checked)"
    cloud_masked_pixels = 0
    cloud_free = np.ones((grid.height, grid.width), dtype=bool)
    if cloud_arr is not None:
        cloud_mask_source = "Sentinel-2 L1C QI_DATA/MSK_CLASSI_B00.jp2 (opaque + cirrus + snow)"
        cloud_masked_pixels = int((inside_aoi & all_bands_valid & cloud_arr).sum())
        cloud_free = ~cloud_arr

    valid_mask = inside_aoi & all_bands_valid & cloud_free
    if not valid_mask.any():
        raise LiveAcquisitionError(
            "No valid cloud-free pixels remain inside the AOI for this scene. "
            "Try selecting a lower-cloud scene or adjusting the AOI."
        )

    stack_chw = validate_band_stack_for_ms13(harmonized_bands)
    elapsed = round(time.perf_counter() - t0, 2)

    return AcquiredL1CStack(
        harmonized_stack_chw=stack_chw,
        valid_mask_hw=valid_mask,
        cloud_masked_pixels=cloud_masked_pixels,
        crs=grid.crs,
        transform=grid.transform,
        pb04_offset_applied=pb04_applied,
        radiometric_offset_source=offset_source,
        cloud_mask_source=cloud_mask_source,
        asset_source_mirror=", ".join(sorted(mirrors_used)),
        acquisition_time_sec=elapsed,
        cache_band_hits=cache_hits,
        cache_band_fetches=cache_fetches,
    )


def acquire_band_subset_reflectance(
    scene: SceneResult,
    aoi_geojson_wgs84: dict[str, Any],
    required_bands: list[str],
    *,
    bypass_cache: bool = False,
) -> AcquiredBandSubset:
    """Acquire only the requested spectral bands on the shared 10m UTM grid.

    Reuses per-band cached arrays downloaded by segmentation or previous spectral index runs.
    """
    t0 = time.perf_counter()
    settings = get_settings()

    band_assets = {
        asset.band_name: asset
        for asset in scene.assets.values()
        if asset.band_name and asset.public_https
    }
    missing = [b for b in required_bands if b not in band_assets]
    if missing:
        raise PreprocessingCompatibilityError(
            f"Scene {scene.scene_id} is missing required spectral band(s): {', '.join(missing)}."
        )

    # Prefer B04 if present in scene (aligns exact cache hit with L1C segmentation), else B08/B03/B02
    ref_band = next(
        (b for b in ("B04", "B08", "B03", "B02") if b in band_assets and b in required_bands),
        next((b for b in ("B04", "B08", "B03", "B02") if b in band_assets), required_bands[0]),
    )

    max_workers = max(2, min(6, int(settings.raster_max_concurrent_bands)))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        gcs_future = (
            executor.submit(_discover_gcs_l1c_urls, scene.mgrs_tile, scene.product_uri)
            if scene.processing_level == "L1C"
            else None
        )
        grid, aoi_utm_geom, ref_arr, ref_mirror, ref_cached = _resolve_target_grid_and_ref_band(
            scene,
            aoi_geojson_wgs84,
            ref_band,
            band_assets[ref_band].href,
            None,
            bypass_cache=bypass_cache,
        )
        gcs_urls = gcs_future.result() if gcs_future is not None else {}

        raw_bands: dict[str, np.ndarray] = {}
        mirrors_used: set[str] = set()
        cache_hits = 0
        cache_fetches = 0

        if ref_arr is not None and ref_band in required_bands:
            raw_bands[ref_band] = ref_arr
            if ref_mirror:
                mirrors_used.add(ref_mirror)
            if ref_cached:
                cache_hits += 1
            else:
                cache_fetches += 1

        remaining = [b for b in required_bands if b not in raw_bands]
        band_futures = [
            executor.submit(
                _cached_band_read,
                scene,
                aoi_geojson_wgs84,
                b,
                band_assets[b].href,
                gcs_urls.get(b),
                grid,
                bypass_cache=bypass_cache,
            )
            for b in remaining
        ]
        cloud_future = (
            executor.submit(
                _cached_l1c_cloud_mask,
                scene,
                aoi_geojson_wgs84,
                gcs_urls["MSK_CLASSI"],
                grid,
                bypass_cache=bypass_cache,
            )
            if scene.processing_level == "L1C" and "MSK_CLASSI" in gcs_urls
            else None
        )

        for fut in band_futures:
            bname, arr, mirror, from_cache = fut.result()
            raw_bands[bname] = arr
            mirrors_used.add(mirror)
            if from_cache:
                cache_hits += 1
            else:
                cache_fetches += 1

        cloud_arr = cloud_future.result() if cloud_future is not None else None

    reflectance_bands: dict[str, np.ndarray] = {}
    all_valid = np.ones((grid.height, grid.width), dtype=bool)
    used_stac_meta = True
    for bname in required_bands:
        meta = band_assets[bname]
        b_scale = meta.scale
        b_offset = meta.offset
        b_nodata = meta.nodata if meta.nodata is not None else 0
        if b_scale is None or b_offset is None:
            used_stac_meta = False
        harm_dn, valid_b = apply_pb04_radiometric_harmonization(
            raw_bands[bname],
            processing_baseline=scene.processing_baseline,
            nodata_value=b_nodata,
            scale=b_scale,
            offset=b_offset,
        )
        reflectance_bands[bname] = np.clip(harm_dn / 10000.0, 0.0, 1.5).astype(np.float32)
        all_valid &= valid_b

    inside_aoi = geometry_mask(
        [aoi_utm_geom],
        out_shape=(grid.height, grid.width),
        transform=grid.transform,
        invert=True,
        all_touched=False,
    )

    cloud_mask_source = "nodata-only"
    cloud_masked_pixels = 0
    cloud_free = np.ones((grid.height, grid.width), dtype=bool)
    if cloud_arr is not None:
        cloud_mask_source = "Sentinel-2 L1C QI_DATA/MSK_CLASSI_B00.jp2"
        cloud_masked_pixels = int((inside_aoi & all_valid & cloud_arr).sum())
        cloud_free = ~cloud_arr
    elif scene.has_scl_mask and "scl" in scene.assets and scene.assets["scl"].public_https:
        try:
            with rasterio.Env(**_GDAL_CURL_ENV):
                with rasterio.open(f"/vsicurl/{scene.assets['scl'].href}") as scl_src:
                    margin = max(abs(scl_src.res[0]), abs(scl_src.res[1])) * 2.0
                    minx, miny, maxx, maxy = grid.bounds
                    win = from_bounds(
                        minx - margin, miny - margin, maxx + margin, maxy + margin, scl_src.transform
                    ).round_offsets().round_lengths()
                    clipped_scl = win.intersection(Window(0, 0, scl_src.width, scl_src.height))
                    scl_raw = scl_src.read(1, window=clipped_scl)
                    scl_dst = np.zeros((grid.height, grid.width), dtype=np.uint8)
                    reproject(
                        source=scl_raw,
                        destination=scl_dst,
                        src_transform=window_transform(clipped_scl, scl_src.transform),
                        src_crs=scl_src.crs,
                        dst_transform=grid.transform,
                        dst_crs=grid.crs,
                        resampling=Resampling.nearest,
                    )
                    bad = np.isin(scl_dst, list(SCL_INVALID_CLASSES))
                    cloud_mask_source = "Sentinel-2 L2A SCL (classes 0,1,3,8,9,10 excluded)"
                    cloud_masked_pixels = int((inside_aoi & all_valid & bad).sum())
                    cloud_free = ~bad
        except Exception as exc:
            logger.warning("L2A SCL cloud mask read skipped: %s", exc)

    valid_mask = inside_aoi & all_valid & cloud_free
    if not valid_mask.any():
        raise LiveAcquisitionError(
            "Insufficient valid cloud-free pixels inside the AOI to compute spectral index."
        )

    return AcquiredBandSubset(
        reflectance_bands=reflectance_bands,
        valid_mask_hw=valid_mask,
        cloud_masked_pixels=cloud_masked_pixels,
        crs=grid.crs,
        transform=grid.transform,
        radiometric_offset_source=(
            "stac_raster_bands_metadata" if used_stac_meta else "processing_baseline_fallback"
        ),
        cloud_mask_source=cloud_mask_source,
        asset_source_mirror=", ".join(sorted(mirrors_used)),
        acquisition_time_sec=round(time.perf_counter() - t0, 2),
        cache_band_hits=cache_hits,
        cache_band_fetches=cache_fetches,
    )
