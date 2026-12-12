"""Free location search proxy using OpenStreetMap Nominatim (no paid API keys)."""

from __future__ import annotations

import logging
import httpx
from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel

from backend.core.config import get_settings

logger = logging.getLogger("satquery.api.geocode")

router = APIRouter(prefix="/geocode", tags=["geocode"])


class GeocodeResult(BaseModel):
    display_name: str
    lat: float
    lon: float
    bbox: list[float] | None = None
    place_type: str | None = None


@router.get("", response_model=list[GeocodeResult])
def search_location(
    q: str = Query(..., min_length=2, max_length=200, description="Location query string."),
    limit: int = Query(default=5, ge=1, le=10),
) -> list[GeocodeResult]:
    """Forward-geocode a place name via public OpenStreetMap Nominatim."""
    settings = get_settings()
    params = {
        "q": q.strip(),
        "format": "jsonv2",
        "limit": limit,
        "addressdetails": 0,
    }
    headers = {
        "User-Agent": settings.nominatim_user_agent,
        "Accept": "application/json",
    }

    try:
        with httpx.Client(timeout=settings.nominatim_timeout_seconds) as client:
            resp = client.get(settings.nominatim_url, params=params, headers=headers)
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail={"code": "GEOCODE_TIMEOUT", "message": "Location search timed out."},
        ) from exc
    except httpx.RequestError as exc:
        logger.warning("Geocoding request failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "GEOCODE_NETWORK_ERROR", "message": "Location search unavailable."},
        ) from exc

    if resp.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "code": "GEOCODE_PROVIDER_ERROR",
                "message": f"Location search returned HTTP {resp.status_code}.",
            },
        )

    raw_items = resp.json()
    if not isinstance(raw_items, list):
        return []

    results: list[GeocodeResult] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        try:
            lat = float(item["lat"])
            lon = float(item["lon"])
        except (KeyError, ValueError, TypeError):
            continue

        # Nominatim boundingbox is [south, north, west, east] -> convert to [west, south, east, north]
        bbox: list[float] | None = None
        raw_bb = item.get("boundingbox")
        if isinstance(raw_bb, list) and len(raw_bb) == 4:
            try:
                south, north, west, east = [float(v) for v in raw_bb]
                bbox = [west, south, east, north]
            except ValueError:
                bbox = None

        results.append(
            GeocodeResult(
                display_name=str(item.get("display_name", q)),
                lat=lat,
                lon=lon,
                bbox=bbox,
                place_type=str(item.get("type")) if item.get("type") else None,
            )
        )
    return results
