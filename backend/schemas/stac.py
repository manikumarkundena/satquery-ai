"""Typed STAC scene search request and response schemas."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator, model_validator

from backend.schemas.aoi import AOIMetrics, GeoJSONPolygonGeometry
from backend.schemas.model import BandCompatibilitySchema


SortOption = Literal["cloud_asc", "date_desc", "date_asc", "balanced"]


class SceneSearchRequest(BaseModel):
    """Validated search parameters for real Sentinel-2 STAC queries."""

    aoi: GeoJSONPolygonGeometry
    start_date: date = Field(..., description="Inclusive start date (YYYY-MM-DD).")
    end_date: date = Field(..., description="Inclusive end date (YYYY-MM-DD).")
    max_cloud_cover: float = Field(
        default=20.0,
        ge=0.0,
        le=100.0,
        description="Maximum acceptable cloud cover percentage (0-100).",
    )
    collection: str = Field(
        default="sentinel-2-l2a",
        description="Target STAC collection (e.g. sentinel-2-l2a, sentinel-2-c1-l2a, sentinel-2-l1c).",
    )
    limit: int = Field(default=20, ge=1, le=50)
    sort_by: SortOption = Field(default="balanced")

    @field_validator("collection")
    @classmethod
    def normalize_collection(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("Collection must be a non-empty string.")
        return cleaned

    @model_validator(mode="after")
    def validate_dates(self) -> "SceneSearchRequest":
        if self.start_date > self.end_date:
            raise ValueError(
                f"start_date ({self.start_date}) cannot be after end_date ({self.end_date})."
            )
        delta_days = (self.end_date - self.start_date).days
        if delta_days > 1825:
            raise ValueError(
                f"Date range spans {delta_days} days; maximum allowed search window is 1825 days (5 years)."
            )
        return self


class SceneAssetInfo(BaseModel):
    """Normalized metadata for a single STAC asset."""

    key: str
    band_name: str | None = None
    title: str | None = None
    href: str
    media_type: str | None = None
    gsd_meters: float | None = None
    protocol: str
    public_https: bool
    roles: list[str] = Field(default_factory=list)
    scale: float | None = None
    offset: float | None = None
    nodata: float | int | None = None


class ScenePreviewInfo(BaseModel):
    """RGB preview / thumbnail availability for map or inspector display."""

    thumbnail_url: str | None = None
    visual_url: str | None = None
    preview_available: bool = False
    media_type: str | None = None


class SceneResult(BaseModel):
    """Real Sentinel-2 STAC item normalized for SatQuery AI UI and downstream services."""

    scene_id: str
    collection: str
    provider: str
    acquisition_datetime: str
    acquisition_date: str
    cloud_cover: float | None = None
    platform: str | None = None
    constellation: str | None = None
    mgrs_tile: str | None = None
    epsg: int | None = None
    processing_level: str
    processing_baseline: str | None = None
    product_uri: str | None = None
    bbox: list[float] | None = None
    geometry: dict[str, Any] | None = None
    preview: ScenePreviewInfo
    available_spectral_bands: list[str] = Field(default_factory=list)
    missing_model_bands: list[str] = Field(default_factory=list)
    has_scl_mask: bool = False
    asset_count: int = 0
    assets: dict[str, SceneAssetInfo] = Field(default_factory=dict)
    compatibility: BandCompatibilitySchema
    stac_item_url: str | None = None


class CollectionInfo(BaseModel):
    """Metadata describing a supported Sentinel-2 STAC collection."""

    id: str
    title: str
    processing_level: str
    band_count: int
    has_b10_cirrus: bool
    public_https_cogs: bool
    has_scl_mask: bool
    notes: str


class SceneSearchResponse(BaseModel):
    """Full response returned by POST /api/v1/scenes/search."""

    provider: str
    stac_api_url: str
    collection: str
    aoi_metrics: AOIMetrics
    query: dict[str, Any]
    total_matched: int | None = None
    returned_count: int
    scenes: list[SceneResult]
    warnings: list[str] = Field(default_factory=list)
