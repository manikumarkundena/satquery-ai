"""Schemas for asynchronous background geospatial analysis jobs."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field

from backend.schemas.aoi import GeoJSONPolygonGeometry

JobType = Literal[
    "segmentation",
    "spectral_index",
    "temporal_compare",
    "sar_analysis",
    "multimodal_fusion",
]
JobStatus = Literal[
    "queued",
    "running",
    "completed",
    "failed",
    "cancelled",
    "timed_out",
    "blocked_incompatible",
]


class AnalysisJobRequest(BaseModel):
    """Request payload to submit an asynchronous geospatial job."""

    job_type: JobType = "segmentation"
    scene_id: str = Field(..., min_length=3)
    collection: str = Field(default="sentinel-2-l1c", min_length=3)
    aoi: GeoJSONPolygonGeometry
    # Optional fields for spectral_index, temporal_compare, or multimodal_fusion jobs
    index_type: Literal["NDVI", "NDWI", "NDBI"] | None = None
    after_scene_id: str | None = None
    sar_scene_id: str | None = None
    sar_collection: str = "sentinel-1-rtc"
    force_recompute: bool = False


class AnalysisJobRecord(BaseModel):
    """Tracked asynchronous job record with progress, cancellation, and result pointer."""

    job_id: str
    job_type: str = "segmentation"
    scene_id: str
    collection: str
    status: JobStatus
    progress_pct: int = Field(default=0, ge=0, le=100)
    stage_message: str = "Queued"
    cancel_requested: bool = False
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    result_id: str | None = None
    result: dict[str, Any] | None = None
    message: str = ""
    error_code: str | None = None
    blockers: list[str] = Field(default_factory=list)
