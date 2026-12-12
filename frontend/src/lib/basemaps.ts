import type maplibregl from "maplibre-gl";
import type { BasemapId } from "@/types/geospatial";

export interface BasemapProviderConfig {
  id: BasemapId;
  label: string;
  providerName: string;
  primarySourceIds: string[];
  primaryLayerIds: string[];
  fallbackSourceId: string;
  fallbackLayerId: string;
  fallbackProviderName: string;
  attributionText: string;
  fallbackAttributionText: string;
}

const ESRI_ATTRIBUTION =
  "Tiles &copy; Esri &mdash; Esri, HERE, Garmin, &copy; OpenStreetMap contributors";
const ESRI_IMAGERY_ATTRIBUTION =
  "Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community";
const OSM_ATTRIBUTION =
  "&copy; <a href=\"https://www.openstreetmap.org/copyright\" target=\"_blank\" rel=\"noreferrer\">OpenStreetMap</a> contributors";

const DARK_BASE_TILES = process.env.NEXT_PUBLIC_DARK_BASE_TILE_URL
  ? [process.env.NEXT_PUBLIC_DARK_BASE_TILE_URL]
  : [
      "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
    ];

const DARK_REF_TILES = process.env.NEXT_PUBLIC_DARK_REF_TILE_URL
  ? [process.env.NEXT_PUBLIC_DARK_REF_TILE_URL]
  : [
      "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}",
    ];

const LIGHT_BASE_TILES = process.env.NEXT_PUBLIC_LIGHT_BASE_TILE_URL
  ? [process.env.NEXT_PUBLIC_LIGHT_BASE_TILE_URL]
  : [
      "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
    ];

const LIGHT_REF_TILES = process.env.NEXT_PUBLIC_LIGHT_REF_TILE_URL
  ? [process.env.NEXT_PUBLIC_LIGHT_REF_TILE_URL]
  : [
      "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}",
    ];

const SATELLITE_TILES = process.env.NEXT_PUBLIC_SATELLITE_TILE_URL
  ? [process.env.NEXT_PUBLIC_SATELLITE_TILE_URL]
  : [
      "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    ];

const SATELLITE_REF_TILES = [
  "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",
];

const OSM_FALLBACK_TILES = [
  "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
];

export const BASEMAP_REGISTRY: Record<BasemapId, BasemapProviderConfig> = {
  dark: {
    id: "dark",
    label: "Dark Map",
    providerName: "Esri World Dark Gray Canvas",
    primarySourceIds: ["esri-dark-base", "esri-dark-ref"],
    primaryLayerIds: ["basemap-dark-base", "basemap-dark-ref"],
    fallbackSourceId: "osm-standard",
    fallbackLayerId: "basemap-fallback-dark",
    fallbackProviderName: "OpenStreetMap (Dark-Toned Fallback)",
    attributionText: "Esri, HERE, Garmin, © OpenStreetMap contributors",
    fallbackAttributionText: "© OpenStreetMap contributors",
  },
  light: {
    id: "light",
    label: "Light Map",
    providerName: "Esri World Light Gray Canvas",
    primarySourceIds: ["esri-light-base", "esri-light-ref"],
    primaryLayerIds: ["basemap-light-base", "basemap-light-ref"],
    fallbackSourceId: "osm-standard",
    fallbackLayerId: "basemap-fallback-light",
    fallbackProviderName: "OpenStreetMap Standard Fallback",
    attributionText: "Esri, HERE, Garmin, © OpenStreetMap contributors",
    fallbackAttributionText: "© OpenStreetMap contributors",
  },
  satellite: {
    id: "satellite",
    label: "Satellite",
    providerName: "Esri World Imagery",
    primarySourceIds: ["esri-satellite", "esri-satellite-ref"],
    primaryLayerIds: ["basemap-satellite-base", "basemap-satellite-ref"],
    fallbackSourceId: "osm-standard",
    fallbackLayerId: "basemap-fallback-light",
    fallbackProviderName: "OpenStreetMap Standard Fallback",
    attributionText: "Esri, Maxar, Earthstar Geographics, GIS User Community",
    fallbackAttributionText: "© OpenStreetMap contributors",
  },
};

export const ALL_BASEMAP_LAYER_IDS: string[] = [
  "basemap-dark-base",
  "basemap-dark-ref",
  "basemap-light-base",
  "basemap-light-ref",
  "basemap-satellite-base",
  "basemap-satellite-ref",
  "basemap-fallback-dark",
  "basemap-fallback-light",
];

/**
 * Unified MapLibre style containing all primary and fallback basemap layers.
 * Switching basemaps or triggering automatic failover toggles layer visibility
 * without calling map.setStyle(), preserving drawn AOIs, scene footprints, and view state.
 */
export function buildInitialMapStyle(
  initialBasemap: BasemapId = "satellite",
  initialProjection: "globe" | "mercator" = "globe"
): maplibregl.StyleSpecification {
  const vis = (id: BasemapId): "visible" | "none" =>
    id === initialBasemap ? "visible" : "none";

  return {
    version: 8,
    projection: { type: initialProjection },
    sky: {
      "sky-color": "#04070D",
      "horizon-color": "#8BD8F7",
      "sky-horizon-blend": 0.45,
      "atmosphere-blend": 0.85,
      "horizon-fog-blend": 0.55,
    },
    sources: {
      "esri-dark-base": {
        type: "raster",
        tiles: DARK_BASE_TILES,
        tileSize: 256,
        maxzoom: 16,
        attribution: ESRI_ATTRIBUTION,
      },
      "esri-dark-ref": {
        type: "raster",
        tiles: DARK_REF_TILES,
        tileSize: 256,
        maxzoom: 16,
        attribution: ESRI_ATTRIBUTION,
      },
      "esri-light-base": {
        type: "raster",
        tiles: LIGHT_BASE_TILES,
        tileSize: 256,
        maxzoom: 16,
        attribution: ESRI_ATTRIBUTION,
      },
      "esri-light-ref": {
        type: "raster",
        tiles: LIGHT_REF_TILES,
        tileSize: 256,
        maxzoom: 16,
        attribution: ESRI_ATTRIBUTION,
      },
      "esri-satellite": {
        type: "raster",
        tiles: SATELLITE_TILES,
        tileSize: 256,
        maxzoom: 18,
        attribution: ESRI_IMAGERY_ATTRIBUTION,
      },
      "esri-satellite-ref": {
        type: "raster",
        tiles: SATELLITE_REF_TILES,
        tileSize: 256,
        maxzoom: 16,
        attribution: ESRI_ATTRIBUTION,
      },
      "osm-standard": {
        type: "raster",
        tiles: OSM_FALLBACK_TILES,
        tileSize: 256,
        maxzoom: 19,
        attribution: OSM_ATTRIBUTION,
      },
    },
    layers: [
      {
        id: "canvas-background",
        type: "background",
        paint: {
          "background-color": "#08111f",
        },
      },
      // Dark Map (Primary: Esri World Dark Gray Canvas)
      {
        id: "basemap-dark-base",
        type: "raster",
        source: "esri-dark-base",
        layout: { visibility: vis("dark") },
        paint: {
          "raster-brightness-max": 0.92,
          "raster-contrast": 0.08,
          "raster-fade-duration": 120,
        },
      },
      {
        id: "basemap-dark-ref",
        type: "raster",
        source: "esri-dark-ref",
        layout: { visibility: vis("dark") },
        paint: {
          "raster-opacity": 0.92,
          "raster-fade-duration": 120,
        },
      },
      // Light Map (Primary: Esri World Light Gray Canvas)
      {
        id: "basemap-light-base",
        type: "raster",
        source: "esri-light-base",
        layout: { visibility: vis("light") },
        paint: {
          "raster-fade-duration": 120,
        },
      },
      {
        id: "basemap-light-ref",
        type: "raster",
        source: "esri-light-ref",
        layout: { visibility: vis("light") },
        paint: {
          "raster-fade-duration": 120,
        },
      },
      // Satellite (Primary: Esri World Imagery + subtle place labels)
      {
        id: "basemap-satellite-base",
        type: "raster",
        source: "esri-satellite",
        layout: { visibility: vis("satellite") },
        paint: {
          "raster-fade-duration": 120,
        },
      },
      {
        id: "basemap-satellite-ref",
        type: "raster",
        source: "esri-satellite-ref",
        layout: { visibility: vis("satellite") },
        paint: {
          "raster-opacity": 0.65,
          "raster-fade-duration": 120,
        },
      },
      // Automatic Fallbacks (OpenStreetMap Standard)
      {
        id: "basemap-fallback-dark",
        type: "raster",
        source: "osm-standard",
        layout: { visibility: "none" },
        paint: {
          "raster-saturation": -0.82,
          "raster-brightness-max": 0.45,
          "raster-contrast": 0.22,
        },
      },
      {
        id: "basemap-fallback-light",
        type: "raster",
        source: "osm-standard",
        layout: { visibility: "none" },
      },
    ],
  };
}
