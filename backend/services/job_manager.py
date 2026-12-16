"""Persistent asynchronous background job manager with progress, cancellation, and timeout."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache
import json
import logging
import threading
import time
import uuid

from backend.core.config import Settings, get_settings
from backend.db.database import db_session
from backend.db.models import AsyncJobORM
from backend.schemas.analysis import AnalysisRunRequest
from backend.schemas.intelligence import SpectralIndexRequest, TemporalCompareRequest
from backend.schemas.jobs import AnalysisJobRecord, AnalysisJobRequest
from backend.services.aoi_validation import validate_aoi_geometry
from backend.services.inference_service import get_inference_service
from backend.services.raster_preprocessing import (
    LiveAcquisitionError,
    PreprocessingCompatibilityError,
)
from backend.services.repository import (
    get_job_record,
    list_job_records,
    recover_interrupted_jobs,
    update_job_fields,
    upsert_job_record,
)
from backend.services.multimodal_fusion import MultimodalFusionService
from backend.services.sar_analysis import SARAnalysisService
from backend.services.sar_client import Sentinel1STACClient
from backend.schemas.multimodal import MultimodalFusionRequest, SARAnalysisRequest
from backend.services.spectral_indices import SpectralIndexService
from backend.services.stac_client import STACClient
from backend.services.temporal_change import TemporalChangeService

logger = logging.getLogger("satquery.jobs")


class JobCancelledError(RuntimeError):
    """Internal exception raised when a user cancels an in-flight job."""


class JobManager:
    """SQLAlchemy-backed async job queue running long-running raster jobs in worker threads."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._executor = ThreadPoolExecutor(
            max_workers=self.settings.job_max_workers,
            thread_name_prefix="satquery-job",
        )
        self._cancel_events: dict[str, threading.Event] = {}
        self._lock = threading.Lock()
        recovered = recover_interrupted_jobs()
        if recovered:
            logger.warning(
                "Recovered %d interrupted async job(s) from prior backend process",
                recovered,
            )

    def list_jobs(
        self, limit: int = 25, viewer_user_id: str | None = None
    ) -> list[AnalysisJobRecord]:
        if viewer_user_id is None:
            return [r for r in list_job_records(limit=limit) if getattr(r, "owner_user_id", None) is None]
        with db_session() as s:
            rows = (
                s.query(AsyncJobORM)
                .filter(
                    (AsyncJobORM.owner_user_id.is_(None))
                    | (AsyncJobORM.owner_user_id == viewer_user_id)
                )
                .order_by(AsyncJobORM.created_at.desc())
                .limit(limit)
                .all()
            )
            return [get_job_record(r.job_id) for r in rows if get_job_record(r.job_id) is not None]

    def get_job(
        self, job_id: str, viewer_user_id: str | None = None
    ) -> AnalysisJobRecord | None:
        with db_session() as s:
            row = s.get(AsyncJobORM, job_id)
            if row is None:
                return None
            if row.owner_user_id is not None and row.owner_user_id != viewer_user_id:
                raise PermissionError("You do not have permission to access this job.")
        return get_job_record(job_id)

    def cancel_job(
        self, job_id: str, viewer_user_id: str | None = None
    ) -> AnalysisJobRecord | None:
        existing = self.get_job(job_id, viewer_user_id=viewer_user_id)
        if existing is None:
            return None
        with self._lock:
            ev = self._cancel_events.get(job_id)
            if ev is not None:
                ev.set()
        if existing.status in ("completed", "failed", "cancelled", "timed_out"):
            return existing
        return update_job_fields(
            job_id,
            cancel_requested=True,
            status="cancelled",
            stage_message="Cancelled by user",
            finished_at=datetime.now(timezone.utc),
        )

    def retry_job(
        self,
        job_id: str,
        stac_client: STACClient,
        viewer_user_id: str | None = None,
    ) -> AnalysisJobRecord | None:
        with db_session() as s:
            row = s.get(AsyncJobORM, job_id)
            if row is None:
                return None
            if row.owner_user_id is not None and row.owner_user_id != viewer_user_id:
                raise PermissionError("You do not have permission to retry this job.")
            if row.status not in ("failed", "cancelled", "timed_out"):
                raise ValueError(f"Only failed/cancelled/timed_out jobs can be retried (status={row.status}).")
            if (row.retry_count or 0) >= 3:
                raise ValueError("Maximum retry limit (3) reached for this job.")
            payload_json = row.request_payload_json
            owner_id = row.owner_user_id
            new_retries = (row.retry_count or 0) + 1
            row.status = "queued"
            row.progress_pct = 0
            row.stage_message = f"Queued for retry #{new_retries}"
            row.cancel_requested = False
            row.error_code = None
            row.error_message = None
            row.finished_at = None
            row.retry_count = new_retries

        req = AnalysisJobRequest.model_validate_json(payload_json)
        cancel_event = threading.Event()
        with self._lock:
            self._cancel_events[job_id] = cancel_event
        self._executor.submit(self._execute_job, job_id, req, cancel_event)
        return self.get_job(job_id, viewer_user_id=owner_id)

    def submit_job(
        self,
        request: AnalysisJobRequest,
        stac_client: STACClient,
        *,
        owner_user_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> AnalysisJobRecord:
        """Validate AOI, check compatibility, persist queued job, and dispatch asynchronously."""
        if idempotency_key:
            with db_session() as s:
                dup = (
                    s.query(AsyncJobORM)
                    .filter(
                        AsyncJobORM.idempotency_key == idempotency_key,
                        AsyncJobORM.owner_user_id == owner_user_id,
                    )
                    .first()
                )
                if dup is not None:
                    existing = get_job_record(dup.job_id)
                    if existing is not None:
                        return existing
        validate_aoi_geometry(
            request.aoi,
            min_area_km2=self.settings.aoi_min_area_km2,
            max_area_km2=self.settings.inference_max_area_km2,
            max_vertices=self.settings.aoi_max_vertices,
        )

        # Fail fast on incompatible L2A scenes for segmentation / temporal comparison
        if request.job_type in ("segmentation", "temporal_compare"):
            scene = stac_client.get_scene(request.collection, request.scene_id)
            if not scene.compatibility.ready_for_real_inference:
                job_id = f"job_{uuid.uuid4().hex[:12]}"
                now = datetime.now(timezone.utc)
                row = AsyncJobORM(
                    job_id=job_id,
                    job_type=request.job_type,
                    status="blocked_incompatible",
                    progress_pct=0,
                    stage_message="Rejected: incompatible spectral bands",
                    request_payload_json=request.model_dump_json(),
                    error_code="INCOMPATIBLE_SCENE",
                    error_message=" | ".join(scene.compatibility.blockers),
                    created_at=now,
                    finished_at=now,
                    owner_user_id=owner_user_id,
                    idempotency_key=idempotency_key,
                )
                rec = upsert_job_record(row)
                return rec.model_copy(update={"blockers": list(scene.compatibility.blockers)})

        job_id = f"job_{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc)
        row = AsyncJobORM(
            job_id=job_id,
            job_type=request.job_type,
            status="queued",
            progress_pct=0,
            stage_message="Queued for background execution",
            request_payload_json=request.model_dump_json(),
            created_at=now,
            owner_user_id=owner_user_id,
            idempotency_key=idempotency_key,
        )
        record = upsert_job_record(row)

        cancel_event = threading.Event()
        with self._lock:
            self._cancel_events[job_id] = cancel_event

        self._executor.submit(self._execute_job, job_id, request, cancel_event)
        return record

    def _execute_job(
        self,
        job_id: str,
        request: AnalysisJobRequest,
        cancel_event: threading.Event,
    ) -> None:
        t0 = time.monotonic()
        timeout_sec = self.settings.job_timeout_seconds

        def _check_guards(pct: int, msg: str) -> None:
            if cancel_event.is_set():
                raise JobCancelledError("Job cancelled by user.")
            if (time.monotonic() - t0) > timeout_sec:
                raise TimeoutError(
                    f"Job exceeded configured timeout ({timeout_sec:.0f}s)."
                )
            update_job_fields(job_id, progress_pct=pct, stage_message=msg)

        try:
            if cancel_event.is_set():
                raise JobCancelledError("Job cancelled before start.")

            update_job_fields(
                job_id,
                status="running",
                progress_pct=5,
                stage_message="Starting background geospatial task",
                started_at=datetime.now(timezone.utc),
            )

            stac = STACClient(settings=self.settings)
            inf = get_inference_service()

            if request.job_type == "segmentation":
                res = inf.run_live_l1c_analysis(
                    AnalysisRunRequest(
                        scene_id=request.scene_id,
                        collection=request.collection,
                        aoi=request.aoi,
                        force_recompute=request.force_recompute,
                    ),
                    stac,
                    progress_callback=_check_guards,
                )
                result_id = res.analysis_id
                result_payload = res.model_dump()
            elif request.job_type == "spectral_index":
                if not request.index_type:
                    raise ValueError("index_type (NDVI, NDWI, or NDBI) is required.")
                svc = SpectralIndexService(settings=self.settings)
                res = svc.compute_index(
                    SpectralIndexRequest(
                        index_type=request.index_type,
                        scene_id=request.scene_id,
                        collection=request.collection,
                        aoi=request.aoi,
                        force_recompute=request.force_recompute,
                    ),
                    stac,
                    progress_callback=_check_guards,
                )
                result_id = res.index_id
                result_payload = res.model_dump()
            elif request.job_type == "temporal_compare":
                if not request.after_scene_id:
                    raise ValueError("after_scene_id is required for temporal comparison.")
                tsvc = TemporalChangeService(inf, settings=self.settings)
                res = tsvc.compare_dates(
                    TemporalCompareRequest(
                        before_scene_id=request.scene_id,
                        after_scene_id=request.after_scene_id,
                        collection=request.collection,
                        aoi=request.aoi,
                        force_recompute=request.force_recompute,
                    ),
                    stac,
                    progress_callback=_check_guards,
                )
                result_id = res.comparison_id
                result_payload = res.model_dump()
            elif request.job_type == "sar_analysis":
                sar_client = Sentinel1STACClient(settings=self.settings)
                sar_svc = SARAnalysisService(settings=self.settings)
                res = sar_svc.run_sar_analysis(
                    SARAnalysisRequest(
                        scene_id=request.scene_id,
                        collection=request.collection or "sentinel-1-rtc",
                        aoi=request.aoi,
                        force_recompute=request.force_recompute,
                    ),
                    sar_client,
                    progress_callback=_check_guards,
                )
                result_id = res.sar_analysis_id
                result_payload = res.model_dump()
            elif request.job_type == "multimodal_fusion":
                if not request.sar_scene_id:
                    raise ValueError("sar_scene_id is required for multimodal_fusion jobs.")
                sar_client = Sentinel1STACClient(settings=self.settings)
                sar_svc = SARAnalysisService(settings=self.settings)
                fsvc = MultimodalFusionService(inf, sar_svc, settings=self.settings)
                res = fsvc.run_optical_sar_fusion(
                    MultimodalFusionRequest(
                        optical_scene_id=request.scene_id,
                        optical_collection=request.collection or "sentinel-2-l1c",
                        sar_scene_id=request.sar_scene_id,
                        sar_collection=request.sar_collection or "sentinel-1-rtc",
                        aoi=request.aoi,
                        force_recompute=request.force_recompute,
                    ),
                    stac,
                    sar_client,
                    progress_callback=_check_guards,
                )
                result_id = res.fusion_id
                result_payload = res.model_dump()
            else:
                raise ValueError(f"Unsupported job_type: {request.job_type}")

            if cancel_event.is_set():
                raise JobCancelledError("Job cancelled during finalization.")

            update_job_fields(
                job_id,
                status="completed",
                progress_pct=100,
                stage_message="Completed",
                result_id=result_id,
                result_json=json.dumps(result_payload),
                finished_at=datetime.now(timezone.utc),
            )
        except JobCancelledError:
            update_job_fields(
                job_id,
                status="cancelled",
                stage_message="Cancelled by user",
                finished_at=datetime.now(timezone.utc),
            )
        except TimeoutError as exc:
            update_job_fields(
                job_id,
                status="timed_out",
                stage_message="Timed out",
                error_code="JOB_TIMEOUT",
                error_message=str(exc),
                finished_at=datetime.now(timezone.utc),
            )
        except (PreprocessingCompatibilityError, ValueError) as exc:
            update_job_fields(
                job_id,
                status="failed",
                stage_message="Validation / compatibility failure",
                error_code="INCOMPATIBLE_OR_INVALID",
                error_message=str(exc),
                finished_at=datetime.now(timezone.utc),
            )
        except LiveAcquisitionError as exc:
            update_job_fields(
                job_id,
                status="failed",
                stage_message="Satellite raster acquisition failed",
                error_code="RASTER_ACQUISITION_ERROR",
                error_message=str(exc),
                finished_at=datetime.now(timezone.utc),
            )
        except Exception as exc:  # pragma: no cover
            logger.exception("Unhandled error in async job %s", job_id)
            update_job_fields(
                job_id,
                status="failed",
                stage_message="Unexpected processing error",
                error_code="INTERNAL_ERROR",
                error_message=str(exc),
                finished_at=datetime.now(timezone.utc),
            )
        finally:
            with self._lock:
                self._cancel_events.pop(job_id, None)


@lru_cache(maxsize=1)
def get_job_manager() -> JobManager:
    return JobManager()
