"""SQLAlchemy ORM models for persistent analysis records, temporal comparisons, indices, and async jobs."""

from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.db.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AnalysisRecordORM(Base):
    """Persistent record of a completed Sentinel-2 land-cover segmentation run."""

    __tablename__ = "analysis_records"

    analysis_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    status: Mapped[str] = mapped_column(String(32), default="completed", index=True)
    aoi_hash: Mapped[str] = mapped_column(String(64), index=True)
    aoi_geojson_json: Mapped[str] = mapped_column(Text)
    aoi_metrics_json: Mapped[str] = mapped_column(Text)

    scene_id: Mapped[str] = mapped_column(String(128), index=True)
    acquisition_date: Mapped[str] = mapped_column(String(32), index=True)
    collection: Mapped[str] = mapped_column(String(64))
    processing_level: Mapped[str] = mapped_column(String(16))
    processing_baseline: Mapped[str | None] = mapped_column(String(32), nullable=True)

    model_run_name: Mapped[str] = mapped_column(String(64))
    checkpoint_path: Mapped[str] = mapped_column(String(256))
    checkpoint_sha256: Mapped[str] = mapped_column(String(64))
    preprocessing_config_json: Mapped[str] = mapped_column(Text)

    crs: Mapped[str] = mapped_column(String(64))
    pixel_resolution_m: Mapped[float] = mapped_column(Float)
    raster_shape_json: Mapped[str] = mapped_column(String(64))

    valid_pixels: Mapped[int] = mapped_column(Integer)
    ignored_pixels: Mapped[int] = mapped_column(Integer)
    cloud_masked_pixels: Mapped[int] = mapped_column(Integer)
    valid_area_km2: Mapped[float] = mapped_column(Float)
    ignored_area_km2: Mapped[float] = mapped_column(Float)

    class_statistics_json: Mapped[str] = mapped_column(Text)
    artifacts_json: Mapped[str] = mapped_column(Text)
    timings_json: Mapped[str] = mapped_column(Text)
    quality_warnings_json: Mapped[str] = mapped_column(Text)
    tensor_diagnostics_json: Mapped[str] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )
    owner_user_id: Mapped[str | None] = mapped_column(
        String(32), nullable=True, index=True
    )
    anon_session_hash: Mapped[str | None] = mapped_column(
        String(64), nullable=True, index=True
    )


class SpectralIndexRecordORM(Base):
    """Persistent record of an NDVI, NDWI, or NDBI spectral index computation."""

    __tablename__ = "spectral_index_records"

    index_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    index_type: Mapped[str] = mapped_column(String(16), index=True)  # NDVI, NDWI, NDBI
    scene_id: Mapped[str] = mapped_column(String(128), index=True)
    collection: Mapped[str] = mapped_column(String(64))
    acquisition_date: Mapped[str] = mapped_column(String(32))
    aoi_hash: Mapped[str] = mapped_column(String(64), index=True)
    aoi_geojson_json: Mapped[str] = mapped_column(Text)

    crs: Mapped[str] = mapped_column(String(64))
    valid_pixels: Mapped[int] = mapped_column(Integer)
    cloud_masked_pixels: Mapped[int] = mapped_column(Integer)
    valid_area_km2: Mapped[float] = mapped_column(Float)

    formula: Mapped[str] = mapped_column(String(128))
    stats_json: Mapped[str] = mapped_column(Text)
    category_breakdown_json: Mapped[str] = mapped_column(Text)
    overlay_url: Mapped[str] = mapped_column(String(256))
    overlay_coordinates_json: Mapped[str] = mapped_column(Text)
    warnings_json: Mapped[str] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )


class TemporalComparisonORM(Base):
    """Persistent record of a two-date temporal land-cover change comparison."""

    __tablename__ = "temporal_comparisons"

    comparison_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    aoi_hash: Mapped[str] = mapped_column(String(64), index=True)
    aoi_geojson_json: Mapped[str] = mapped_column(Text)

    before_analysis_id: Mapped[str] = mapped_column(String(32), index=True)
    after_analysis_id: Mapped[str] = mapped_column(String(32), index=True)
    before_scene_id: Mapped[str] = mapped_column(String(128))
    after_scene_id: Mapped[str] = mapped_column(String(128))
    before_date: Mapped[str] = mapped_column(String(32))
    after_date: Mapped[str] = mapped_column(String(32))

    common_crs: Mapped[str] = mapped_column(String(64))
    common_grid_shape_json: Mapped[str] = mapped_column(String(64))
    intersection_valid_pixels: Mapped[int] = mapped_column(Integer)
    intersection_valid_area_km2: Mapped[float] = mapped_column(Float)
    excluded_pixels: Mapped[int] = mapped_column(Integer)
    changed_pixels: Mapped[int] = mapped_column(Integer)
    changed_area_km2: Mapped[float] = mapped_column(Float)
    changed_percentage: Mapped[float] = mapped_column(Float)

    class_deltas_json: Mapped[str] = mapped_column(Text)
    transition_matrix_json: Mapped[str] = mapped_column(Text)
    top_transitions_json: Mapped[str] = mapped_column(Text)
    artifacts_json: Mapped[str] = mapped_column(Text)
    warnings_json: Mapped[str] = mapped_column(Text)
    corroboration_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )


class SchemaMigrationORM(Base):
    """Tracks applied database schema migration versions (SQLite and PostgreSQL)."""

    __tablename__ = "schema_migrations"

    version: Mapped[str] = mapped_column(String(64), primary_key=True)
    description: Mapped[str] = mapped_column(String(256))
    applied_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )


class SARAnalysisRecordORM(Base):
    """Persistent record of a calibrated Sentinel-1 RTC backscatter analysis."""

    __tablename__ = "sar_analysis_records"

    sar_analysis_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    scene_id: Mapped[str] = mapped_column(String(128), index=True)
    collection: Mapped[str] = mapped_column(String(64))
    acquisition_date: Mapped[str] = mapped_column(String(32), index=True)
    orbit_direction: Mapped[str | None] = mapped_column(String(32), nullable=True)
    aoi_hash: Mapped[str] = mapped_column(String(64), index=True)
    aoi_geojson_json: Mapped[str] = mapped_column(Text)
    crs: Mapped[str] = mapped_column(String(64))
    valid_area_km2: Mapped[float] = mapped_column(Float)
    payload_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )


class MultimodalFusionRecordORM(Base):
    """Persistent record of a spatially aligned Sentinel-2 + Sentinel-1 evidence fusion."""

    __tablename__ = "multimodal_fusion_records"

    fusion_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    optical_scene_id: Mapped[str] = mapped_column(String(128), index=True)
    sar_scene_id: Mapped[str] = mapped_column(String(128), index=True)
    optical_date: Mapped[str] = mapped_column(String(32))
    sar_date: Mapped[str] = mapped_column(String(32))
    temporal_gap_days: Mapped[int] = mapped_column(Integer)
    aoi_hash: Mapped[str] = mapped_column(String(64), index=True)
    aoi_geojson_json: Mapped[str] = mapped_column(Text)
    crs: Mapped[str] = mapped_column(String(64))
    joint_valid_area_km2: Mapped[float] = mapped_column(Float)
    payload_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )


class ConversationMessageORM(Base):
    """Persistent conversational turns for multi-turn geospatial follow-up resolution."""

    __tablename__ = "conversation_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )


class AsyncJobORM(Base):
    """Persistent asynchronous analysis job tracking progress, cancellation, and timeouts."""

    __tablename__ = "async_jobs"

    job_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    job_type: Mapped[str] = mapped_column(String(32), index=True)
    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)
    progress_pct: Mapped[int] = mapped_column(Integer, default=0)
    stage_message: Mapped[str] = mapped_column(String(256), default="Queued")
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)

    request_payload_json: Mapped[str] = mapped_column(Text)
    result_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    result_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_user_id: Mapped[str | None] = mapped_column(
        String(32), nullable=True, index=True
    )
    idempotency_key: Mapped[str | None] = mapped_column(
        String(64), nullable=True, index=True
    )
    retry_count: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class UserORM(Base):
    """Registered SatQuery AI user account (Argon2id password hash)."""

    __tablename__ = "users"

    user_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(256))
    preferences_json: Mapped[str] = mapped_column(Text, default="{}")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )


class UserSessionORM(Base):
    """Server-side opaque session token (SHA-256 hashed) + CSRF token."""

    __tablename__ = "user_sessions"

    session_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )


class SavedRegionORM(Base):
    """User-owned saved geographical region for monitoring & quick reopening."""

    __tablename__ = "saved_regions"

    region_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    name: Mapped[str] = mapped_column(String(120))
    objective: Mapped[str] = mapped_column(String(32), default="vegetation")
    aoi_geojson_json: Mapped[str] = mapped_column(Text)
    area_km2: Mapped[float] = mapped_column(Float)
    centroid_json: Mapped[str] = mapped_column(String(64))
    notes: Mapped[str] = mapped_column(Text, default="")
    monitoring_paused: Mapped[bool] = mapped_column(Boolean, default=False)
    last_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_scene_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )


class ReportShareTokenORM(Base):
    """Revocable, expiring read-only share token for an analytical report."""

    __tablename__ = "report_share_tokens"

    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    analysis_id: Mapped[str] = mapped_column(String(32), index=True)
    owner_user_id: Mapped[str] = mapped_column(String(32), index=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
