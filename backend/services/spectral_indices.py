"""Deterministic spectral index computation (NDVI, NDWI, NDBI) from real Sentinel-2 bands."""

from __future__ import annotations

import logging
from pathlib import Path
import uuid

import numpy as np

from backend.core.config import Settings, get_settings
from backend.schemas.intelligence import (
    SpectralIndexCategory,
    SpectralIndexRequest,
    SpectralIndexResponse,
    SpectralIndexType,
)
from backend.services.aoi_validation import validate_aoi_geometry
from backend.services.geospatial_output import (
    validate_metric_georeferencing,
    write_spectral_index_overlay_png,
)
from backend.services.raster_preprocessing import acquire_band_subset_reflectance
from backend.services.repository import (
    find_matching_spectral_index,
    save_spectral_index_record,
)
from backend.services.stac_client import STACClient

logger = logging.getLogger("satquery.tools.spectral")

_INDEX_SPECS: dict[SpectralIndexType, dict] = {
    "NDVI": {
        "bands": ["B08", "B04"],
        "formula": "NDVI = (B08 - B04) / (B08 + B04)",
        "disclaimer": (
            "NDVI measures relative near-infrared vs. red reflectance sensitivity to live "
            "chlorophyll/canopy vigor. It is an optical indicator influenced by soil moisture, "
            "seasonality, and atmospheric scattering — not definitive ground-truth biomass."
        ),
        "bins": [
            ("Non-vegetated / Water / Built-up", "< 0.15", "#64748b", -1.01, 0.15),
            ("Sparse Vegetation / Bare Soil", "0.15 – 0.35", "#d9b35c", 0.15, 0.35),
            ("Moderate Vegetation", "0.35 – 0.60", "#65a30d", 0.35, 0.60),
            ("Dense Vigorous Vegetation", "> 0.60", "#15803d", 0.60, 1.01),
        ],
    },
    "NDWI": {
        "bands": ["B03", "B08"],
        "formula": "NDWI (McFeeters) = (B03 - B08) / (B03 + B08)",
        "disclaimer": (
            "McFeeters NDWI highlights open surface water using Green vs. NIR reflectance. "
            "Dark urban shadows, wet rooftops, and turbid water can overlap with positive NDWI "
            "values — treat as a spectral indicator, not confirmed hydrological ground truth."
        ),
        "bins": [
            ("Dry Land / Dense Vegetation", "< -0.20", "#a16207", -1.01, -0.20),
            ("Mixed Soil / Built-up", "-0.20 – 0.00", "#94a3b8", -0.20, 0.00),
            ("Moist / Shallow / Shadowed", "0.00 – 0.20", "#38bdf8", 0.00, 0.20),
            ("Likely Open Surface Water", "> 0.20", "#0284c7", 0.20, 1.01),
        ],
    },
    "NDBI": {
        "bands": ["B11", "B08"],
        "formula": "NDBI = (B11 - B08) / (B11 + B08)",
        "disclaimer": (
            "NDBI contrasts SWIR-1 (B11, 20 m resampled to 10 m) against NIR (B08) to highlight "
            "impervious surfaces. Dry bare soil and harvested cropland frequently produce positive "
            "NDBI similar to urban areas — not definitive confirmed built-up ground truth."
        ),
        "bins": [
            ("Vegetated / Water Surfaces", "< -0.15", "#15803d", -1.01, -0.15),
            ("Mixed / Low-Density Cover", "-0.15 – 0.00", "#94a3b8", -0.15, 0.00),
            ("Moderate Built-up / Dry Soil", "0.00 – 0.15", "#f59e0b", 0.00, 0.15),
            ("High Impervious / Bare Signal", "> 0.15", "#ea580c", 0.15, 1.01),
        ],
    },
}


class SpectralIndexService:
    """Computes and persists deterministic NDVI, NDWI, and NDBI analyses."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    @property
    def output_root(self) -> Path:
        out = self.settings.output_dir
        return out if out.is_absolute() else (self.settings.repo_root / out)

    def compute_index(
        self,
        request: SpectralIndexRequest,
        stac_client: STACClient,
        *,
        progress_callback=None,
    ) -> SpectralIndexResponse:
        def _progress(pct: int, msg: str) -> None:
            if progress_callback:
                progress_callback(pct, msg)

        _progress(10, "Validating AOI bounds")
        normalized_aoi, _ = validate_aoi_geometry(
            request.aoi,
            min_area_km2=self.settings.aoi_min_area_km2,
            max_area_km2=self.settings.inference_max_area_km2,
            max_vertices=self.settings.aoi_max_vertices,
        )

        if not request.force_recompute:
            cached = find_matching_spectral_index(
                request.index_type, request.scene_id, normalized_aoi
            )
            if cached is not None:
                ov_path = self.output_root / cached.index_id / f"{cached.index_type.lower()}.png"
                if ov_path.is_file():
                    _progress(100, f"Reused persisted {request.index_type} analysis")
                    return cached

        spec = _INDEX_SPECS[request.index_type]
        bands_needed: list[str] = spec["bands"]

        _progress(25, f"Fetching STAC metadata and reading {bands_needed} for {request.scene_id}")
        scene = stac_client.get_scene(request.collection, request.scene_id)
        subset = acquire_band_subset_reflectance(scene, normalized_aoi, bands_needed)

        _progress(70, f"Computing deterministic {request.index_type} over valid pixels")
        b_num = subset.reflectance_bands[bands_needed[0]]
        b_den = subset.reflectance_bands[bands_needed[1]]
        denom = b_num + b_den

        valid = subset.valid_mask_hw & (np.abs(denom) > 1e-6)
        valid_pixels = int(valid.sum())
        if valid_pixels == 0:
            raise ValueError(
                f"No valid cloud-free pixels with positive reflectance found for {request.index_type}."
            )

        index_arr = np.zeros_like(b_num, dtype=np.float32)
        index_arr[valid] = np.clip((b_num[valid] - b_den[valid]) / denom[valid], -1.0, 1.0)
        vals = index_arr[valid]

        pixel_area_m2 = validate_metric_georeferencing(subset.crs, subset.transform)
        valid_area_km2 = round((valid_pixels * pixel_area_m2) / 1_000_000.0, 6)

        categories: list[SpectralIndexCategory] = []
        for label, range_label, color_hex, lo, hi in spec["bins"]:
            if lo < -1.0:
                cnt = int((vals < hi).sum())
            elif hi > 1.0:
                cnt = int((vals >= lo).sum())
            else:
                cnt = int(((vals >= lo) & (vals < hi)).sum())
            categories.append(
                SpectralIndexCategory(
                    label=label,
                    range_label=range_label,
                    color_hex=color_hex,
                    pixels=cnt,
                    area_km2=round((cnt * pixel_area_m2) / 1_000_000.0, 6),
                    percentage_valid=round(100.0 * cnt / valid_pixels, 2),
                )
            )

        _progress(88, f"Rendering georeferenced {request.index_type} overlay PNG")
        index_id = f"idx_{uuid.uuid4().hex[:12]}"
        out_path = self.output_root / index_id / f"{request.index_type.lower()}.png"
        _, corners = write_spectral_index_overlay_png(
            index_arr,
            valid,
            index_type=request.index_type,
            output_path=out_path,
            crs=subset.crs,
            transform=subset.transform,
        )

        warnings: list[str] = []
        if subset.cloud_masked_pixels > 0:
            total = valid_pixels + subset.cloud_masked_pixels
            pct = 100.0 * subset.cloud_masked_pixels / max(1, total)
            warnings.append(
                f"{subset.cloud_masked_pixels:,} pixels ({pct:.1f}%) were masked for clouds/nodata ({subset.cloud_mask_source})."
            )
        if request.index_type == "NDBI":
            warnings.append(
                "B11 (SWIR-1, 20 m native) was bilinearly resampled onto the 10 m B08 grid."
            )
        if scene.processing_level == "L1C":
            warnings.append(
                "Computed from Top-of-Atmosphere (L1C) reflectance harmonized via "
                f"{subset.radiometric_offset_source}; atmospheric path radiance can slightly dampen index contrast."
            )

        res = SpectralIndexResponse(
            index_id=index_id,
            index_type=request.index_type,
            reused_from_cache=False,
            scene_id=scene.scene_id,
            collection=scene.collection,
            acquisition_date=scene.acquisition_date,
            crs=str(subset.crs),
            pixel_resolution_m=round(abs(float(subset.transform.a)), 3),
            valid_pixels=valid_pixels,
            cloud_masked_pixels=subset.cloud_masked_pixels,
            valid_area_km2=valid_area_km2,
            formula=spec["formula"],
            bands_used=bands_needed,
            mean=round(float(vals.mean()), 4),
            median=round(float(np.median(vals)), 4),
            std=round(float(vals.std()), 4),
            p10=round(float(np.percentile(vals, 10)), 4),
            p90=round(float(np.percentile(vals, 90)), 4),
            min_value=round(float(vals.min()), 4),
            max_value=round(float(vals.max()), 4),
            category_breakdown=categories,
            overlay_url=f"{self.settings.api_prefix}/intelligence/indices/{index_id}/overlay.png",
            overlay_coordinates_wgs84=corners,
            interpretation_disclaimer=spec["disclaimer"],
            warnings=warnings,
        )
        persisted = save_spectral_index_record(res, normalized_aoi)
        _progress(100, f"{request.index_type} computation complete")
        return persisted
