"""GeoJSON AOI input and validation output schemas."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class GeoJSONPolygonGeometry(BaseModel):
    """GeoJSON Polygon or MultiPolygon geometry in WGS84 (EPSG:4326)."""

    type: Literal["Polygon", "MultiPolygon"]
    coordinates: list[Any] = Field(
        ..., description="GeoJSON coordinate rings in [longitude, latitude] order."
    )


class AOIMetrics(BaseModel):
    """Geodesic summary metrics computed from a validated WGS84 AOI."""

    geometry_type: Literal["Polygon", "MultiPolygon"]
    area_km2: float = Field(..., ge=0.0)
    area_hectares: float = Field(..., ge=0.0)
    bbox: list[float] = Field(..., min_length=4, max_length=4)
    centroid: list[float] = Field(..., min_length=2, max_length=2)
    vertex_count: int = Field(..., ge=3)
    crs: str = "EPSG:4326"
