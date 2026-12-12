"""Multimodal Remote Sensing API routes: Sentinel-1 SAR, Optical-SAR Fusion, Cache & System Status."""

from __future__ import annotations

import logging
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse

from backend.api.routes_scenes import get_stac_client
from backend.db.database import get_engine, resolve_database_url
from backend.db.migrations import list_applied_migrations
from backend.schemas.multimodal import (
    MultimodalFusionRequest,
    MultimodalFusionResponse,
    SARAnalysisRequest,
    SARAnalysisResponse,
    SARSearchRequest,
    SARSearchResponse,
)
from backend.services.aoi_validation import AOIValidationError
from backend.services.inference_service import (
    BackendInferenceService,
    get_inference_service,
)
from backend.services.llm_provider import resolve_llm_config, resolve_vlm_config
from backend.services.multimodal_fusion import MultimodalFusionService
from backend.services.raster_cache import get_raster_cache
from backend.services.raster_preprocessing import (
    LiveAcquisitionError,
    PreprocessingCompatibilityError,
)
from backend.services.repository import (
    get_multimodal_fusion,
    get_sar_analysis,
    list_multimodal_history,
    list_sar_history,
)
from backend.services.sar_analysis import SARAnalysisService
from backend.services.sar_client import (
    SARCompatibilityError,
    SARProviderError,
    Sentinel1STACClient,
)
from backend.services.stac_client import STACClient, STACNetworkError, STACNotFoundError, STACProviderError

logger = logging.getLogger("satquery.api.multimodal")

router = APIRouter(prefix="/multimodal", tags=["multimodal"])

_SAFE_SAR_ID = re.compile(r"^sar_[0-9a-f]{12}$")
_SAFE_FUSION_ID = re.compile(r"^fus_[0-9a-f]{12}$")

_SAR_CLIENT_SINGLETON: Sentinel1STACClient | None = None


def get_sar_client() -> Sentinel1STACClient:
    global _SAR_CLIENT_SINGLETON
    if _SAR_CLIENT_SINGLETON is None:
        _SAR_CLIENT_SINGLETON = Sentinel1STACClient()
    return _SAR_CLIENT_SINGLETON


@router.get("/status")
def get_multimodal_system_status() -> dict[str, Any]:
    """Return live configuration status for LLM, VLM, DB migrations, and AOI raster cache."""
    llm = resolve_llm_config()
    vlm = resolve_vlm_config()
    db_url = resolve_database_url()
    db_backend = "postgresql" if db_url.startswith("postgresql") else "sqlite"
    migrations = list_applied_migrations(get_engine())
    return {
        "llm": {"available": llm.available, "provider": llm.provider, "model": llm.model, "status": llm.status_label},
        "vlm": {"available": vlm.available, "provider": vlm.provider, "model": vlm.model, "status": vlm.status_label},
        "database": {
            "backend": db_backend,
            "migrations_applied": len(migrations),
            "migrations": migrations,
        },
        "raster_cache": get_raster_cache().get_summary(),
    }


@router.post("/sar/search", response_model=SARSearchResponse)
def search_sentinel1_sar_scenes(
    request: SARSearchRequest,
    sar_client: Sentinel1STACClient = Depends(get_sar_client),
) -> SARSearchResponse:
    """Discover live Sentinel-1 RTC SAR scenes intersecting the AOI and date range."""
    try:
        return sar_client.search_scenes(request)
    except AOIValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INVALID_AOI", "message": str(exc)},
        ) from exc
    except SARCompatibilityError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INCOMPATIBLE_SAR_COLLECTION", "message": str(exc)},
        ) from exc
    except SARProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "SAR_PROVIDER_ERROR", "message": str(exc)},
        ) from exc


@router.post("/sar/analyze", response_model=SARAnalysisResponse)
def run_sentinel1_sar_analysis(
    request: SARAnalysisRequest,
    sar_client: Sentinel1STACClient = Depends(get_sar_client),
) -> SARAnalysisResponse:
    """Acquire Sentinel-1 RTC VV/VH backscatter and compute calibrated dB metrics & overlays."""
    svc = SARAnalysisService()
    try:
        return svc.run_sar_analysis(request, sar_client)
    except AOIValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INVALID_AOI", "message": str(exc)},
        ) from exc
    except (SARCompatibilityError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INCOMPATIBLE_SAR_SCENE", "message": str(exc)},
        ) from exc
    except (SARProviderError, RuntimeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "SAR_ACQUISITION_ERROR", "message": str(exc)},
        ) from exc


@router.get("/sar/history")
def get_sar_analysis_history(limit: int = Query(default=20, ge=1, le=50)) -> list[dict[str, Any]]:
    return list_sar_history(limit=limit)


@router.get("/sar/{sar_analysis_id}", response_model=SARAnalysisResponse)
def get_persisted_sar_analysis(sar_analysis_id: str) -> SARAnalysisResponse:
    if not _SAFE_SAR_ID.match(sar_analysis_id):
        raise HTTPException(status_code=400, detail="Invalid SAR analysis ID.")
    rec = get_sar_analysis(sar_analysis_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="SAR analysis record not found.")
    return rec


@router.get("/sar/{sar_analysis_id}/{artifact}")
def get_sar_artifact(
    sar_analysis_id: str,
    artifact: str,
    inference_service: BackendInferenceService = Depends(get_inference_service),
) -> FileResponse:
    if not _SAFE_SAR_ID.match(sar_analysis_id):
        raise HTTPException(status_code=400, detail="Invalid SAR analysis ID.")
    allowed = {
        "overlay.png": "image/png",
        "vv_overlay.png": "image/png",
        "vh_overlay.png": "image/png",
        "sar_vv_vh_db.tif": "image/tiff",
    }
    media = allowed.get(artifact)
    if not media:
        raise HTTPException(status_code=400, detail="Unknown SAR artifact requested.")
    path = inference_service.output_root / sar_analysis_id / artifact
    if not path.is_file():
        raise HTTPException(status_code=404, detail="SAR artifact not found on disk.")
    return FileResponse(path, media_type=media, headers={"Cache-Control": "public, max-age=3600"})


@router.post("/fusion/run", response_model=MultimodalFusionResponse)
def run_optical_sar_fusion(
    request: MultimodalFusionRequest,
    stac_client: STACClient = Depends(get_stac_client),
    sar_client: Sentinel1STACClient = Depends(get_sar_client),
    inference_service: BackendInferenceService = Depends(get_inference_service),
) -> MultimodalFusionResponse:
    """Co-register Sentinel-2 optical and Sentinel-1 RTC SAR on a common 10 m UTM grid."""
    svc = MultimodalFusionService(inference_service, SARAnalysisService())
    try:
        return svc.run_optical_sar_fusion(request, stac_client, sar_client)
    except AOIValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INVALID_AOI", "message": str(exc)},
        ) from exc
    except (PreprocessingCompatibilityError, SARCompatibilityError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INCOMPATIBLE_MULTIMODAL_INPUT", "message": str(exc)},
        ) from exc
    except STACNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "SCENE_NOT_FOUND", "message": str(exc)},
        ) from exc
    except (LiveAcquisitionError, STACNetworkError, STACProviderError, SARProviderError, RuntimeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "MULTIMODAL_ACQUISITION_ERROR", "message": str(exc)},
        ) from exc


@router.get("/fusion/history")
def get_fusion_history(limit: int = Query(default=20, ge=1, le=50)) -> list[dict[str, Any]]:
    return list_multimodal_history(limit=limit)


@router.get("/fusion/{fusion_id}", response_model=MultimodalFusionResponse)
def get_persisted_fusion(fusion_id: str) -> MultimodalFusionResponse:
    if not _SAFE_FUSION_ID.match(fusion_id):
        raise HTTPException(status_code=400, detail="Invalid fusion ID.")
    rec = get_multimodal_fusion(fusion_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Multimodal fusion record not found.")
    return rec


@router.get("/fusion/{fusion_id}/{artifact}")
def get_fusion_artifact(
    fusion_id: str,
    artifact: str,
    inference_service: BackendInferenceService = Depends(get_inference_service),
) -> FileResponse:
    if not _SAFE_FUSION_ID.match(fusion_id):
        raise HTTPException(status_code=400, detail="Invalid fusion ID.")
    if artifact not in ("optical_overlay.png", "sar_overlay.png", "agreement_overlay.png"):
        raise HTTPException(status_code=400, detail="Unknown fusion artifact requested.")
    path = inference_service.output_root / fusion_id / artifact
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Fusion artifact not found on disk.")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})
