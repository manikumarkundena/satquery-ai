"use client";

import {
  AlertTriangle,
  Crosshair,
  Edit3,
  Pentagon,
  RefreshCw,
  Trash2,
} from "lucide-react";
import maplibregl from "maplibre-gl";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  TerraDraw,
  TerraDrawPolygonMode,
  TerraDrawSelectMode,
} from "terra-draw";
import { TerraDrawMapLibreGLAdapter } from "terra-draw-maplibre-gl-adapter";

import { LocationSearchBar } from "@/components/LocationSearchBar";
import { SatQueryLogo } from "@/components/SatQueryLogo";
import { OrbitalSpaceBackdrop } from "@/components/workspace/OrbitalSpaceBackdrop";
import {
  ALL_BASEMAP_LAYER_IDS,
  BASEMAP_REGISTRY,
  buildInitialMapStyle,
} from "@/lib/basemaps";
import type { VisualQualityMode } from "@/lib/visualQuality";
import type {
  ActiveMapOverlay,
  AOIGeometry,
  BasemapId,
  DrawMode,
  GeocodeResult,
  SceneResult,
} from "@/types/geospatial";

interface MapWorkspaceProps {
  workspaceMode?: "explore" | "advanced";
  projection?: "globe" | "mercator";
  basemap: BasemapId;
  drawMode: DrawMode;
  clearAoiSignal: number;
  flyToTarget: {
    lat: number;
    lon: number;
    bbox?: [number, number, number, number] | null;
    nonce: number;
  } | null;
  scenes: SceneResult[];
  selectedScene: SceneResult | null;
  hoveredSceneId: string | null;
  showPreviewOverlay: boolean;
  previewOpacity: number;
  activeOverlay: ActiveMapOverlay | null;
  showSegOverlay: boolean;
  segOpacity: number;
  hasAoi: boolean;
  aoiGeometry?: AOIGeometry | null;
  onAoiChange: (geometry: AOIGeometry | null) => void;
  onDrawModeChange: (mode: DrawMode) => void;
  onClearAoi: () => void;
  onSelectLocation: (result: GeocodeResult) => void;
  onMapCenterChange?: (center: { lat: number; lon: number }) => void;
  onMapZoomChange?: (zoom: number) => void;
  bottomOverlaySlot?: React.ReactNode;
  visualQuality?: VisualQualityMode;
  isProcessing?: boolean;
}

const EMPTY_FC: GeoJSON.FeatureCollection = {
  type: "FeatureCollection",
  features: [],
};

export function MapWorkspace({
  workspaceMode = "explore",
  projection = "globe",
  basemap,
  drawMode,
  clearAoiSignal,
  flyToTarget,
  scenes,
  selectedScene,
  hoveredSceneId,
  showPreviewOverlay,
  previewOpacity,
  activeOverlay,
  showSegOverlay,
  segOpacity,
  hasAoi,
  aoiGeometry,
  onAoiChange,
  onDrawModeChange,
  onClearAoi,
  onSelectLocation,
  onMapCenterChange,
  onMapZoomChange,
  bottomOverlaySlot,
  visualQuality = "balanced",
  isProcessing = false,
}: MapWorkspaceProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const drawRef = useRef<TerraDraw | null>(null);
  const [mapReady, setMapReady] = useState(false);
  const [earthVisible, setEarthVisible] = useState(false);

  const [cursorCoords, setCursorCoords] = useState<{ lat: number; lng: number }>({
    lat: 52.52,
    lng: 13.405,
  });
  const [zoom, setZoom] = useState(10.0);

  // Per-basemap automatic fallback tracking
  const [fallbackModes, setFallbackModes] = useState<Record<BasemapId, boolean>>({
    dark: false,
    light: false,
    satellite: false,
  });
  const [basemapNotice, setBasemapNotice] = useState<{
    severity: "warning" | "error";
    message: string;
  } | null>(null);

  const activeBasemapRef = useRef<BasemapId>(basemap);
  activeBasemapRef.current = basemap;

  const activeProjectionRef = useRef<"globe" | "mercator">(projection);
  activeProjectionRef.current = projection;

  const fallbackModesRef = useRef(fallbackModes);
  fallbackModesRef.current = fallbackModes;

  const tileErrorCountsRef = useRef<Record<string, number>>({});
  const userInteractedRef = useRef(false);

  // Keep latest callbacks in refs to avoid tearing down MapLibre on prop updates
  const onAoiChangeRef = useRef(onAoiChange);
  const onDrawModeChangeRef = useRef(onDrawModeChange);
  onAoiChangeRef.current = onAoiChange;
  onDrawModeChangeRef.current = onDrawModeChange;

  const syncBasemapVisibility = useCallback(
    (map: maplibregl.Map, activeMode: BasemapId, useFallback: boolean) => {
      const config = BASEMAP_REGISTRY[activeMode];
      const visibleLayers = new Set(
        useFallback ? [config.fallbackLayerId] : config.primaryLayerIds
      );
      ALL_BASEMAP_LAYER_IDS.forEach((layerId) => {
        if (map.getLayer(layerId)) {
          map.setLayoutProperty(
            layerId,
            "visibility",
            visibleLayers.has(layerId) ? "visible" : "none"
          );
        }
      });
    },
    []
  );

  // Initialize MapLibre + Terra Draw once
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: buildInitialMapStyle(
        activeBasemapRef.current,
        activeProjectionRef.current
      ),
      center: [16, 26], // Planetary Earth globe view
      zoom: 2.3,
      maxTileCacheSize: 512,
      fadeDuration: 150,
      canvasContextAttributes: { alpha: true },
      attributionControl: { compact: false },
    });

    const suspendIdleRotation = () => {
      userInteractedRef.current = true;
    };
    map.on("mousedown", suspendIdleRotation);
    map.on("touchstart", suspendIdleRotation);
    map.on("wheel", suspendIdleRotation);
    map.on("dragstart", suspendIdleRotation);
    map.on("zoomstart", suspendIdleRotation);

    // Safety reveal timeout so slow tile providers never block the workspace
    const revealTimer = window.setTimeout(() => {
      setEarthVisible(true);
    }, 2600);
    map.once("idle", () => {
      window.clearTimeout(revealTimer);
      setEarthVisible(true);
    });

    map.addControl(
      new maplibregl.NavigationControl({ showCompass: true }),
      "bottom-right"
    );
    map.addControl(
      new maplibregl.ScaleControl({ maxWidth: 120, unit: "metric" }),
      "bottom-right"
    );

    map.on("mousemove", (e) => {
      setCursorCoords({ lat: e.lngLat.lat, lng: e.lngLat.lng });
    });

    map.on("zoom", () => {
      setZoom(map.getZoom());
    });

    // Automatic basemap failover on primary tile errors
    map.on("error", (event: maplibregl.ErrorEvent & { sourceId?: string }) => {
      const sourceId = event?.sourceId;
      if (!sourceId) return;

      const currentMode = activeBasemapRef.current;
      const cfg = BASEMAP_REGISTRY[currentMode];
      const baseSourceId = cfg.primarySourceIds[0];

      // Handle primary base tile failure -> trigger automatic fallback to OpenStreetMap
      if (sourceId === baseSourceId && !fallbackModesRef.current[currentMode]) {
        const nextCount = (tileErrorCountsRef.current[sourceId] || 0) + 1;
        tileErrorCountsRef.current[sourceId] = nextCount;
        const status = (event.error as { status?: number } | undefined)?.status;
        const isAuthOrServerError =
          status === 401 || status === 403 || status === 429 || (status != null && status >= 500);

        if (isAuthOrServerError || nextCount >= 2) {
          console.warn(
            `[SatQuery Map] Primary basemap source "${sourceId}" failed (status=${status ?? "network"}, count=${nextCount}). Switching to "${cfg.fallbackProviderName}".`
          );
          setFallbackModes((prev) => ({ ...prev, [currentMode]: true }));
          setBasemapNotice({
            severity: "warning",
            message: `${cfg.providerName} unavailable — automatically switched to ${cfg.fallbackProviderName}.`,
          });
        }
        return;
      }

      // Handle fallback source also failing
      if (
        sourceId === cfg.fallbackSourceId &&
        fallbackModesRef.current[currentMode]
      ) {
        const nextCount = (tileErrorCountsRef.current[sourceId] || 0) + 1;
        tileErrorCountsRef.current[sourceId] = nextCount;
        if (nextCount >= 2) {
          setBasemapNotice({
            severity: "error",
            message:
              "Basemap tiles are currently unreachable from both primary and fallback providers. Verify network connectivity.",
          });
        }
      }
    });

    map.on("load", () => {
      try {
        map.setProjection({ type: activeProjectionRef.current });
        map.setSky({
          "sky-color": "rgba(5, 8, 14, 0.0)",
          "horizon-color": "#8BD8F7",
          "sky-horizon-blend": 0.45,
          "atmosphere-blend": 0.78,
          "horizon-fog-blend": 0.55,
        });
      } catch {
        // Fallback gracefully to planar projection if WebGL environment restricts globe
      }

      // Scene footprint overlay layers (below Terra Draw layers)
      map.addSource("scene-footprints", {
        type: "geojson",
        data: EMPTY_FC,
      });
      map.addLayer({
        id: "scene-footprints-line",
        type: "line",
        source: "scene-footprints",
        paint: {
          "line-color": "#64748b",
          "line-width": 1,
          "line-opacity": 0.5,
        },
      });

      map.addSource("scene-highlight", {
        type: "geojson",
        data: EMPTY_FC,
      });
      map.addLayer({
        id: "scene-highlight-fill",
        type: "fill",
        source: "scene-highlight",
        paint: {
          "fill-color": "#38bdf8",
          "fill-opacity": 0.1,
        },
      });
      map.addLayer({
        id: "scene-highlight-line",
        type: "line",
        source: "scene-highlight",
        paint: {
          "line-color": "#38bdf8",
          "line-width": 2,
          "line-dasharray": [3, 2],
        },
      });

      // Initialize Terra Draw on MapLibre
      const draw = new TerraDraw({
        adapter: new TerraDrawMapLibreGLAdapter({ map }),
        modes: [
          new TerraDrawPolygonMode({
            styles: {
              fillColor: "#8BD8F7",
              fillOpacity: 0.18,
              outlineColor: "#8BD8F7",
              outlineWidth: 2.5,
              closingPointColor: "#EAF2F8",
              closingPointWidth: 5,
              closingPointOutlineColor: "#05080E",
              closingPointOutlineWidth: 1.5,
            },
          }),
          new TerraDrawSelectMode({
            flags: {
              polygon: {
                feature: {
                  draggable: true,
                  coordinates: {
                    midpoints: true,
                    draggable: true,
                    deletable: true,
                  },
                },
              },
            },
            styles: {
              selectedPolygonColor: "#8BD8F7",
              selectedPolygonFillOpacity: 0.22,
              selectedPolygonOutlineColor: "#EAF2F8",
              selectedPolygonOutlineWidth: 2.5,
              selectionPointColor: "#EAF2F8",
              selectionPointWidth: 5,
              selectionPointOutlineColor: "#8BD8F7",
              selectionPointOutlineWidth: 2,
              midPointColor: "#8BD8F7",
              midPointWidth: 3.5,
              midPointOutlineColor: "#05080E",
              midPointOutlineWidth: 1.5,
            },
          }),
        ],
      });

      draw.start();
      draw.setMode("static");

      // Sync drawn/edited polygon cleanly (single AOI policy)
      draw.on("finish", (finishedId) => {
        const snapshot = draw.getSnapshot();
        const polygons = snapshot.filter(
          (f) => f.geometry.type === "Polygon" && f.properties?.mode === "polygon"
        );
        const target =
          polygons.find((p) => p.id === finishedId) || polygons[polygons.length - 1];

        const toRemove = polygons
          .filter((p) => target && p.id !== target.id && p.id !== undefined)
          .map((p) => p.id as string);
        if (toRemove.length > 0) {
          draw.removeFeatures(toRemove);
        }

        if (target && target.geometry.type === "Polygon") {
          onAoiChangeRef.current(target.geometry as AOIGeometry);
          draw.setMode("select");
          onDrawModeChangeRef.current("select");
        }
      });

      draw.on("change", (_ids, type) => {
        if (type === "update" || type === "delete") {
          const snapshot = draw.getSnapshot();
          const poly = snapshot.find(
            (f) => f.geometry.type === "Polygon" && f.properties?.mode === "polygon"
          );
          if (poly && poly.geometry.type === "Polygon") {
            onAoiChangeRef.current(poly.geometry as AOIGeometry);
          } else if (type === "delete") {
            onAoiChangeRef.current(null);
          }
        }
      });

      drawRef.current = draw;
      setMapReady(true);
    });

    mapRef.current = map;

    return () => {
      window.clearTimeout(revealTimer);
      try {
        drawRef.current?.stop();
      } catch {
        // Ignore teardown race
      }
      drawRef.current = null;
      map.remove();
      mapRef.current = null;
      setMapReady(false);
    };
  }, []);

  // Switch basemap visibility instantaneously without resetting Terra Draw or AOI
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    const useFallback = fallbackModes[basemap];
    syncBasemapVisibility(map, basemap, useFallback);

    const cfg = BASEMAP_REGISTRY[basemap];
    if (useFallback) {
      setBasemapNotice({
        severity: "warning",
        message: `${cfg.providerName} unavailable — showing ${cfg.fallbackProviderName}.`,
      });
    } else {
      setBasemapNotice(null);
    }
  }, [basemap, fallbackModes, mapReady, syncBasemapVisibility]);

  const handleRetryPrimaryBasemap = useCallback(() => {
    const cfg = BASEMAP_REGISTRY[basemap];
    cfg.primarySourceIds.forEach((id) => {
      tileErrorCountsRef.current[id] = 0;
    });
    tileErrorCountsRef.current[cfg.fallbackSourceId] = 0;
    setFallbackModes((prev) => ({ ...prev, [basemap]: false }));
    setBasemapNotice(null);
  }, [basemap]);

  // Sync Globe / Planar Map projection smoothly without losing AOI or layers
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    try {
      map.setProjection({ type: projection });
    } catch {
      // Graceful fallback
    }
  }, [projection, mapReady]);

  // Sync Terra Draw mode
  useEffect(() => {
    const draw = drawRef.current;
    if (!draw || !mapReady) return;
    try {
      draw.setMode(drawMode);
    } catch {
      // Ignore if mode already set
    }
    const canvas = mapRef.current?.getCanvas();
    if (canvas) {
      canvas.style.cursor = drawMode === "polygon" ? "crosshair" : "";
    }
  }, [drawMode, mapReady]);

  // Clear AOI on signal
  useEffect(() => {
    if (clearAoiSignal === 0) return;
    const draw = drawRef.current;
    if (!draw || !mapReady) return;
    draw.clear();
    draw.setMode("static");
  }, [clearAoiSignal, mapReady]);

  // Fly to searched location
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !flyToTarget) return;
    if (flyToTarget.bbox) {
      const [w, s, e, n] = flyToTarget.bbox;
      map.fitBounds(
        [
          [w, s],
          [e, n],
        ],
        { padding: 64, maxZoom: 12, duration: 900 }
      );
    } else {
      map.flyTo({
        center: [flyToTarget.lon, flyToTarget.lat],
        zoom: 11,
        duration: 900,
      });
    }
  }, [flyToTarget, mapReady]);

  // Render scene footprints & highlighted/selected footprint
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;

    const allSource = map.getSource("scene-footprints") as
      | maplibregl.GeoJSONSource
      | undefined;
    if (allSource) {
      const features: GeoJSON.Feature[] = scenes
        .filter((s) => s.geometry)
        .map((s) => ({
          type: "Feature",
          properties: { scene_id: s.scene_id },
          geometry: s.geometry as unknown as GeoJSON.Geometry,
        }));
      allSource.setData({ type: "FeatureCollection", features });
    }

    const activeId = hoveredSceneId || selectedScene?.scene_id || null;
    const activeScene = scenes.find((s) => s.scene_id === activeId) || selectedScene;
    const hlSource = map.getSource("scene-highlight") as
      | maplibregl.GeoJSONSource
      | undefined;
    if (hlSource) {
      if (activeScene?.geometry) {
        hlSource.setData({
          type: "FeatureCollection",
          features: [
            {
              type: "Feature",
              properties: { scene_id: activeScene.scene_id },
              geometry: activeScene.geometry as unknown as GeoJSON.Geometry,
            },
          ],
        });
      } else {
        hlSource.setData(EMPTY_FC);
      }
    }
  }, [scenes, selectedScene, hoveredSceneId, mapReady]);

  // Render selected scene RGB preview image overlay onto its geographic bbox
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;

    const sourceId = "scene-preview-overlay-src";
    const layerId = "scene-preview-overlay-layer";

    const removeExisting = () => {
      if (map.getLayer(layerId)) map.removeLayer(layerId);
      if (map.getSource(sourceId)) map.removeSource(sourceId);
    };

    if (
      !showPreviewOverlay ||
      !selectedScene?.preview.thumbnail_url ||
      !selectedScene?.bbox
    ) {
      removeExisting();
      return;
    }

    const [west, south, east, north] = selectedScene.bbox;
    const coordinates: [
      [number, number],
      [number, number],
      [number, number],
      [number, number]
    ] = [
      [west, north],
      [east, north],
      [east, south],
      [west, south],
    ];

    removeExisting();
    map.addSource(sourceId, {
      type: "image",
      url: selectedScene.preview.thumbnail_url,
      coordinates,
    });

    const beforeId = map.getLayer("scene-highlight-fill")
      ? "scene-highlight-fill"
      : undefined;
    map.addLayer(
      {
        id: layerId,
        type: "raster",
        source: sourceId,
        paint: {
          "raster-opacity": previewOpacity,
          "raster-fade-duration": 150,
        },
      },
      beforeId
    );
  }, [showPreviewOverlay, selectedScene, mapReady]);

  // Update preview opacity smoothly without recreating image source
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    if (map.getLayer("scene-preview-overlay-layer")) {
      map.setPaintProperty(
        "scene-preview-overlay-layer",
        "raster-opacity",
        previewOpacity
      );
    }
  }, [previewOpacity, mapReady]);

  // Render active georeferenced analytical overlay (segmentation, highlight, NDVI/NDWI/NDBI, or change)
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;

    const sourceId = "segmentation-overlay-src";
    const layerId = "segmentation-overlay-layer";

    const removeExisting = () => {
      if (map.getLayer(layerId)) map.removeLayer(layerId);
      if (map.getSource(sourceId)) map.removeSource(sourceId);
    };

    if (!showSegOverlay || !activeOverlay) {
      removeExisting();
      return;
    }

    removeExisting();
    map.addSource(sourceId, {
      type: "image",
      url: activeOverlay.url,
      coordinates: activeOverlay.coordinates,
    });

    const beforeId = map.getLayer("scene-highlight-line")
      ? "scene-highlight-line"
      : undefined;
    map.addLayer(
      {
        id: layerId,
        type: "raster",
        source: sourceId,
        paint: {
          "raster-opacity": segOpacity,
          "raster-resampling": "nearest",
          "raster-fade-duration": 100,
        },
      },
      beforeId
    );
  }, [showSegOverlay, activeOverlay, mapReady]);

  // Render programmatic AOI polygon outline cleanly on the map (for default area / reopened examples)
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    const srcId = "programmatic-aoi-src";
    const fillId = "programmatic-aoi-fill";
    const lineId = "programmatic-aoi-line";

    const data: GeoJSON.FeatureCollection = aoiGeometry
      ? {
          type: "FeatureCollection",
          features: [
            {
              type: "Feature",
              properties: {},
              geometry: aoiGeometry as unknown as GeoJSON.Geometry,
            },
          ],
        }
      : EMPTY_FC;

    const existing = map.getSource(srcId) as maplibregl.GeoJSONSource | undefined;
    if (existing) {
      existing.setData(data);
    } else {
      map.addSource(srcId, { type: "geojson", data });
      map.addLayer({
        id: fillId,
        type: "fill",
        source: srcId,
        paint: {
          "fill-color": "#8BD8F7",
          "fill-opacity": 0.08,
        },
      });
      map.addLayer({
        id: lineId,
        type: "line",
        source: srcId,
        paint: {
          "line-color": "#8BD8F7",
          "line-width": 2,
          "line-dasharray": [3, 2],
        },
      });
    }
  }, [aoiGeometry, mapReady]);

  // Track map center & zoom smoothly when user pans/zooms for unnamed-region exploration
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    const handleMoveEnd = () => {
      const c = map.getCenter();
      onMapCenterChange?.({ lat: c.lat, lon: c.lng });
      onMapZoomChange?.(map.getZoom());
    };
    map.on("moveend", handleMoveEnd);
    return () => {
      map.off("moveend", handleMoveEnd);
    };
  }, [mapReady, onMapCenterChange, onMapZoomChange]);

  // Update segmentation overlay opacity smoothly
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    if (map.getLayer("segmentation-overlay-layer")) {
      map.setPaintProperty(
        "segmentation-overlay-layer",
        "raster-opacity",
        segOpacity
      );
    }
  }, [segOpacity, mapReady]);

  // Intelligent idle globe rotation: pauses immediately on any interaction or active workflow
  useEffect(() => {
    const map = mapRef.current;
    if (
      !map ||
      !mapReady ||
      !earthVisible ||
      projection !== "globe" ||
      (visualQuality !== "cinematic" && visualQuality !== "balanced") ||
      hasAoi ||
      selectedScene !== null ||
      activeOverlay !== null ||
      isProcessing ||
      drawMode !== "static" ||
      userInteractedRef.current
    ) {
      return;
    }

    let rafId = 0;
    let lastTs = performance.now();
    const rotate = (now: number) => {
      if (userInteractedRef.current || document.hidden) {
        rafId = 0;
        return;
      }
      const dt = Math.min(64, now - lastTs);
      lastTs = now;
      const center = map.getCenter();
      map.jumpTo({
        center: [((center.lng + dt * 0.0022 + 180) % 360) - 180, center.lat],
      });
      rafId = window.requestAnimationFrame(rotate);
    };
    rafId = window.requestAnimationFrame(rotate);

    return () => {
      if (rafId) window.cancelAnimationFrame(rafId);
    };
  }, [
    mapReady,
    earthVisible,
    projection,
    visualQuality,
    hasAoi,
    selectedScene,
    activeOverlay,
    isProcessing,
    drawMode,
  ]);

  const activeProviderConfig = BASEMAP_REGISTRY[basemap];
  const isFallbackActive = fallbackModes[basemap];

  return (
    <main className="relative flex-1 h-full bg-[#05080E] overflow-hidden">
      {/* Living Deep-Space Environment (non-interactive, behind MapLibre 3D globe) */}
      <OrbitalSpaceBackdrop
        quality={visualQuality}
        active={projection === "globe"}
      />

      {/* MapLibre GL Canvas */}
      <div
        ref={containerRef}
        className={`relative z-10 w-full h-full transition-opacity duration-500 ${
          earthVisible ? "opacity-100" : "opacity-0"
        }`}
      />

      {/* Truthful Analytical Processing Indicator (mirrors real backend execution) */}
      {isProcessing && (
        <div
          role="status"
          className="pointer-events-none absolute top-16 left-1/2 -translate-x-1/2 z-20 px-3.5 py-1.5 rounded-full bg-[#0B1420]/92 border border-[#8BD8F7]/45 text-[11px] font-mono text-[#EAF2F8] shadow-lg flex items-center gap-2"
        >
          <span className="w-2 h-2 rounded-full bg-[#8BD8F7] animate-ping" />
          <span>Acquiring &amp; processing satellite observation…</span>
        </div>
      )}

      {/* Branded Globe Initialization Curtain (eliminates flat grey -> empty globe flash) */}
      <div
        aria-hidden={earthVisible}
        className={`absolute inset-0 z-30 bg-[#04070D] flex flex-col items-center justify-center gap-4 transition-opacity duration-500 ${
          earthVisible ? "opacity-0 pointer-events-none" : "opacity-100"
        }`}
      >
        <SatQueryLogo size={36} showWordmark />
        <div className="flex items-center gap-2 font-mono text-xs text-[#8BD8F7]">
          <span className="w-2 h-2 rounded-full bg-[#8BD8F7] animate-pulse" />
          <span>Preparing interactive Earth…</span>
        </div>
      </div>

      {/* Top Floating Controls: cleanly stacked on mobile (<640px), left/right on desktop */}
      <div className="absolute top-3 inset-x-3 z-20 pointer-events-none flex flex-col sm:flex-row sm:items-start sm:justify-between gap-2">
        {/* Location Search & Active Analytical Layer Pill */}
        <div className="pointer-events-auto flex flex-col gap-2 min-w-0">
          <LocationSearchBar onSelectLocation={onSelectLocation} />
          {workspaceMode === "advanced" && showSegOverlay && activeOverlay && (
            <div className="px-2.5 py-1 rounded-md bg-[#0C1520]/92 backdrop-blur-md border border-[#79CFE5]/35 text-[11px] font-mono text-[#E9F0F6] shadow-md max-w-xs truncate">
              Layer: {activeOverlay.label}
            </div>
          )}
        </div>

        {/* Compact AOI Draw Toolbar (always shown in Advanced, or in Explore only when actively drawing/editing) */}
        {(workspaceMode === "advanced" || drawMode !== "static") && (
          <div className="pointer-events-auto flex flex-col items-start sm:items-end gap-2 shrink-0">
            <div className="flex items-center bg-[#0C1520]/94 backdrop-blur-md border border-[#79CFE5]/20 rounded-md p-1 shadow-lg gap-1">
              <button
                type="button"
                onClick={() =>
                  onDrawModeChange(drawMode === "polygon" ? "static" : "polygon")
                }
                className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded text-xs font-medium transition-colors cursor-pointer ${
                  drawMode === "polygon"
                    ? "bg-[#79CFE5] text-[#030609]"
                    : "text-[#E9F0F6] hover:bg-[#79CFE5]/15"
                }`}
                title={
                  workspaceMode === "explore"
                    ? "Select area on map"
                    : "Draw polygon Area of Interest"
                }
              >
                <Pentagon className="w-3.5 h-3.5" />
                <span>
                  {drawMode === "polygon"
                    ? "Cancel"
                    : workspaceMode === "explore"
                    ? "Select area"
                    : "Draw AOI"}
                </span>
              </button>

              <button
                type="button"
                disabled={!hasAoi}
                onClick={() =>
                  onDrawModeChange(drawMode === "select" ? "static" : "select")
                }
                className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded text-xs font-medium transition-colors ${
                  drawMode === "select"
                    ? "bg-[#8BD8F7]/20 text-[#8BD8F7] border border-[#8BD8F7]/50 cursor-pointer"
                    : hasAoi
                    ? "text-slate-200 hover:bg-slate-700/50 cursor-pointer"
                    : "text-slate-500 cursor-not-allowed"
                }`}
                title={
                  drawMode === "select"
                    ? "Confirm boundary"
                    : workspaceMode === "explore"
                    ? "Adjust boundary"
                    : "Edit AOI polygon vertices"
                }
              >
                <Edit3 className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">
                  {drawMode === "select"
                    ? "Confirm"
                    : workspaceMode === "explore"
                    ? "Adjust boundary"
                    : "Edit"}
                </span>
              </button>

              <button
                type="button"
                disabled={!hasAoi}
                onClick={onClearAoi}
                className={`flex items-center gap-1.5 px-2 py-1.5 rounded text-xs font-medium transition-colors ${
                  hasAoi
                    ? "text-slate-300 hover:text-rose-300 hover:bg-rose-950/40 cursor-pointer"
                    : "text-slate-600 cursor-not-allowed"
                }`}
                title={workspaceMode === "explore" ? "Clear area" : "Delete AOI"}
                aria-label={workspaceMode === "explore" ? "Clear area" : "Delete AOI"}
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>

            {drawMode === "polygon" && (
              <div className="px-3 py-1.5 rounded bg-[#0B1420]/92 border border-[#8BD8F7]/40 text-[11px] text-[#EAF2F8] shadow-md">
                Click map to place vertices · Click starting point to close polygon
              </div>
            )}
            {drawMode === "select" && hasAoi && (
              <div className="px-3 py-1.5 rounded bg-[#0C1520]/92 border border-[#79CFE5]/25 text-[11px] text-[#E9F0F6] shadow-md">
                Click polygon to drag vertices or move AOI
              </div>
            )}
          </div>
        )}
      </div>

      {/* Automatic Fallback / Tile Error Banner */}
      {basemapNotice && (
        <div
          role="status"
          className={`absolute bottom-20 left-3 z-20 max-w-md flex items-center gap-2.5 px-3 py-2 rounded-md backdrop-blur-md border text-[11px] shadow-lg ${
            basemapNotice.severity === "error"
              ? "bg-rose-950/90 border-rose-500/45 text-rose-100"
              : "bg-[#0d182b]/95 border-amber-500/45 text-amber-200"
          }`}
        >
          <AlertTriangle className="w-3.5 h-3.5 shrink-0 text-amber-400" />
          <span className="leading-snug">{basemapNotice.message}</span>
          <button
            type="button"
            onClick={handleRetryPrimaryBasemap}
            className="ml-1 px-2 py-0.5 rounded bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/40 text-amber-200 flex items-center gap-1 shrink-0 cursor-pointer"
          >
            <RefreshCw className="w-3 h-3" />
            <span>Retry</span>
          </button>
        </div>
      )}

      {/* Floating Bottom Natural Language Bar Slot */}
      {bottomOverlaySlot && (
        <div className="absolute bottom-14 sm:bottom-12 inset-x-3 sm:inset-x-6 z-20 pointer-events-none flex justify-center">
          {bottomOverlaySlot}
        </div>
      )}

      {/* Bottom-Left: Visual Basemap Attribution & Coordinates (Scientific data comes from Sentinel-1/2 scenes) */}
      <div className="hidden xl:flex absolute bottom-2.5 left-3 z-20 items-center gap-2 px-2.5 py-1 rounded-lg bg-[#0B1420]/90 backdrop-blur-md border border-[#263543] text-[10.5px] font-mono text-[#A1B3C5] shadow-md pointer-events-none select-none">
        {workspaceMode === "advanced" && (
          <>
            <span className="flex items-center gap-1.5 text-[#8BD8F7]">
              <Crosshair className="w-3 h-3" />
              <span>
                {cursorCoords.lat.toFixed(4)}°, {cursorCoords.lng.toFixed(4)}°
              </span>
            </span>
            <span className="text-[#263543]">|</span>
            <span>Z {zoom.toFixed(1)}</span>
            <span className="text-[#263543]">|</span>
          </>
        )}
        <span className="text-[#A1B3C5]">
          Visual basemap:{" "}
          {isFallbackActive
            ? activeProviderConfig.fallbackProviderName
            : activeProviderConfig.providerName}
        </span>
      </div>
    </main>
  );
}
