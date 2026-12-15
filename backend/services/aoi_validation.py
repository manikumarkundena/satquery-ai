"""AOI geometry validation and WGS84 geodesic area computation."""

from __future__ import annotations

import math
from typing import Any

from pyproj import Geod
from shapely.geometry import MultiPolygon, Polygon, mapping, shape
from shapely.validation import explain_validity

from backend.schemas.aoi import AOIMetrics, GeoJSONPolygonGeometry

_WGS84_GEOD = Geod(ellps="WGS84")


class AOIValidationError(ValueError):
    """Raised when an AOI geometry fails topological, coordinate, or size checks."""


def _iter_coords(geom: Polygon | MultiPolygon):
    if isinstance(geom, Polygon):
        yield from geom.exterior.coords
        for ring in geom.interiors:
            yield from ring.coords
    elif isinstance(geom, MultiPolygon):
        for poly in geom.geoms:
            yield from _iter_coords(poly)


def _count_vertices(geom: Polygon | MultiPolygon) -> int:
    if isinstance(geom, Polygon):
        # Subtract 1 per closed ring so closing vertex isn't double-counted
        total = max(0, len(geom.exterior.coords) - 1)
        for ring in geom.interiors:
            total += max(0, len(ring.coords) - 1)
        return total
    return sum(_count_vertices(p) for p in geom.geoms)


def _geodesic_area_m2(geom: Polygon | MultiPolygon) -> float:
    area, _ = _WGS84_GEOD.geometry_area_perimeter(geom)
    return abs(float(area))


def validate_aoi_geometry(
    aoi: GeoJSONPolygonGeometry | dict[str, Any],
    *,
    min_area_km2: float = 0.01,
    max_area_km2: float = 25000.0,
    max_vertices: int = 500,
) -> tuple[dict[str, Any], AOIMetrics]:
    """Validate a GeoJSON Polygon/MultiPolygon in WGS84 and return geodesic metrics."""
    raw_dict = aoi.model_dump() if isinstance(aoi, GeoJSONPolygonGeometry) else dict(aoi)

    gtype = raw_dict.get("type")
    if gtype not in ("Polygon", "MultiPolygon"):
        raise AOIValidationError(
            f"Unsupported AOI geometry type {gtype!r}. Only Polygon and MultiPolygon are supported."
        )

    coords = raw_dict.get("coordinates")
    if not coords or not isinstance(coords, list):
        raise AOIValidationError("AOI geometry coordinates are empty or malformed.")

    try:
        geom = shape(raw_dict)
    except Exception as exc:
        raise AOIValidationError(f"Malformed GeoJSON geometry: {exc}") from exc

    if not isinstance(geom, (Polygon, MultiPolygon)):
        raise AOIValidationError(f"Expected Polygon or MultiPolygon, parsed {geom.geom_type}.")

    if geom.is_empty:
        raise AOIValidationError("AOI geometry is empty.")

    # Validate coordinate finiteness and WGS84 bounds before topology checks
    for pt in _iter_coords(geom):
        if len(pt) < 2:
            raise AOIValidationError("Each coordinate must have at least [longitude, latitude].")
        lon, lat = pt[0], pt[1]
        if not (math.isfinite(lon) and math.isfinite(lat)):
            raise AOIValidationError("AOI contains non-finite (NaN or Inf) coordinates.")
        if lon < -180.0 or lon > 180.0 or lat < -90.0 or lat > 90.0:
            raise AOIValidationError(
                f"Coordinate [{lon}, {lat}] is outside valid WGS84 bounds (lon [-180,180], lat [-90,90])."
            )

    min_lon, min_lat, max_lon, max_lat = geom.bounds
    if (max_lon - min_lon) > 180.0:
        raise AOIValidationError(
            "AOI spans more than 180 degrees of longitude (antimeridian wraparound is not supported in a single polygon)."
        )

    if not geom.is_valid:
        reason = explain_validity(geom)
        raise AOIValidationError(f"AOI geometry is topologically invalid: {reason}.")

    vertex_count = _count_vertices(geom)
    if vertex_count < 3:
        raise AOIValidationError("AOI polygon must contain at least 3 distinct vertices.")
    if vertex_count > max_vertices:
        raise AOIValidationError(
            f"AOI has {vertex_count} vertices, exceeding the maximum allowed ({max_vertices})."
        )

    area_m2 = _geodesic_area_m2(geom)
    area_km2 = area_m2 / 1_000_000.0
    area_ha = area_m2 / 10_000.0

    if area_km2 < min_area_km2:
        raise AOIValidationError(
            f"AOI area ({area_km2:.4f} km²) is smaller than the minimum allowed ({min_area_km2} km²)."
        )
    if area_km2 > max_area_km2:
        raise AOIValidationError(
            f"AOI area ({area_km2:,.2f} km²) exceeds the maximum allowed ({max_area_km2:,.0f} km²). "
            "Please draw a smaller region of interest."
        )

    minx, miny, maxx, maxy = geom.bounds
    centroid = geom.centroid

    normalized = mapping(geom)
    metrics = AOIMetrics(
        geometry_type=geom.geom_type,  # type: ignore[arg-type]
        area_km2=round(area_km2, 4),
        area_hectares=round(area_ha, 2),
        bbox=[round(minx, 6), round(miny, 6), round(maxx, 6), round(maxy, 6)],
        centroid=[round(centroid.x, 6), round(centroid.y, 6)],
        vertex_count=vertex_count,
        crs="EPSG:4326",
    )
    return normalized, metrics
