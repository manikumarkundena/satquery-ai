"""Live Sentinel-2 L1C land-cover segmentation, persistence history, and artifact endpoints."""

from __future__ import annotations

import logging
import re
import secrets

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Response, status
from fastapi.responses import FileResponse

from backend.api.routes_scenes import get_stac_client
from backend.core.config import get_settings
from backend.schemas.analysis import (
    AnalysisHistoryItem,
    AnalysisRunRequest,
    AnalysisRunResponse,
)
from backend.db.models import UserORM, UserSessionORM
from backend.services.aoi_validation import AOIValidationError
from backend.services.auth_service import _hash_token, get_optional_user
from backend.services.inference_service import (
    BackendInferenceService,
    get_inference_service,
)
from backend.services.raster_preprocessing import (
    LiveAcquisitionError,
    PreprocessingCompatibilityError,
)
from backend.services.repository import (
    check_analysis_access,
    get_analysis_record,
    list_analysis_history,
)
from backend.services.stac_client import (
    STACClient,
    STACNetworkError,
    STACNotFoundError,
    STACProviderError,
)

logger = logging.getLogger("satquery.api.analysis")

router = APIRouter(prefix="/analysis", tags=["analysis"])

_SAFE_ANALYSIS_ID = re.compile(r"^anl_[0-9a-f]{12}$")


@router.get("/history", response_model=list[AnalysisHistoryItem])
def get_analysis_history(
    limit: int = Query(default=25, ge=1, le=100),
    auth: tuple[UserORM, UserSessionORM] | None = Depends(get_optional_user),
) -> list[AnalysisHistoryItem]:
    """List persisted land-cover analysis records in reverse chronological order."""
    viewer_id = auth[0].user_id if auth else None
    return list_analysis_history(limit=limit, viewer_user_id=viewer_id)


@router.post("/run", response_model=AnalysisRunResponse)
def run_segmentation_analysis(
    request: AnalysisRunRequest,
    response: Response,
    satquery_anon_sid: str | None = Cookie(default=None),
    stac_client: STACClient = Depends(get_stac_client),
    inference_service: BackendInferenceService = Depends(get_inference_service),
    auth: tuple[UserORM, UserSessionORM] | None = Depends(get_optional_user),
) -> AnalysisRunResponse:
    """Acquire compatible 13-band L1C imagery for the AOI, run locked MS13 U-Net, and persist."""
    owner_id = auth[0].user_id if auth else None
    anon_hash: str | None = None
    if owner_id is None:
        raw_anon = satquery_anon_sid or secrets.token_urlsafe(24)
        if not satquery_anon_sid:
            cfg = get_settings()
            response.set_cookie(
                key="satquery_anon_sid",
                value=raw_anon,
                httponly=True,
                samesite="lax",
                secure=cfg.environment == "production",
                max_age=7 * 86400,
                path="/",
            )
        anon_hash = _hash_token(raw_anon)
    try:
        return inference_service.run_live_l1c_analysis(
            request, stac_client, owner_user_id=owner_id, anon_session_hash=anon_hash
        )
    except AOIValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INVALID_AOI", "message": str(exc)},
        ) from exc
    except PreprocessingCompatibilityError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INCOMPATIBLE_SCENE", "message": str(exc)},
        ) from exc
    except STACNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "SCENE_NOT_FOUND", "message": str(exc)},
        ) from exc
    except LiveAcquisitionError as exc:
        logger.error("Live L1C raster acquisition failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "RASTER_ACQUISITION_ERROR", "message": str(exc)},
        ) from exc
    except STACNetworkError as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail={"code": "STAC_NETWORK_ERROR", "message": str(exc)},
        ) from exc
    except STACProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "STAC_PROVIDER_ERROR", "message": str(exc)},
        ) from exc


@router.get("/{analysis_id}", response_model=AnalysisRunResponse)
def get_analysis_detail(
    analysis_id: str,
    auth: tuple[UserORM, UserSessionORM] | None = Depends(get_optional_user),
) -> AnalysisRunResponse:
    """Retrieve a persisted analysis record to reopen previous results."""
    if not _SAFE_ANALYSIS_ID.match(analysis_id):
        raise HTTPException(status_code=400, detail="Invalid analysis ID.")
    viewer_id = auth[0].user_id if auth else None
    try:
        record = get_analysis_record(analysis_id, viewer_user_id=viewer_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Analysis record not found.")
    return record


@router.get("/{analysis_id}/overlay.png")
def get_analysis_overlay(
    analysis_id: str,
    inference_service: BackendInferenceService = Depends(get_inference_service),
    auth: tuple[UserORM, UserSessionORM] | None = Depends(get_optional_user),
) -> FileResponse:
    """Serve the transparent WGS84-georeferenced RGBA segmentation overlay PNG."""
    if not _SAFE_ANALYSIS_ID.match(analysis_id):
        raise HTTPException(status_code=400, detail="Invalid analysis ID.")
    viewer_id = auth[0].user_id if auth else None
    try:
        check_analysis_access(analysis_id, viewer_user_id=viewer_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    overlay_path = inference_service.output_root / analysis_id / "overlay.png"
    if not overlay_path.is_file():
        raise HTTPException(status_code=404, detail="Analysis overlay not found.")
    return FileResponse(
        overlay_path,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=3600"},
    )


@router.get("/{analysis_id}/highlight/{class_id}.png")
def get_class_highlight_overlay(
    analysis_id: str,
    class_id: int,
    inference_service: BackendInferenceService = Depends(get_inference_service),
    auth: tuple[UserORM, UserSessionORM] | None = Depends(get_optional_user),
) -> FileResponse:
    """Generate and serve a single-class RGBA highlight overlay PNG."""
    if not _SAFE_ANALYSIS_ID.match(analysis_id):
        raise HTTPException(status_code=400, detail="Invalid analysis ID.")
    viewer_id = auth[0].user_id if auth else None
    try:
        check_analysis_access(analysis_id, viewer_user_id=viewer_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    try:
        hl_path, _, _ = inference_service.get_or_create_class_highlight_png(
            analysis_id, class_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(
        hl_path,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=3600"},
    )


@router.get("/{analysis_id}/geotiff")
def download_analysis_geotiff(
    analysis_id: str,
    inference_service: BackendInferenceService = Depends(get_inference_service),
    auth: tuple[UserORM, UserSessionORM] | None = Depends(get_optional_user),
) -> FileResponse:
    """Download the native UTM-georeferenced uint8 segmentation GeoTIFF."""
    if not _SAFE_ANALYSIS_ID.match(analysis_id):
        raise HTTPException(status_code=400, detail="Invalid analysis ID.")
    viewer_id = auth[0].user_id if auth else None
    try:
        check_analysis_access(analysis_id, viewer_user_id=viewer_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    tif_path = inference_service.output_root / analysis_id / "segmentation.tif"
    if not tif_path.is_file():
        raise HTTPException(status_code=404, detail="Segmentation GeoTIFF not found.")
    return FileResponse(
        tif_path,
        media_type="image/tiff",
        filename=f"satquery_{analysis_id}_landcover.tif",
    )
