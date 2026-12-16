"""Asynchronous background geospatial job routes with progress tracking & cancellation."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status

from backend.api.routes_scenes import get_stac_client
from backend.db.models import UserORM, UserSessionORM
from backend.schemas.jobs import AnalysisJobRecord, AnalysisJobRequest
from backend.services.aoi_validation import AOIValidationError
from backend.services.auth_service import get_optional_user
from backend.services.job_manager import get_job_manager
from backend.services.stac_client import (
    STACClient,
    STACNetworkError,
    STACNotFoundError,
    STACProviderError,
)

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", response_model=list[AnalysisJobRecord])
def list_jobs(
    limit: int = Query(default=25, ge=1, le=100),
    auth: tuple[UserORM, UserSessionORM] | None = Depends(get_optional_user),
) -> list[AnalysisJobRecord]:
    viewer_id = auth[0].user_id if auth else None
    return get_job_manager().list_jobs(limit=limit, viewer_user_id=viewer_id)


@router.post("", response_model=AnalysisJobRecord, status_code=status.HTTP_202_ACCEPTED)
def create_analysis_job(
    request: AnalysisJobRequest,
    x_idempotency_key: str | None = Header(default=None),
    client: STACClient = Depends(get_stac_client),
    auth: tuple[UserORM, UserSessionORM] | None = Depends(get_optional_user),
) -> AnalysisJobRecord:
    """Submit a segmentation, spectral index, or temporal comparison job asynchronously."""
    owner_id = auth[0].user_id if auth else None
    try:
        return get_job_manager().submit_job(
            request,
            client,
            owner_user_id=owner_id,
            idempotency_key=x_idempotency_key,
        )
    except AOIValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INVALID_AOI", "message": str(exc)},
        ) from exc
    except STACNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "SCENE_NOT_FOUND", "message": str(exc)},
        ) from exc
    except (STACNetworkError, STACProviderError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "STAC_UPSTREAM_ERROR", "message": str(exc)},
        ) from exc


@router.get("/{job_id}", response_model=AnalysisJobRecord)
def get_job_status(
    job_id: str,
    auth: tuple[UserORM, UserSessionORM] | None = Depends(get_optional_user),
) -> AnalysisJobRecord:
    viewer_id = auth[0].user_id if auth else None
    try:
        record = get_job_manager().get_job(job_id, viewer_user_id=viewer_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return record


@router.post("/{job_id}/cancel", response_model=AnalysisJobRecord)
def cancel_job(
    job_id: str,
    auth: tuple[UserORM, UserSessionORM] | None = Depends(get_optional_user),
) -> AnalysisJobRecord:
    viewer_id = auth[0].user_id if auth else None
    try:
        record = get_job_manager().cancel_job(job_id, viewer_user_id=viewer_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return record


@router.post("/{job_id}/retry", response_model=AnalysisJobRecord)
def retry_job(
    job_id: str,
    client: STACClient = Depends(get_stac_client),
    auth: tuple[UserORM, UserSessionORM] | None = Depends(get_optional_user),
) -> AnalysisJobRecord:
    viewer_id = auth[0].user_id if auth else None
    try:
        record = get_job_manager().retry_job(job_id, client, viewer_user_id=viewer_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return record
