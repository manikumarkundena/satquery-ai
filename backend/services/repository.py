"""SQLAlchemy persistence repository for analyses, spectral indices, temporal comparisons, and jobs."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from typing import Any

from sqlalchemy import desc, or_, select

from backend.db.database import db_session
from backend.db.models import (
    AnalysisRecordORM,
    AsyncJobORM,
    ConversationMessageORM,
    MultimodalFusionRecordORM,
    SARAnalysisRecordORM,
    SpectralIndexRecordORM,
    TemporalComparisonORM,
)
from backend.schemas.analysis import (
    AnalysisHistoryItem,
    AnalysisRunResponse,
    ClassAreaStat,
    TensorDiagnostics,
)
from backend.schemas.aoi import AOIMetrics
from backend.schemas.intelligence import (
    ClassDeltaStat,
    ConversationTurn,
    SpectralIndexCategory,
    SpectralIndexResponse,
    TemporalCompareResponse,
    TransitionEntry,
)
from backend.schemas.jobs import AnalysisJobRecord
from backend.schemas.multimodal import (
    MultimodalFusionResponse,
    SARAnalysisResponse,
)


def compute_aoi_hash(aoi_geojson: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 fingerprint for a normalized GeoJSON AOI."""
    def _round_coords(obj: Any) -> Any:
        if isinstance(obj, float):
            return round(obj, 5)
        if isinstance(obj, list):
            return [_round_coords(v) for v in obj]
        if isinstance(obj, dict):
            return {k: _round_coords(v) for k, v in sorted(obj.items())}
        return obj

    canonical = json.dumps(_round_coords(aoi_geojson), separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


def _orm_to_analysis_response(
    row: AnalysisRecordORM, *, reused: bool = False
) -> AnalysisRunResponse:
    artifacts = json.loads(row.artifacts_json)
    return AnalysisRunResponse(
        analysis_id=row.analysis_id,
        status=row.status,
        reused_from_cache=reused,
        created_at=row.created_at.isoformat() if row.created_at else None,
        scene_id=row.scene_id,
        collection=row.collection,
        acquisition_date=row.acquisition_date,
        processing_level=row.processing_level,
        processing_baseline=row.processing_baseline,
        model_run_name=row.model_run_name,
        checkpoint_path=row.checkpoint_path,
        checkpoint_sha256=row.checkpoint_sha256,
        preprocessing_config=json.loads(row.preprocessing_config_json),
        aoi_geojson=json.loads(row.aoi_geojson_json),
        crs=row.crs,
        pixel_resolution_m=row.pixel_resolution_m,
        raster_shape=json.loads(row.raster_shape_json),
        aoi_metrics=AOIMetrics(**json.loads(row.aoi_metrics_json)),
        valid_pixels=row.valid_pixels,
        ignored_pixels=row.ignored_pixels,
        cloud_masked_pixels=row.cloud_masked_pixels,
        valid_area_km2=row.valid_area_km2,
        ignored_area_km2=row.ignored_area_km2,
        overlay_url=artifacts["overlay_url"],
        overlay_coordinates_wgs84=artifacts["overlay_coordinates_wgs84"],
        geotiff_download_url=artifacts["geotiff_download_url"],
        class_statistics=[ClassAreaStat(**c) for c in json.loads(row.class_statistics_json)],
        quality_warnings=json.loads(row.quality_warnings_json),
        tensor_diagnostics=TensorDiagnostics(**json.loads(row.tensor_diagnostics_json)),
    )


def save_analysis_record(
    result: AnalysisRunResponse,
    aoi_geojson: dict[str, Any],
    owner_user_id: str | None = None,
    anon_session_hash: str | None = None,
) -> AnalysisRunResponse:
    """Persist a completed segmentation analysis record."""
    aoi_hash = compute_aoi_hash(aoi_geojson)
    now = datetime.now(timezone.utc)
    row = AnalysisRecordORM(
        analysis_id=result.analysis_id,
        status=result.status,
        aoi_hash=aoi_hash,
        aoi_geojson_json=json.dumps(aoi_geojson),
        aoi_metrics_json=result.aoi_metrics.model_dump_json(),
        scene_id=result.scene_id,
        acquisition_date=result.acquisition_date,
        collection=result.collection,
        processing_level=result.processing_level,
        processing_baseline=result.processing_baseline,
        model_run_name=result.model_run_name,
        checkpoint_path=result.checkpoint_path,
        checkpoint_sha256=result.checkpoint_sha256,
        preprocessing_config_json=json.dumps(result.preprocessing_config),
        crs=result.crs,
        pixel_resolution_m=result.pixel_resolution_m,
        raster_shape_json=json.dumps(result.raster_shape),
        valid_pixels=result.valid_pixels,
        ignored_pixels=result.ignored_pixels,
        cloud_masked_pixels=result.cloud_masked_pixels,
        valid_area_km2=result.valid_area_km2,
        ignored_area_km2=result.ignored_area_km2,
        class_statistics_json=json.dumps([c.model_dump() for c in result.class_statistics]),
        artifacts_json=json.dumps(
            {
                "overlay_url": result.overlay_url,
                "overlay_coordinates_wgs84": result.overlay_coordinates_wgs84,
                "geotiff_download_url": result.geotiff_download_url,
            }
        ),
        timings_json=json.dumps(
            {
                "acquisition_time_sec": result.tensor_diagnostics.acquisition_time_sec,
                "inference_time_ms": result.tensor_diagnostics.inference_time_ms,
                "total_time_sec": result.tensor_diagnostics.total_time_sec,
            }
        ),
        quality_warnings_json=json.dumps(result.quality_warnings),
        tensor_diagnostics_json=result.tensor_diagnostics.model_dump_json(),
        created_at=now,
        owner_user_id=owner_user_id,
        anon_session_hash=anon_session_hash,
    )
    with db_session() as session:
        session.merge(row)
    return result.model_copy(update={"created_at": now.isoformat(), "aoi_geojson": aoi_geojson})


def check_analysis_access(
    analysis_id: str, viewer_user_id: str | None = None
) -> None:
    """Enforce ownership on private analysis records while allowing public/anonymous ones."""
    with db_session() as session:
        row = session.get(AnalysisRecordORM, analysis_id)
        if row is not None and row.owner_user_id is not None:
            if row.owner_user_id != viewer_user_id:
                raise PermissionError("You do not have permission to access this analysis.")


def get_analysis_record(
    analysis_id: str, viewer_user_id: str | None = None
) -> AnalysisRunResponse | None:
    with db_session() as session:
        row = session.get(AnalysisRecordORM, analysis_id)
        if row is None:
            return None
        if row.owner_user_id is not None and row.owner_user_id != viewer_user_id:
            raise PermissionError("You do not have permission to access this analysis.")
        return _orm_to_analysis_response(row, reused=False)


def claim_anonymous_analyses(
    analysis_ids: list[str], user_id: str, anon_session_hash: str | None = None
) -> int:
    """Transfer eligible anonymous analyses created by the same anonymous session."""
    clean_ids = [aid.strip() for aid in analysis_ids if aid and aid.strip()][:50]
    if not clean_ids or not anon_session_hash:
        return 0
    with db_session() as session:
        rows = (
            session.query(AnalysisRecordORM)
            .filter(
                AnalysisRecordORM.analysis_id.in_(clean_ids),
                AnalysisRecordORM.owner_user_id.is_(None),
                AnalysisRecordORM.anon_session_hash == anon_session_hash,
            )
            .all()
        )
        for row in rows:
            row.owner_user_id = user_id
            row.anon_session_hash = None
        return len(rows)


def find_matching_analysis(
    scene_id: str, aoi_geojson: dict[str, Any]
) -> AnalysisRunResponse | None:
    """Look up an existing persisted analysis matching exact scene_id + AOI hash."""
    aoi_hash = compute_aoi_hash(aoi_geojson)
    with db_session() as session:
        stmt = (
            select(AnalysisRecordORM)
            .where(
                AnalysisRecordORM.scene_id == scene_id,
                AnalysisRecordORM.aoi_hash == aoi_hash,
                AnalysisRecordORM.status == "completed",
            )
            .order_by(desc(AnalysisRecordORM.created_at))
            .limit(1)
        )
        row = session.execute(stmt).scalar_one_or_none()
        if row is None:
            return None
        return _orm_to_analysis_response(row, reused=True)


def list_analysis_history(
    limit: int = 25, viewer_user_id: str | None = None
) -> list[AnalysisHistoryItem]:
    with db_session() as session:
        if viewer_user_id:
            visibility_filter = or_(
                AnalysisRecordORM.owner_user_id.is_(None),
                AnalysisRecordORM.owner_user_id == viewer_user_id,
            )
        else:
            visibility_filter = AnalysisRecordORM.owner_user_id.is_(None)
        stmt = (
            select(AnalysisRecordORM)
            .where(visibility_filter)
            .order_by(desc(AnalysisRecordORM.created_at))
            .limit(limit)
        )
        rows = session.execute(stmt).scalars().all()
        items: list[AnalysisHistoryItem] = []
        for row in rows:
            stats = json.loads(row.class_statistics_json)
            warnings = json.loads(row.quality_warnings_json)
            dom = max(stats, key=lambda s: s.get("pixels", 0)) if stats else None
            items.append(
                AnalysisHistoryItem(
                    analysis_id=row.analysis_id,
                    status=row.status,
                    scene_id=row.scene_id,
                    collection=row.collection,
                    acquisition_date=row.acquisition_date,
                    processing_baseline=row.processing_baseline,
                    crs=row.crs,
                    valid_area_km2=row.valid_area_km2,
                    cloud_masked_pixels=row.cloud_masked_pixels,
                    dominant_class=dom["class_name"] if dom else None,
                    dominant_class_pct=dom["percentage_valid"] if dom else None,
                    created_at=row.created_at.isoformat() if row.created_at else "",
                    quality_warning_count=len(warnings),
                )
            )
        return items


# ---------------------------------------------------------------------------
# Spectral Index Persistence
# ---------------------------------------------------------------------------


def _orm_to_spectral_response(
    row: SpectralIndexRecordORM, *, reused: bool = False
) -> SpectralIndexResponse:
    stats = json.loads(row.stats_json)
    return SpectralIndexResponse(
        index_id=row.index_id,
        index_type=row.index_type,  # type: ignore[arg-type]
        reused_from_cache=reused,
        created_at=row.created_at.isoformat() if row.created_at else None,
        scene_id=row.scene_id,
        collection=row.collection,
        acquisition_date=row.acquisition_date,
        crs=row.crs,
        pixel_resolution_m=stats.get("pixel_resolution_m", 10.0),
        valid_pixels=row.valid_pixels,
        cloud_masked_pixels=row.cloud_masked_pixels,
        valid_area_km2=row.valid_area_km2,
        formula=row.formula,
        bands_used=stats.get("bands_used", []),
        mean=stats["mean"],
        median=stats["median"],
        std=stats["std"],
        p10=stats["p10"],
        p90=stats["p90"],
        min_value=stats["min_value"],
        max_value=stats["max_value"],
        category_breakdown=[
            SpectralIndexCategory(**c)
            for c in json.loads(row.category_breakdown_json)
        ],
        overlay_url=row.overlay_url,
        overlay_coordinates_wgs84=json.loads(row.overlay_coordinates_json),
        interpretation_disclaimer=stats.get(
            "interpretation_disclaimer",
            "Spectral index derived from Sentinel-2 reflectance; indicator only, not definitive ground truth.",
        ),
        warnings=json.loads(row.warnings_json),
    )


def save_spectral_index_record(
    result: SpectralIndexResponse, aoi_geojson: dict[str, Any]
) -> SpectralIndexResponse:
    now = datetime.now(timezone.utc)
    row = SpectralIndexRecordORM(
        index_id=result.index_id,
        index_type=result.index_type,
        scene_id=result.scene_id,
        collection=result.collection,
        acquisition_date=result.acquisition_date,
        aoi_hash=compute_aoi_hash(aoi_geojson),
        aoi_geojson_json=json.dumps(aoi_geojson),
        crs=result.crs,
        valid_pixels=result.valid_pixels,
        cloud_masked_pixels=result.cloud_masked_pixels,
        valid_area_km2=result.valid_area_km2,
        formula=result.formula,
        stats_json=json.dumps(
            {
                "pixel_resolution_m": result.pixel_resolution_m,
                "bands_used": result.bands_used,
                "mean": result.mean,
                "median": result.median,
                "std": result.std,
                "p10": result.p10,
                "p90": result.p90,
                "min_value": result.min_value,
                "max_value": result.max_value,
                "interpretation_disclaimer": result.interpretation_disclaimer,
            }
        ),
        category_breakdown_json=json.dumps(
            [c.model_dump() for c in result.category_breakdown]
        ),
        overlay_url=result.overlay_url,
        overlay_coordinates_json=json.dumps(result.overlay_coordinates_wgs84),
        warnings_json=json.dumps(result.warnings),
        created_at=now,
    )
    with db_session() as session:
        session.merge(row)
    return result.model_copy(update={"created_at": now.isoformat()})


def find_matching_spectral_index(
    index_type: str, scene_id: str, aoi_geojson: dict[str, Any]
) -> SpectralIndexResponse | None:
    aoi_hash = compute_aoi_hash(aoi_geojson)
    with db_session() as session:
        stmt = (
            select(SpectralIndexRecordORM)
            .where(
                SpectralIndexRecordORM.index_type == index_type,
                SpectralIndexRecordORM.scene_id == scene_id,
                SpectralIndexRecordORM.aoi_hash == aoi_hash,
            )
            .order_by(desc(SpectralIndexRecordORM.created_at))
            .limit(1)
        )
        row = session.execute(stmt).scalar_one_or_none()
        if row is None:
            return None
        return _orm_to_spectral_response(row, reused=True)


# ---------------------------------------------------------------------------
# Temporal Comparison Persistence
# ---------------------------------------------------------------------------


def _orm_to_temporal_response(
    row: TemporalComparisonORM, *, reused: bool = False
) -> TemporalCompareResponse:
    artifacts = json.loads(row.artifacts_json)
    return TemporalCompareResponse(
        comparison_id=row.comparison_id,
        reused_from_cache=reused,
        created_at=row.created_at.isoformat() if row.created_at else None,
        before_analysis_id=row.before_analysis_id,
        after_analysis_id=row.after_analysis_id,
        before_scene_id=row.before_scene_id,
        after_scene_id=row.after_scene_id,
        before_date=row.before_date,
        after_date=row.after_date,
        days_apart=artifacts.get("days_apart", 0),
        common_crs=row.common_crs,
        common_grid_shape=json.loads(row.common_grid_shape_json),
        intersection_valid_pixels=row.intersection_valid_pixels,
        intersection_valid_area_km2=row.intersection_valid_area_km2,
        excluded_pixels=row.excluded_pixels,
        changed_pixels=row.changed_pixels,
        changed_area_km2=row.changed_area_km2,
        changed_percentage=row.changed_percentage,
        vegetation_to_builtup_area_km2=artifacts.get("vegetation_to_builtup_area_km2", 0.0),
        vegetation_to_builtup_pct=artifacts.get("vegetation_to_builtup_pct", 0.0),
        class_deltas=[ClassDeltaStat(**d) for d in json.loads(row.class_deltas_json)],
        transition_matrix=json.loads(row.transition_matrix_json),
        class_names=artifacts.get("class_names", []),
        top_transitions=[
            TransitionEntry(**t) for t in json.loads(row.top_transitions_json)
        ],
        before_overlay_url=artifacts["before_overlay_url"],
        after_overlay_url=artifacts["after_overlay_url"],
        change_overlay_url=artifacts["change_overlay_url"],
        veg_to_urban_overlay_url=artifacts["veg_to_urban_overlay_url"],
        corroborated_overlay_url=artifacts.get("corroborated_overlay_url"),
        overlay_coordinates_wgs84=artifacts["overlay_coordinates_wgs84"],
        **(json.loads(row.corroboration_json) if row.corroboration_json else {}),
        scientific_disclaimer=artifacts.get(
            "scientific_disclaimer",
            "Predicted land-cover differences reflect model classifications and may include seasonal phenology, illumination, or classification uncertainty; they are not confirmed real-world change.",
        ),
        warnings=json.loads(row.warnings_json),
    )


def save_temporal_comparison(
    result: TemporalCompareResponse, aoi_geojson: dict[str, Any]
) -> TemporalCompareResponse:
    now = datetime.now(timezone.utc)
    corrob_payload = {
        "confidence_threshold": result.confidence_threshold,
        "confidence_calibrated": result.confidence_calibrated,
        "high_confidence_changed_area_km2": result.high_confidence_changed_area_km2,
        "high_confidence_changed_pct": result.high_confidence_changed_pct,
        "low_confidence_changed_area_km2": result.low_confidence_changed_area_km2,
        "low_confidence_changed_pct": result.low_confidence_changed_pct,
        "corroborated_change_area_km2": result.corroborated_change_area_km2,
        "corroborated_change_pct": result.corroborated_change_pct,
        "corroborated_veg_to_urban_area_km2": result.corroborated_veg_to_urban_area_km2,
        "corroborated_veg_to_urban_pct": result.corroborated_veg_to_urban_pct,
        "mean_delta_ndvi_changed": result.mean_delta_ndvi_changed,
        "mean_delta_ndwi_changed": result.mean_delta_ndwi_changed,
        "mean_delta_ndbi_changed": result.mean_delta_ndbi_changed,
        "seasonal_compatibility": result.seasonal_compatibility,
        "verified_real_world_change_status": result.verified_real_world_change_status,
    }
    row = TemporalComparisonORM(
        comparison_id=result.comparison_id,
        aoi_hash=compute_aoi_hash(aoi_geojson),
        aoi_geojson_json=json.dumps(aoi_geojson),
        before_analysis_id=result.before_analysis_id,
        after_analysis_id=result.after_analysis_id,
        before_scene_id=result.before_scene_id,
        after_scene_id=result.after_scene_id,
        before_date=result.before_date,
        after_date=result.after_date,
        common_crs=result.common_crs,
        common_grid_shape_json=json.dumps(result.common_grid_shape),
        intersection_valid_pixels=result.intersection_valid_pixels,
        intersection_valid_area_km2=result.intersection_valid_area_km2,
        excluded_pixels=result.excluded_pixels,
        changed_pixels=result.changed_pixels,
        changed_area_km2=result.changed_area_km2,
        changed_percentage=result.changed_percentage,
        class_deltas_json=json.dumps([d.model_dump() for d in result.class_deltas]),
        transition_matrix_json=json.dumps(result.transition_matrix),
        top_transitions_json=json.dumps([t.model_dump() for t in result.top_transitions]),
        artifacts_json=json.dumps(
            {
                "days_apart": result.days_apart,
                "vegetation_to_builtup_area_km2": result.vegetation_to_builtup_area_km2,
                "vegetation_to_builtup_pct": result.vegetation_to_builtup_pct,
                "class_names": result.class_names,
                "before_overlay_url": result.before_overlay_url,
                "after_overlay_url": result.after_overlay_url,
                "change_overlay_url": result.change_overlay_url,
                "veg_to_urban_overlay_url": result.veg_to_urban_overlay_url,
                "corroborated_overlay_url": result.corroborated_overlay_url,
                "overlay_coordinates_wgs84": result.overlay_coordinates_wgs84,
                "scientific_disclaimer": result.scientific_disclaimer,
            }
        ),
        warnings_json=json.dumps(result.warnings),
        corroboration_json=json.dumps(corrob_payload),
        created_at=now,
    )
    with db_session() as session:
        session.merge(row)
    return result.model_copy(update={"created_at": now.isoformat()})


def find_matching_temporal_comparison(
    before_scene_id: str, after_scene_id: str, aoi_geojson: dict[str, Any]
) -> TemporalCompareResponse | None:
    aoi_hash = compute_aoi_hash(aoi_geojson)
    with db_session() as session:
        stmt = (
            select(TemporalComparisonORM)
            .where(
                TemporalComparisonORM.before_scene_id == before_scene_id,
                TemporalComparisonORM.after_scene_id == after_scene_id,
                TemporalComparisonORM.aoi_hash == aoi_hash,
            )
            .order_by(desc(TemporalComparisonORM.created_at))
            .limit(1)
        )
        row = session.execute(stmt).scalar_one_or_none()
        if row is None:
            return None
        return _orm_to_temporal_response(row, reused=True)


# ---------------------------------------------------------------------------
# Async Job Persistence
# ---------------------------------------------------------------------------


def _orm_to_job_record(row: AsyncJobORM) -> AnalysisJobRecord:
    req = json.loads(row.request_payload_json)
    return AnalysisJobRecord(
        job_id=row.job_id,
        job_type=row.job_type,
        scene_id=str(req.get("scene_id", "")),
        collection=str(req.get("collection", "")),
        status=row.status,  # type: ignore[arg-type]
        progress_pct=int(row.progress_pct or 0),
        stage_message=row.stage_message or "Queued",
        cancel_requested=bool(row.cancel_requested),
        created_at=row.created_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
        result_id=row.result_id,
        result=json.loads(row.result_json) if row.result_json else None,
        message=row.error_message or row.stage_message,
        error_code=row.error_code,
    )


def upsert_job_record(orm_row: AsyncJobORM) -> AnalysisJobRecord:
    with db_session() as session:
        merged = session.merge(orm_row)
        session.flush()
        return _orm_to_job_record(merged)


def update_job_fields(job_id: str, **fields: Any) -> AnalysisJobRecord | None:
    with db_session() as session:
        row = session.get(AsyncJobORM, job_id)
        if row is None:
            return None
        for key, value in fields.items():
            setattr(row, key, value)
        session.add(row)
        session.flush()
        return _orm_to_job_record(row)


def get_job_record(job_id: str) -> AnalysisJobRecord | None:
    with db_session() as session:
        row = session.get(AsyncJobORM, job_id)
        return _orm_to_job_record(row) if row else None


def list_job_records(limit: int = 25) -> list[AnalysisJobRecord]:
    with db_session() as session:
        stmt = select(AsyncJobORM).order_by(desc(AsyncJobORM.created_at)).limit(limit)
        rows = session.execute(stmt).scalars().all()
        return [_orm_to_job_record(r) for r in rows]


def recover_interrupted_jobs() -> int:
    """Reconcile in-flight queued/running jobs left behind by a backend restart."""
    now = datetime.now(timezone.utc)
    recovered = 0
    with db_session() as session:
        stmt = select(AsyncJobORM).where(AsyncJobORM.status.in_(["queued", "running"]))
        rows = session.execute(stmt).scalars().all()
        for row in rows:
            row.status = "failed"
            row.error_code = "BACKEND_RESTART_INTERRUPTED"
            row.stage_message = "Interrupted by backend restart — resubmit to re-run"
            row.error_message = (
                "Backend process restarted while this job was in flight. "
                "Previous completed artifacts remain intact; resubmit this job to run again."
            )
            row.finished_at = now
            session.add(row)
            recovered += 1
    return recovered


# ---------------------------------------------------------------------------
# Sentinel-1 SAR & Multimodal Fusion Persistence
# ---------------------------------------------------------------------------


def save_sar_analysis(
    result: SARAnalysisResponse, aoi_geojson: dict[str, Any]
) -> SARAnalysisResponse:
    now = datetime.now(timezone.utc)
    row = SARAnalysisRecordORM(
        sar_analysis_id=result.sar_analysis_id,
        scene_id=result.scene_id,
        collection=result.collection,
        acquisition_date=result.acquisition_date,
        orbit_direction=result.orbit_direction,
        aoi_hash=compute_aoi_hash(aoi_geojson),
        aoi_geojson_json=json.dumps(aoi_geojson),
        crs=result.crs,
        valid_area_km2=result.valid_area_km2,
        payload_json=result.model_dump_json(),
        created_at=now,
    )
    with db_session() as session:
        session.merge(row)
    return result


def get_sar_analysis(sar_analysis_id: str) -> SARAnalysisResponse | None:
    with db_session() as session:
        row = session.get(SARAnalysisRecordORM, sar_analysis_id)
        if row is None:
            return None
        return SARAnalysisResponse.model_validate_json(row.payload_json)


def list_sar_history(limit: int = 20) -> list[dict[str, Any]]:
    with db_session() as session:
        stmt = (
            select(SARAnalysisRecordORM)
            .order_by(desc(SARAnalysisRecordORM.created_at))
            .limit(limit)
        )
        rows = session.execute(stmt).scalars().all()
        items = []
        for r in rows:
            p = json.loads(r.payload_json)
            items.append(
                {
                    "sar_analysis_id": r.sar_analysis_id,
                    "scene_id": r.scene_id,
                    "collection": r.collection,
                    "acquisition_date": r.acquisition_date,
                    "orbit_direction": r.orbit_direction,
                    "crs": r.crs,
                    "valid_area_km2": r.valid_area_km2,
                    "vv_mean_db": (p.get("vv_stats") or {}).get("mean_db"),
                    "vh_mean_db": (p.get("vh_stats") or {}).get("mean_db"),
                    "created_at": r.created_at.isoformat() if r.created_at else "",
                }
            )
        return items


def save_multimodal_fusion(
    result: MultimodalFusionResponse, aoi_geojson: dict[str, Any]
) -> MultimodalFusionResponse:
    now = datetime.now(timezone.utc)
    row = MultimodalFusionRecordORM(
        fusion_id=result.fusion_id,
        optical_scene_id=result.optical_scene_id,
        sar_scene_id=result.sar_scene_id,
        optical_date=result.optical_acquisition_date,
        sar_date=result.sar_acquisition_date,
        temporal_gap_days=result.temporal_gap_days,
        aoi_hash=compute_aoi_hash(aoi_geojson),
        aoi_geojson_json=json.dumps(aoi_geojson),
        crs=result.crs,
        joint_valid_area_km2=result.joint_valid_area_km2,
        payload_json=result.model_dump_json(),
        created_at=now,
    )
    with db_session() as session:
        session.merge(row)
    return result


def get_multimodal_fusion(fusion_id: str) -> MultimodalFusionResponse | None:
    with db_session() as session:
        row = session.get(MultimodalFusionRecordORM, fusion_id)
        if row is None:
            return None
        return MultimodalFusionResponse.model_validate_json(row.payload_json)


def list_multimodal_history(limit: int = 20) -> list[dict[str, Any]]:
    with db_session() as session:
        stmt = (
            select(MultimodalFusionRecordORM)
            .order_by(desc(MultimodalFusionRecordORM.created_at))
            .limit(limit)
        )
        rows = session.execute(stmt).scalars().all()
        return [
            {
                "fusion_id": r.fusion_id,
                "optical_scene_id": r.optical_scene_id,
                "sar_scene_id": r.sar_scene_id,
                "optical_date": r.optical_date,
                "sar_date": r.sar_date,
                "temporal_gap_days": r.temporal_gap_days,
                "crs": r.crs,
                "joint_valid_area_km2": r.joint_valid_area_km2,
                "created_at": r.created_at.isoformat() if r.created_at else "",
            }
            for r in rows
        ]


def get_temporal_comparison_record(comparison_id: str) -> TemporalCompareResponse | None:
    with db_session() as session:
        row = session.get(TemporalComparisonORM, comparison_id)
        if row is None:
            return None
        return _orm_to_temporal_response(row, reused=True)


# ---------------------------------------------------------------------------
# Multi-turn Conversation Persistence
# ---------------------------------------------------------------------------


def append_conversation_turn(
    conversation_id: str,
    role: str,
    content: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    with db_session() as session:
        session.add(
            ConversationMessageORM(
                conversation_id=conversation_id,
                role=role,
                content=content,
                metadata_json=json.dumps(metadata) if metadata else None,
                created_at=datetime.now(timezone.utc),
            )
        )


def get_conversation_turns(
    conversation_id: str, limit: int = 12
) -> list[ConversationTurn]:
    with db_session() as session:
        stmt = (
            select(ConversationMessageORM)
            .where(ConversationMessageORM.conversation_id == conversation_id)
            .order_by(desc(ConversationMessageORM.id))
            .limit(limit)
        )
        rows = list(reversed(session.execute(stmt).scalars().all()))
        turns: list[ConversationTurn] = []
        for r in rows:
            meta = json.loads(r.metadata_json) if r.metadata_json else {}
            turns.append(
                ConversationTurn(
                    role=r.role,  # type: ignore[arg-type]
                    content=r.content,
                    intent=meta.get("intent"),
                    scene_id=meta.get("scene_id"),
                    sar_scene_id=meta.get("sar_scene_id"),
                    analysis_id=meta.get("analysis_id"),
                    comparison_id=meta.get("comparison_id"),
                    fusion_id=meta.get("fusion_id"),
                )
            )
        return turns
