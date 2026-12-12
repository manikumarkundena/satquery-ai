"""Typed request and response schemas for live Sentinel-2 L1C land-cover analysis & persistence."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field

from backend.schemas.aoi import AOIMetrics, GeoJSONPolygonGeometry


class AnalysisRunRequest(BaseModel):
    """Request to run real 13-band U-Net segmentation over a live STAC scene and AOI."""

    scene_id: str = Field(..., min_length=3)
    collection: str = Field(..., min_length=3)
    aoi: GeoJSONPolygonGeometry
    force_recompute: bool = False


class ClassAreaStat(BaseModel):
    """Physical area statistics for one of the 8 DFC2020 land-cover classes (model prediction)."""

    class_id: int
    class_name: str
    color_hex: str
    pixels: int
    area_m2: float
    area_hectares: float
    area_km2: float
    percentage_valid: float


class TensorDiagnostics(BaseModel):
    """Verified preprocessing & model tensor diagnostics for scientific traceability."""

    band_order: list[str]
    tensor_shape: list[int]
    harmonized_dn_range: list[float]
    normalized_z_range: list[float]
    per_band_harmonized_mean: dict[str, float]
    pb04_offset_applied: bool
    radiometric_offset_source: str = "stac_raster_bands_metadata"
    cloud_mask_source: str
    asset_source_mirror: str
    device: str
    tile_size: int
    tile_stride: int
    num_tiles: int
    acquisition_time_sec: float
    inference_time_ms: float
    total_time_sec: float
    mean_confidence: float | None = None
    low_confidence_pct: float | None = None
    confidence_calibrated: bool = False
    cache_band_hits: int = 0
    cache_band_fetches: int = 0


class AnalysisRunResponse(BaseModel):
    """Complete persisted result of executing the locked MS13 U-Net on live L1C imagery."""

    analysis_id: str
    status: str = "completed"
    reused_from_cache: bool = False
    created_at: str | None = None
    scene_id: str
    collection: str
    acquisition_date: str
    processing_level: str
    processing_baseline: str | None = None
    model_run_name: str
    checkpoint_path: str = "checkpoints/unet_ms13_wce_dice_e10/best.pt"
    checkpoint_sha256: str = ""
    prediction_disclaimer: str = (
        "Model prediction from locked DFC2020-trained MS13 U-Net (58.01% val mIoU); "
        "not independently verified ground truth."
    )
    preprocessing_config: dict[str, Any] = Field(default_factory=dict)
    aoi_geojson: dict[str, Any] | None = None
    crs: str
    pixel_resolution_m: float
    raster_shape: list[int]
    aoi_metrics: AOIMetrics
    valid_pixels: int
    ignored_pixels: int
    cloud_masked_pixels: int
    valid_area_km2: float
    ignored_area_km2: float
    overlay_url: str
    overlay_coordinates_wgs84: list[list[float]]
    geotiff_download_url: str
    class_statistics: list[ClassAreaStat]
    quality_warnings: list[str] = Field(default_factory=list)
    tensor_diagnostics: TensorDiagnostics


class AnalysisHistoryItem(BaseModel):
    """Compact summary item for listing persisted analysis history."""

    analysis_id: str
    status: str
    scene_id: str
    collection: str
    acquisition_date: str
    processing_baseline: str | None = None
    crs: str
    valid_area_km2: float
    cloud_masked_pixels: int
    dominant_class: str | None = None
    dominant_class_pct: float | None = None
    created_at: str
    quality_warning_count: int = 0
