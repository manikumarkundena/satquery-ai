"""Geospatial intelligence routes: NLQ orchestrator, spectral indices, and temporal comparison."""

from __future__ import annotations

import logging
import re

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse

from backend.api.routes_scenes import get_stac_client
from backend.schemas.intelligence import (
    NLQueryRequest,
    NLQueryResponse,
    SpectralIndexRequest,
    SpectralIndexResponse,
    TemporalCompareRequest,
    TemporalCompareResponse,
)
from backend.services.aoi_validation import AOIValidationError
from backend.services.inference_service import (
    BackendInferenceService,
    get_inference_service,
)
from backend.services.multimodal_orchestrator import MultimodalOrchestrator
from backend.services.raster_preprocessing import (
    LiveAcquisitionError,
    PreprocessingCompatibilityError,
)
from backend.services.spectral_indices import SpectralIndexService
from backend.services.stac_client import (
    STACClient,
    STACNetworkError,
    STACNotFoundError,
    STACProviderError,
)
from backend.services.temporal_change import TemporalChangeService
from backend.services.tool_registry import GeospatialToolRegistry

logger = logging.getLogger("satquery.api.intelligence")

router = APIRouter(prefix="/intelligence", tags=["intelligence"])

_SAFE_INDEX_ID = re.compile(r"^idx_[0-9a-f]{12}$")
_SAFE_COMPARE_ID = re.compile(r"^cmp_[0-9a-f]{12}$")


@router.get("/tools")
def list_registered_tools() -> list[dict[str, str]]:
    """Return metadata for all registered deterministic geospatial tools."""
    return GeospatialToolRegistry().list_tools()


@router.post("/query", response_model=NLQueryResponse)
def execute_natural_language_query(
    request: NLQueryRequest,
    stac_client: STACClient = Depends(get_stac_client),
    inference_service: BackendInferenceService = Depends(get_inference_service),
) -> NLQueryResponse:
    """Execute an evidence-grounded natural language query over live satellite tools."""
    registry = GeospatialToolRegistry(
        stac_client=stac_client, inference_service=inference_service
    )
    orchestrator = MultimodalOrchestrator(registry=registry)
    return orchestrator.answer_query(request)


@router.post("/spectral-index", response_model=SpectralIndexResponse)
def compute_spectral_index(
    request: SpectralIndexRequest,
    stac_client: STACClient = Depends(get_stac_client),
) -> SpectralIndexResponse:
    """Compute deterministic NDVI, NDWI, or NDBI directly from real Sentinel-2 assets."""
    svc = SpectralIndexService()
    try:
        return svc.compute_index(request, stac_client)
    except AOIValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INVALID_AOI", "message": str(exc)},
        ) from exc
    except (PreprocessingCompatibilityError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INVALID_INDEX_REQUEST", "message": str(exc)},
        ) from exc
    except STACNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "SCENE_NOT_FOUND", "message": str(exc)},
        ) from exc
    except (LiveAcquisitionError, STACNetworkError, STACProviderError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "ACQUISITION_ERROR", "message": str(exc)},
        ) from exc


@router.get("/indices/{index_id}/overlay.png")
def get_spectral_index_overlay(
    index_id: str,
    inference_service: BackendInferenceService = Depends(get_inference_service),
) -> FileResponse:
    if not _SAFE_INDEX_ID.match(index_id):
        raise HTTPException(status_code=400, detail="Invalid spectral index ID.")
    idx_dir = inference_service.output_root / index_id
    for fname in ("ndvi.png", "ndwi.png", "ndbi.png"):
        p = idx_dir / fname
        if p.is_file():
            return FileResponse(
                p,
                media_type="image/png",
                headers={"Cache-Control": "public, max-age=3600"},
            )
    raise HTTPException(status_code=404, detail="Spectral index overlay not found.")


@router.post("/temporal-compare", response_model=TemporalCompareResponse)
def compare_temporal_observations(
    request: TemporalCompareRequest,
    stac_client: STACClient = Depends(get_stac_client),
    inference_service: BackendInferenceService = Depends(get_inference_service),
) -> TemporalCompareResponse:
    """Compare predicted land cover between two compatible L1C dates on a common UTM grid."""
    svc = TemporalChangeService(inference_service)
    try:
        return svc.compare_dates(request, stac_client)
    except AOIValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INVALID_AOI", "message": str(exc)},
        ) from exc
    except (PreprocessingCompatibilityError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INCOMPATIBLE_OR_INVALID", "message": str(exc)},
        ) from exc
    except STACNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "SCENE_NOT_FOUND", "message": str(exc)},
        ) from exc
    except (LiveAcquisitionError, STACNetworkError, STACProviderError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "ACQUISITION_ERROR", "message": str(exc)},
        ) from exc


@router.get("/comparisons/{comparison_id}/{layer}.png")
def get_temporal_comparison_overlay(
    comparison_id: str,
    layer: str,
    inference_service: BackendInferenceService = Depends(get_inference_service),
) -> FileResponse:
    if not _SAFE_COMPARE_ID.match(comparison_id):
        raise HTTPException(status_code=400, detail="Invalid comparison ID.")
    file_map = {
        "before": "before_overlay.png",
        "after": "after_overlay.png",
        "change": "change_overlay.png",
        "veg_to_urban": "veg_to_urban_overlay.png",
        "corroborated": "corroborated_overlay.png",
    }
    fname = file_map.get(layer)
    if not fname:
        raise HTTPException(status_code=400, detail="Unknown comparison overlay layer.")
    path = inference_service.output_root / comparison_id / fname
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Comparison overlay not found.")
    return FileResponse(
        path,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=3600"},
    )
