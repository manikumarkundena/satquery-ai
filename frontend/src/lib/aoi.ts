import area from "@turf/area";
import bbox from "@turf/bbox";
import centroid from "@turf/centroid";
import type { Feature } from "geojson";

import type { AOIGeometry, AOIMetrics } from "@/types/geospatial";

export function computeLocalAOIMetrics(geometry: AOIGeometry): AOIMetrics {
  const feature: Feature<AOIGeometry> = {
    type: "Feature",
    properties: {},
    geometry,
  };

  const areaM2 = area(feature);
  const bounds = bbox(feature);
  const center = centroid(feature);

  let vertexCount = 0;
  if (geometry.type === "Polygon") {
    for (const ring of geometry.coordinates) {
      vertexCount += Math.max(0, ring.length - 1);
    }
  } else {
    for (const poly of geometry.coordinates) {
      for (const ring of poly) {
        vertexCount += Math.max(0, ring.length - 1);
      }
    }
  }

  return {
    geometry_type: geometry.type,
    area_km2: Number((areaM2 / 1_000_000).toFixed(4)),
    area_hectares: Number((areaM2 / 10_000).toFixed(2)),
    bbox: [
      Number(bounds[0].toFixed(5)),
      Number(bounds[1].toFixed(5)),
      Number(bounds[2].toFixed(5)),
      Number(bounds[3].toFixed(5)),
    ],
    centroid: [
      Number(center.geometry.coordinates[0].toFixed(5)),
      Number(center.geometry.coordinates[1].toFixed(5)),
    ],
    vertex_count: vertexCount,
    crs: "EPSG:4326",
  };
}

export function validateLocalAOI(metrics: AOIMetrics): string | null {
  const [minLon, , maxLon] = metrics.bbox;
  if (maxLon - minLon > 180) {
    return "Selected area crosses the antimeridian (>180° longitude span), which is not supported in a single polygon.";
  }
  if (metrics.area_km2 > 100) {
    return `Selected area (${metrics.area_km2.toFixed(1)} km²) exceeds the 100 km² analysis limit.`;
  }
  if (metrics.area_km2 < 0.01) {
    return "Selected area is too small to analyze (minimum 0.01 km²).";
  }
  if (Math.abs(metrics.centroid[1]) > 82.0) {
    return "Selected region is beyond Sentinel-2 orbital coverage limits (|latitude| > 82°).";
  }
  return null;
}

export function formatArea(areaKm2: number): string {
  if (areaKm2 < 1) {
    return `${(areaKm2 * 100).toFixed(1)} ha`;
  }
  if (areaKm2 < 100) {
    return `${areaKm2.toFixed(2)} km²`;
  }
  return `${areaKm2.toLocaleString(undefined, { maximumFractionDigits: 1 })} km²`;
}

/**
 * Generates a scientifically valid ~12.25 km² (3.5 km × 3.5 km) WGS84 polygon
 * centered on (lat, lon) so first-time users can explore any searched city in
 * one click without manually drawing vertices.
 */
export function buildDefaultExplorationPolygon(
  lat: number,
  lon: number,
  halfSizeKm = 1.75
): AOIGeometry {
  const latDeg = halfSizeKm / 111.32;
  const lonDeg = halfSizeKm / (111.32 * Math.max(Math.cos((lat * Math.PI) / 180), 0.15));
  const minLon = Number((lon - lonDeg).toFixed(5));
  const maxLon = Number((lon + lonDeg).toFixed(5));
  const minLat = Number((lat - latDeg).toFixed(5));
  const maxLat = Number((lat + latDeg).toFixed(5));
  return {
    type: "Polygon",
    coordinates: [
      [
        [minLon, minLat],
        [maxLon, minLat],
        [maxLon, maxLat],
        [minLon, maxLat],
        [minLon, minLat],
      ],
    ],
  };
}
