"""Typed Pydantic schemas for Sentinel-1 SAR discovery, backscatter analysis, and optical-SAR fusion."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class SARAssetInfo(BaseModel):
    """Metadata for a single Sentinel-1 polarization asset."""

    key: str
    polarization: str
    href: str
    media_type: str | None = None
    spatial_resolution_m: float | None = None
    nodata: float | int | None = None
    data_type: str | None = None
    requires_sas_signing: bool = True


class SARSceneResult(BaseModel):
    """Normalized live Sentinel-1 SAR scene from Microsoft Planetary Computer STAC."""

    scene_id: str
    collection: str
    sensor: Literal["sentinel-1"] = "sentinel-1"
    platform: str | None = None
    acquisition_datetime: str
    acquisition_date: str
    orbit_direction: str | None = None  # "ascending" | "descending"
    relative_orbit: int | None = None
    absolute_orbit: int | None = None
    instrument_mode: str | None = None  # e.g. "IW"
    product_type: str | None = None  # e.g. "GRD"
    calibration_type: str = "RTC gamma0 linear power (float32)"
    polarizations: list[str] = Field(default_factory=list)
    crs: str | None = None
    pixel_spacing_m: float | None = 10.0
    bbox: list[float]
    footprint: dict[str, Any] | None = None
    assets: dict[str, SARAssetInfo] = Field(default_factory=dict)
    compatible_for_rtc_analysis: bool = False
    compatibility_notes: list[str] = Field(default_factory=list)
    provider: str = "Microsoft Planetary Computer STAC (sentinel-1-rtc)"


class SARSearchRequest(BaseModel):
    """Validated request for live Sentinel-1 SAR discovery."""

    aoi: dict[str, Any]
    start_date: date
    end_date: date
    collection: str = Field(default="sentinel-1-rtc")
    orbit_direction: Literal["any", "ascending", "descending"] = "any"
    polarization_filter: Literal["any", "VV+VH", "VV", "VH"] = "any"
    limit: int = Field(default=15, ge=1, le=50)

    @model_validator(mode="after")
    def _validate_dates(self) -> "SARSearchRequest":
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date.")
        if (self.end_date - self.start_date).days > 1825:
            raise ValueError("Date range cannot exceed 5 years (1,825 days).")
        return self


class SARSearchResponse(BaseModel):
    """Live Sentinel-1 SAR search response."""

    provider: str
    stac_api_url: str
    collection: str
    query_datetime: str
    aoi_area_km2: float
    aoi_bbox: list[float]
    matched_count: int
    returned_count: int
    scenes: list[SARSceneResult]
    warnings: list[str] = Field(default_factory=list)


class SARAnalysisRequest(BaseModel):
    """Request to acquire and analyze Sentinel-1 RTC VV/VH backscatter over an AOI."""

    scene_id: str = Field(..., min_length=3, max_length=256)
    collection: str = Field(default="sentinel-1-rtc")
    aoi: dict[str, Any]
    visualization_mode: Literal["dual_pol_rgb", "vv_db", "vh_db", "vv_vh_ratio"] = "dual_pol_rgb"
    force_recompute: bool = False


class SARPolarizationStats(BaseModel):
    """Summary statistics in decibels (dB) for a single SAR polarization or ratio."""

    name: str
    units: str = "dB (10 * log10 gamma0)"
    mean_db: float
    median_db: float
    std_db: float
    min_db: float
    max_db: float
    p10_db: float
    p90_db: float


class SARAnalysisResponse(BaseModel):
    """Georeferenced Sentinel-1 RTC backscatter analysis result."""

    sar_analysis_id: str
    scene_id: str
    collection: str
    platform: str | None = None
    acquisition_date: str
    orbit_direction: str | None = None
    relative_orbit: int | None = None
    instrument_mode: str | None = None
    polarizations_used: list[str]
    calibration_formula: str
    crs: str
    pixel_size_m: float
    raster_width: int
    raster_height: int
    valid_pixels: int
    excluded_pixels: int
    valid_area_km2: float
    vv_stats: SARPolarizationStats | None = None
    vh_stats: SARPolarizationStats | None = None
    vv_vh_ratio_stats: SARPolarizationStats | None = None
    low_backscatter_water_like_pct: float | None = None
    low_backscatter_water_like_area_km2: float | None = None
    high_backscatter_urban_like_pct: float | None = None
    high_backscatter_urban_like_area_km2: float | None = None
    overlay_url: str
    vv_overlay_url: str | None = None
    vh_overlay_url: str | None = None
    geotiff_url: str
    overlay_corners: list[list[float]]
    acquisition_time_sec: float
    total_time_sec: float
    cache_band_hits: int = 0
    cache_band_fetches: int = 0
    quality_warnings: list[str] = Field(default_factory=list)
    scientific_disclaimer: str = (
        "Sentinel-1 RTC backscatter metrics are C-band radar physical indicators "
        "(gamma0 dB), not verified land-cover ground truth. SAR bands are never fed "
        "into the 13-band optical Sentinel-2 U-Net."
    )


class MultimodalFusionRequest(BaseModel):
    """Request for spatially aligned Sentinel-2 Optical + Sentinel-1 SAR evidence fusion."""

    optical_scene_id: str = Field(..., min_length=3, max_length=256)
    optical_collection: str = Field(default="sentinel-2-l1c")
    sar_scene_id: str = Field(..., min_length=3, max_length=256)
    sar_collection: str = Field(default="sentinel-1-rtc")
    aoi: dict[str, Any]
    force_recompute: bool = False


class CrossSensorDomainComparison(BaseModel):
    """Independent optical vs. SAR cross-sensor evidence summary for one physical domain."""

    domain: Literal["water", "vegetation", "built_up"]
    optical_criterion: str
    sar_criterion: str
    optical_area_km2: float
    optical_pct: float
    sar_area_km2: float
    sar_pct: float
    joint_agreement_area_km2: float
    joint_agreement_pct: float
    optical_only_area_km2: float
    sar_only_area_km2: float
    agreement_iou: float
    interpretation: str


class MultimodalFusionResponse(BaseModel):
    """Spatially aligned optical-SAR evidence-level fusion response."""

    fusion_id: str
    fusion_level: str = (
        "Evidence-level fusion (independently computed Sentinel-2 optical and "
        "Sentinel-1 SAR analyses aligned to a common 10 m UTM grid — NOT a trained "
        "multimodal neural network)"
    )
    optical_analysis_id: str
    sar_analysis_id: str
    optical_scene_id: str
    optical_acquisition_date: str
    sar_scene_id: str
    sar_acquisition_date: str
    sar_orbit_direction: str | None = None
    temporal_gap_days: int
    temporal_compatibility: Literal["high (<=7 days)", "moderate (8-21 days)", "low (>21 days)"]
    crs: str
    pixel_size_m: float
    raster_width: int
    raster_height: int
    joint_valid_pixels: int
    joint_valid_area_km2: float
    optical_cloud_masked_sar_valid_pixels: int
    optical_cloud_masked_sar_valid_area_km2: float
    optical_overlay_url: str
    sar_overlay_url: str
    agreement_overlay_url: str
    overlay_corners: list[list[float]]
    domain_comparisons: list[CrossSensorDomainComparison]
    optical_ndvi_mean: float | None = None
    optical_ndwi_mean: float | None = None
    optical_ndbi_mean: float | None = None
    sar_vv_mean_db: float | None = None
    sar_vh_mean_db: float | None = None
    sar_vv_vh_ratio_mean_db: float | None = None
    warnings: list[str] = Field(default_factory=list)
    total_time_sec: float
