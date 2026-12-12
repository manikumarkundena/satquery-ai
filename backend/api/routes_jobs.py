"""Asynchronous background geospatial job routes with progress tracking & cancellation."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.api.routes_scenes import get_stac_client
from backend.schemas.jobs import AnalysisJobRecord, AnalysisJobRequest
from backend.services.aoi_validation import AOIValidationError
from backend.services.job_manager import get_job_manager
from backend.services.stac_client import (
    STACClient,
    STACNetworkError,
    STACNotFoundError,
    STACProviderError,
)

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", response_model=list[AnalysisJobRecord])
def list_jobs(limit: int = Query(default=25, ge=1, le=100)) -> list[AnalysisJobRecord]:
    return get_job_manager().list_jobs(limit=limit)


@router.post("", response_model=AnalysisJobRecord, status_code=status.HTTP_202_ACCEPTED)
def create_analysis_job(
    request: AnalysisJobRequest,
    client: STACClient = Depends(get_stac_client),
) -> AnalysisJobRecord:
    """Submit a segmentation, spectral index, or temporal comparison job asynchronously."""
    try:
        return get_job_manager().submit_job(request, client)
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
def get_job_status(job_id: str) -> AnalysisJobRecord:
    record = get_job_manager().get_job(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return record


@router.post("/{job_id}/cancel", response_model=AnalysisJobRecord)
def cancel_job(job_id: str) -> AnalysisJobRecord:
    record = get_job_manager().cancel_job(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return record
