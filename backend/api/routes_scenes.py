"""Real Sentinel-2 STAC scene search and inspection endpoints."""

from __future__ import annotations

import logging
from fastapi import APIRouter, Depends, HTTPException, status

from backend.schemas.stac import (
    CollectionInfo,
    SceneResult,
    SceneSearchRequest,
    SceneSearchResponse,
)
from backend.services.aoi_validation import AOIValidationError
from backend.services.stac_client import (
    STACClient,
    STACNetworkError,
    STACNotFoundError,
    STACProviderError,
)

logger = logging.getLogger("satquery.api.scenes")

router = APIRouter(prefix="/scenes", tags=["scenes"])


def get_stac_client() -> STACClient:
    return STACClient()


@router.get("/collections", response_model=list[CollectionInfo])
def list_collections(client: STACClient = Depends(get_stac_client)) -> list[CollectionInfo]:
    """Return supported Sentinel-2 STAC collections and their model compatibility traits."""
    return client.list_collections()


@router.post("/search", response_model=SceneSearchResponse)
def search_scenes(
    request: SceneSearchRequest,
    client: STACClient = Depends(get_stac_client),
) -> SceneSearchResponse:
    """Query live Sentinel-2 imagery matching the AOI, date window, and cloud-cover threshold."""
    try:
        return client.search_scenes(request)
    except AOIValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INVALID_AOI", "message": str(exc)},
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INVALID_SEARCH_PARAMETERS", "message": str(exc)},
        ) from exc
    except STACNetworkError as exc:
        logger.error("STAC network error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail={"code": "STAC_NETWORK_ERROR", "message": str(exc)},
        ) from exc
    except STACProviderError as exc:
        logger.error("STAC provider error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "code": "STAC_PROVIDER_ERROR",
                "message": str(exc),
                "upstream_status": exc.status_code,
            },
        ) from exc


@router.get("/{collection}/{scene_id}", response_model=SceneResult)
def get_scene_detail(
    collection: str,
    scene_id: str,
    client: STACClient = Depends(get_stac_client),
) -> SceneResult:
    """Fetch normalized metadata, assets, and compatibility audit for one STAC scene."""
    try:
        return client.get_scene(collection=collection, scene_id=scene_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INVALID_COLLECTION", "message": str(exc)},
        ) from exc
    except STACNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "SCENE_NOT_FOUND", "message": str(exc)},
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
