"use client";

import dynamic from "next/dynamic";
import { Compass, Layers, SlidersHorizontal, Sparkles } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { SceneInspector } from "@/components/SceneInspector";
import { SearchSidebar } from "@/components/SearchSidebar";
import { TopBar, type MapProjectionMode, type WorkspaceMode } from "@/components/TopBar";
import type { OrbitStage } from "@/components/ui/OrbitPrimitives";
import { AskEarthBar } from "@/components/workspace/AskEarthBar";
import {
  ExplorePanel,
  type ExploreDiscoveryAction,
  type ExploreObjectiveId,
} from "@/components/workspace/ExplorePanel";
import { GuidedTour } from "@/components/workspace/GuidedTour";
import {
  HumanResultPanel,
  type ActiveResultKind,
} from "@/components/workspace/HumanResultPanel";
import { trackOrbitEvent } from "@/lib/analytics";
import {
  detectDefaultVisualQuality,
  saveVisualQuality,
  type VisualQualityMode,
} from "@/lib/visualQuality";
import {
  buildDefaultExplorationPolygon,
  computeLocalAOIMetrics,
  validateLocalAOI,
} from "@/lib/aoi";
import {
  createSavedRegion,
  fetchCurrentUser,
  fetchSavedRegions,
} from "@/lib/authApi";
import {
  APIError,
  compareTemporalObservations,
  computeSpectralIndex,
  executeNLQuery,
  fetchAnalysisById,
  fetchAnalysisHistory,
  fetchCollections,
  fetchFusionById,
  fetchFusionHistory,
  fetchHealth,
  fetchModelBaseline,
  fetchSARById,
  fetchSARHistory,
  runOpticalSARFusion,
  runSARAnalysis,
  runSegmentationAnalysis,
  searchSARScenes,
  searchScenes,
} from "@/lib/api";
import type {
  ActiveMapOverlay,
  AnalysisHistoryItem,
  AnalysisRunResponse,
  AOIGeometry,
  AOIMetrics,
  BasemapId,
  CollectionInfo,
  ConversationTurn,
  DrawMode,
  GeocodeResult,
  HealthResponse,
  LockedModelBaseline,
  MultimodalFusionResponse,
  MultimodalHistoryItem,
  NLQueryResponse,
  ObservationMode,
  SARAnalysisResponse,
  SARHistoryItem,
  SARSceneResult,
  SARSearchResponse,
  SceneResult,
  SceneSearchResponse,
  SortOption,
  SpectralIndexResponse,
  SpectralIndexType,
  TemporalCompareResponse,
} from "@/types/geospatial";

const MapWorkspace = dynamic(
  () => import("@/components/MapWorkspace").then((mod) => mod.MapWorkspace),
  {
    ssr: false,
    loading: () => (
      <div className="flex-1 h-full bg-[#030609] flex items-center justify-center text-xs font-mono text-[#9EB0C2]">
        Initializing WebGL map engine…
      </div>
    ),
  }
);

function isoDaysAgo(days: number): string {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() - days);
  return d.toISOString().slice(0, 10);
}

export default function WorkspacePage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [collections, setCollections] = useState<CollectionInfo[]>([]);
  const [baseline, setBaseline] = useState<LockedModelBaseline | null>(null);
  const [historyItems, setHistoryItems] = useState<AnalysisHistoryItem[]>([]);
  const [sarHistoryItems, setSarHistoryItems] = useState<SARHistoryItem[]>([]);
  const [fusionHistoryItems, setFusionHistoryItems] = useState<
    MultimodalHistoryItem[]
  >([]);

  const [workspaceMode, setWorkspaceMode] = useState<WorkspaceMode>("explore");
  const [visualQuality, setVisualQuality] =
    useState<VisualQualityMode>("balanced");
  const [activeObjective, setActiveObjective] =
    useState<ExploreObjectiveId | null>("environmental");
  const [activeResultKind, setActiveResultKind] =
    useState<ActiveResultKind>("segmentation");
  const [isExampleRecord, setIsExampleRecord] = useState(false);
  const [processingStage, setProcessingStage] = useState<OrbitStage | null>(null);
  const [processingDetail, setProcessingDetail] = useState<string | null>(null);
  const [exploreError, setExploreError] = useState<{
    message: string;
    suggestion?: string;
  } | null>(null);
  const [currentLocationName, setCurrentLocationName] = useState<string | null>(
    null
  );
  const [mapCenter, setMapCenter] = useState<{ lat: number; lon: number }>({
    lat: 26,
    lon: 16,
  });
  const [mapZoom, setMapZoom] = useState<number>(2.3);
  const [pendingQuestion, setPendingQuestion] = useState<{
    query: string;
    needs: "location" | "area";
  } | null>(null);
  const [regionSavedNotice, setRegionSavedNotice] = useState<string | null>(null);
  const [mapProjection, setMapProjection] = useState<MapProjectionMode>("globe");
  const [showGuidedTour, setShowGuidedTour] = useState(false);
  const cancelExploreRef = useRef(false);
  const exploreReqSeqRef = useRef(0);

  const [basemap, setBasemap] = useState<BasemapId>("satellite");
  const [observationMode, setObservationMode] =
    useState<ObservationMode>("optical");
  const [activeTab, setActiveTab] = useState<"query" | "scenes" | "history">("query");
  const [drawMode, setDrawMode] = useState<DrawMode>("static");
  const [clearAoiSignal, setClearAoiSignal] = useState(0);
  const [mobileLeftOpen, setMobileLeftOpen] = useState(false);
  const [desktopLeftOpen, setDesktopLeftOpen] = useState(true);

  const dismissGuidedTour = useCallback(() => {
    setShowGuidedTour(false);
    try {
      window.localStorage.setItem("satquery_orbit_tour_seen", "1");
    } catch {
      // Ignore
    }
  }, []);

  const [aoiGeometry, setAoiGeometry] = useState<AOIGeometry | null>(null);
  const [aoiMetrics, setAoiMetrics] = useState<AOIMetrics | null>(null);

  const [startDate, setStartDate] = useState<string>(() => isoDaysAgo(180));
  const [endDate, setEndDate] = useState<string>(() => isoDaysAgo(0));
  const [maxCloudCover, setMaxCloudCover] = useState<number>(20);
  const [collection, setCollection] = useState<string>("sentinel-2-l1c");
  const [sortBy, setSortBy] = useState<SortOption>("balanced");

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [searchResponse, setSearchResponse] = useState<SceneSearchResponse | null>(
    null
  );
  const [sarSearchResponse, setSarSearchResponse] =
    useState<SARSearchResponse | null>(null);

  const [selectedScene, setSelectedScene] = useState<SceneResult | null>(null);
  const [selectedSarScene, setSelectedSarScene] =
    useState<SARSceneResult | null>(null);
  const [hoveredSceneId, setHoveredSceneId] = useState<string | null>(null);
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [inspectorMode, setInspectorMode] = useState<
    "scene" | "intelligence" | "baseline"
  >("scene");

  const [showPreviewOverlay, setShowPreviewOverlay] = useState(false);
  const [previewOpacity, setPreviewOpacity] = useState(0.8);

  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [analysisResult, setAnalysisResult] = useState<AnalysisRunResponse | null>(
    null
  );
  const [highlightedClassId, setHighlightedClassId] = useState<number | null>(null);
  const [activeOverlay, setActiveOverlay] = useState<ActiveMapOverlay | null>(null);
  const [showSegOverlay, setShowSegOverlay] = useState(true);
  const [segOpacity, setSegOpacity] = useState(0.78);

  // Intelligence / NLQ / Spectral Index / Temporal / SAR / Fusion state
  const [nlqLoading, setNlqLoading] = useState(false);
  const [nlqError, setNlqError] = useState<string | null>(null);
  const [nlqResponse, setNlqResponse] = useState<NLQueryResponse | null>(null);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [conversationHistory, setConversationHistory] = useState<
    ConversationTurn[]
  >([]);
  const [spectralResult, setSpectralResult] = useState<SpectralIndexResponse | null>(
    null
  );
  const [temporalResult, setTemporalResult] = useState<TemporalCompareResponse | null>(
    null
  );
  const [sarResult, setSarResult] = useState<SARAnalysisResponse | null>(null);
  const [fusionResult, setFusionResult] =
    useState<MultimodalFusionResponse | null>(null);

  const [flyToTarget, setFlyToTarget] = useState<{
    lat: number;
    lon: number;
    bbox?: [number, number, number, number] | null;
    nonce: number;
  } | null>(null);

  const refreshHistory = useCallback(() => {
    fetchAnalysisHistory(25).then(setHistoryItems).catch(() => {});
    fetchSARHistory(15).then(setSarHistoryItems).catch(() => {});
    fetchFusionHistory(15).then(setFusionHistoryItems).catch(() => {});
  }, []);

  // Bootstrap API metadata & persisted history on mount
  useEffect(() => {
    fetchHealth().then(setHealth).catch(() => setHealth(null));
    fetchCollections().then(setCollections).catch(() => setCollections([]));
    fetchModelBaseline().then(setBaseline).catch(() => setBaseline(null));
    refreshHistory();
  }, [refreshHistory]);

  // Support URL deep-linking (?mode=studio, ?region=<id>, ?analysis=<id>)
  useEffect(() => {
    setVisualQuality(detectDefaultVisualQuality());
    trackOrbitEvent("workspace_launch");
    try {
      const params = new URLSearchParams(window.location.search);
      if (params.get("mode") === "studio") {
        setWorkspaceMode("advanced");
      }
      const objParam = params.get("objective");
      if (
        objParam === "agriculture" ||
        objParam === "water" ||
        objParam === "urban" ||
        objParam === "environmental" ||
        objParam === "disaster" ||
        objParam === "research"
      ) {
        setActiveObjective(objParam);
      }
      const regionId = params.get("region");
      if (regionId) {
        fetchSavedRegions()
          .then((resp) => {
            const match = resp.regions.find((r) => r.region_id === regionId);
            if (match) {
              const metrics = computeLocalAOIMetrics(match.aoi);
              setAoiGeometry(match.aoi);
              setAoiMetrics(metrics);
              setCurrentLocationName(match.name);
              setFlyToTarget({
                lat: metrics.centroid[1],
                lon: metrics.centroid[0],
                bbox: metrics.bbox,
                nonce: Date.now(),
              });
            }
          })
          .catch(() => {});
      }
      const analysisId = params.get("analysis");
      if (analysisId) {
        fetchAnalysisById(analysisId)
          .then((res) => {
            setAnalysisResult(res);
            setActiveOverlay({
              url: res.overlay_url,
              coordinates: res.overlay_coordinates_wgs84,
              label: `Persisted: ${res.acquisition_date} (${res.scene_id})`,
              kind: "segmentation",
            });
            setShowSegOverlay(true);
            setActiveResultKind("segmentation");
            setInspectorOpen(true);
            const c = res.overlay_coordinates_wgs84;
            const lons = c.map((p) => p[0]);
            const lats = c.map((p) => p[1]);
            const minLon = Math.min(...lons);
            const maxLon = Math.max(...lons);
            const minLat = Math.min(...lats);
            const maxLat = Math.max(...lats);
            setFlyToTarget({
              lat: (minLat + maxLat) / 2,
              lon: (minLon + maxLon) / 2,
              bbox: [minLon, minLat, maxLon, maxLat],
              nonce: Date.now(),
            });
          })
          .catch(() => {});
      }
    } catch {
      // Ignore
    }
  }, []);

  const handleAoiChange = useCallback((geom: AOIGeometry | null) => {
    setAoiGeometry(geom);
    setError(null);
    setExploreError(null);
    if (geom) {
      const metrics = computeLocalAOIMetrics(geom);
      setAoiMetrics(metrics);
      const errMsg = validateLocalAOI(metrics);
      if (errMsg) {
        setExploreError({
          message: errMsg,
          suggestion: "Adjust the boundary or click Explore this area (~12.25 km²).",
        });
      }
    } else {
      setAoiMetrics(null);
      setAnalysisResult(null);
      setActiveOverlay(null);
      setHighlightedClassId(null);
      setAnalysisError(null);
    }
  }, []);

  const handleClearAoi = useCallback(() => {
    exploreReqSeqRef.current += 1;
    setClearAoiSignal((n) => n + 1);
    setAoiGeometry(null);
    setAoiMetrics(null);
    setAnalysisResult(null);
    setActiveOverlay(null);
    setHighlightedClassId(null);
    setAnalysisError(null);
    setSpectralResult(null);
    setTemporalResult(null);
    setSarResult(null);
    setFusionResult(null);
    setNlqResponse(null);
    setInspectorOpen(false);
    setDrawMode("static");
    setError(null);
    setExploreError(null);
  }, []);

  const handleApplyDatePreset = useCallback((days: number) => {
    setStartDate(isoDaysAgo(days));
    setEndDate(isoDaysAgo(0));
  }, []);

  const executeSearch = useCallback(
    async (overrideSort?: SortOption) => {
      if (!aoiGeometry) {
        setError("Please draw an Area of Interest (AOI) polygon on the map first.");
        return;
      }
      if (new Date(startDate) > new Date(endDate)) {
        setError("Start date cannot be later than end date.");
        return;
      }

      setLoading(true);
      setError(null);
      try {
        const shouldSearchOptical =
          observationMode === "optical" || observationMode === "combined";
        const shouldSearchSar =
          observationMode === "sar" || observationMode === "combined";

        const [optRes, sarRes] = await Promise.all([
          shouldSearchOptical
            ? searchScenes({
                aoi: aoiGeometry,
                start_date: startDate,
                end_date: endDate,
                max_cloud_cover: maxCloudCover,
                collection,
                limit: 25,
                sort_by: overrideSort ?? sortBy,
              })
            : Promise.resolve(null),
          shouldSearchSar
            ? searchSARScenes({
                aoi: aoiGeometry,
                start_date: startDate,
                end_date: endDate,
                limit: 15,
              })
            : Promise.resolve(null),
        ]);

        if (optRes) {
          setSearchResponse(optRes);
          setAoiMetrics(optRes.aoi_metrics);
          if (optRes.scenes.length > 0) {
            setSelectedScene(optRes.scenes[0]);
            setInspectorMode("scene");
            setInspectorOpen(true);
            setShowPreviewOverlay(false);
            setAnalysisError(null);
          } else {
            setSelectedScene(null);
            setShowPreviewOverlay(false);
          }
        }
        if (sarRes) {
          setSarSearchResponse(sarRes);
          if (sarRes.scenes.length > 0) {
            setSelectedSarScene(sarRes.scenes[0]);
            if (observationMode === "sar") {
              setInspectorMode("intelligence");
              setInspectorOpen(true);
            }
          } else {
            setSelectedSarScene(null);
          }
        }
        setActiveTab("scenes");
      } catch (err) {
        setError(err instanceof Error ? err.message : "STAC catalog search failed.");
      } finally {
        setLoading(false);
      }
    },
    [
      aoiGeometry,
      startDate,
      endDate,
      maxCloudCover,
      collection,
      sortBy,
      observationMode,
    ]
  );

  const handleRunSegmentation = useCallback(async () => {
    if (!selectedScene || !aoiGeometry) return;
    setAnalysisLoading(true);
    setAnalysisError(null);
    try {
      const result = await runSegmentationAnalysis({
        scene_id: selectedScene.scene_id,
        collection: selectedScene.collection,
        aoi: aoiGeometry,
      });
      setAnalysisResult(result);
      setHighlightedClassId(null);
      setActiveOverlay({
        url: result.overlay_url,
        coordinates: result.overlay_coordinates_wgs84,
        label: `Predicted Land Cover (${result.acquisition_date})`,
        kind: "segmentation",
      });
      setShowSegOverlay(true);
      setShowPreviewOverlay(false);
      refreshHistory();
    } catch (err) {
      setAnalysisError(
        err instanceof APIError || err instanceof Error
          ? err.message
          : "Live segmentation failed."
      );
    } finally {
      setAnalysisLoading(false);
    }
  }, [selectedScene, aoiGeometry, refreshHistory]);

  const handleHighlightClass = useCallback(
    (classId: number | null) => {
      if (!analysisResult) return;
      setHighlightedClassId(classId);
      setShowSegOverlay(true);
      if (classId === null) {
        setActiveOverlay({
          url: analysisResult.overlay_url,
          coordinates: analysisResult.overlay_coordinates_wgs84,
          label: `Predicted Land Cover (${analysisResult.acquisition_date})`,
          kind: "segmentation",
        });
      } else {
        const cls = analysisResult.class_statistics.find((c) => c.class_id === classId);
        setActiveOverlay({
          url: `/api/v1/analysis/${analysisResult.analysis_id}/highlight/${classId}.png`,
          coordinates: analysisResult.overlay_coordinates_wgs84,
          label: `Highlighted: Predicted ${cls?.class_name ?? `Class ${classId}`}`,
          kind: "highlight",
        });
      }
    },
    [analysisResult]
  );

  const handleReopenAnalysis = useCallback(async (analysisId: string) => {
    try {
      const rec = await fetchAnalysisById(analysisId);
      setAnalysisResult(rec);
      setHighlightedClassId(null);
      if (rec.aoi_geojson) {
        setAoiGeometry(rec.aoi_geojson);
      }
      setAoiMetrics(rec.aoi_metrics);
      setActiveOverlay({
        url: rec.overlay_url,
        coordinates: rec.overlay_coordinates_wgs84,
        label: `Persisted: ${rec.acquisition_date} (${rec.scene_id})`,
        kind: "segmentation",
      });
      setShowSegOverlay(true);
      setInspectorMode("scene");
      setInspectorOpen(true);
      setMobileLeftOpen(false);
      setFlyToTarget({
        lat: rec.aoi_metrics.centroid[1],
        lon: rec.aoi_metrics.centroid[0],
        bbox: rec.aoi_metrics.bbox,
        nonce: Date.now(),
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reopen persisted analysis.");
    }
  }, []);

  const handleReopenSarAnalysis = useCallback(async (sarId: string) => {
    try {
      const rec = await fetchSARById(sarId);
      setSarResult(rec);
      setActiveOverlay({
        url: rec.overlay_url,
        coordinates: rec.overlay_corners,
        label: `Persisted SAR: ${rec.acquisition_date} (${rec.orbit_direction ?? "RTC"})`,
        kind: "sar",
      });
      setShowSegOverlay(true);
      setInspectorMode("intelligence");
      setInspectorOpen(true);
      setMobileLeftOpen(false);
      if (rec.overlay_corners && rec.overlay_corners.length === 4) {
        const lons = rec.overlay_corners.map((c) => c[0]);
        const lats = rec.overlay_corners.map((c) => c[1]);
        const minLon = Math.min(...lons);
        const maxLon = Math.max(...lons);
        const minLat = Math.min(...lats);
        const maxLat = Math.max(...lats);
        setFlyToTarget({
          lat: (minLat + maxLat) / 2,
          lon: (minLon + maxLon) / 2,
          bbox: [minLon, minLat, maxLon, maxLat],
          nonce: Date.now(),
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reopen SAR analysis.");
    }
  }, []);

  const handleReopenFusion = useCallback(async (fusionId: string) => {
    try {
      const rec = await fetchFusionById(fusionId);
      setFusionResult(rec);
      setActiveOverlay({
        url: rec.agreement_overlay_url,
        coordinates: rec.overlay_corners,
        label: `Persisted Fusion: S2 ${rec.optical_acquisition_date} + S1 ${rec.sar_acquisition_date}`,
        kind: "multimodal_fusion",
      });
      setShowSegOverlay(true);
      setInspectorMode("intelligence");
      setInspectorOpen(true);
      setMobileLeftOpen(false);
      if (rec.overlay_corners && rec.overlay_corners.length === 4) {
        const lons = rec.overlay_corners.map((c) => c[0]);
        const lats = rec.overlay_corners.map((c) => c[1]);
        const minLon = Math.min(...lons);
        const maxLon = Math.max(...lons);
        const minLat = Math.min(...lats);
        const maxLat = Math.max(...lats);
        setFlyToTarget({
          lat: (minLat + maxLat) / 2,
          lon: (minLon + maxLon) / 2,
          bbox: [minLon, minLat, maxLon, maxLat],
          nonce: Date.now(),
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reopen multimodal fusion.");
    }
  }, []);

  const handleAskQuery = useCallback(
    async (query: string, aoiOverride?: AOIGeometry | null) => {
      setNlqLoading(true);
      setNlqError(null);
      try {
        const resp = await executeNLQuery({
          query,
          conversation_id: conversationId,
          conversation_history: conversationHistory,
          observation_mode: observationMode,
          aoi: aoiOverride !== undefined ? aoiOverride : aoiGeometry,
          selected_scene_id: selectedScene?.scene_id ?? null,
          selected_collection: selectedScene?.collection ?? collection,
          selected_sar_scene_id: selectedSarScene?.scene_id ?? null,
          active_analysis_id: analysisResult?.analysis_id ?? null,
          active_sar_analysis_id: sarResult?.sar_analysis_id ?? null,
          active_fusion_id: fusionResult?.fusion_id ?? null,
          active_comparison_id: temporalResult?.comparison_id ?? null,
          available_scene_ids: (searchResponse?.scenes ?? []).map((s) => s.scene_id),
          available_sar_scene_ids: (sarSearchResponse?.scenes ?? []).map(
            (s) => s.scene_id
          ),
          start_date: startDate,
          end_date: endDate,
          max_cloud_cover: maxCloudCover,
        });
        setNlqResponse(resp);
        if (resp.conversation_id) {
          setConversationId(resp.conversation_id);
        }
        setConversationHistory((prev) => [
          ...prev.slice(-10),
          { role: "user", content: query },
          {
            role: "assistant",
            content: resp.answer,
            intent: resp.intent,
            scene_id: resp.analysis_result?.scene_id ?? selectedScene?.scene_id,
            sar_scene_id:
              resp.sar_analysis_result?.scene_id ??
              resp.multimodal_fusion_result?.sar_scene_id ??
              selectedSarScene?.scene_id,
            analysis_id:
              resp.analysis_result?.analysis_id ?? analysisResult?.analysis_id,
            comparison_id:
              resp.temporal_comparison_result?.comparison_id ??
              temporalResult?.comparison_id,
            fusion_id:
              resp.multimodal_fusion_result?.fusion_id ?? fusionResult?.fusion_id,
          },
        ]);

        if (resp.analysis_result) {
          setAnalysisResult(resp.analysis_result);
          refreshHistory();
        }
        if (resp.spectral_index_result) {
          setSpectralResult(resp.spectral_index_result);
        }
        if (resp.temporal_comparison_result) {
          setTemporalResult(resp.temporal_comparison_result);
          refreshHistory();
        }
        if (resp.sar_analysis_result) {
          setSarResult(resp.sar_analysis_result);
          refreshHistory();
        }
        if (resp.multimodal_fusion_result) {
          setFusionResult(resp.multimodal_fusion_result);
          refreshHistory();
        }
        if (
          resp.map_action &&
          resp.map_action.action !== "none" &&
          resp.map_action.overlay_url &&
          resp.map_action.overlay_coordinates_wgs84
        ) {
          const kindMap: Record<string, ActiveMapOverlay["kind"]> = {
            show_segmentation: "segmentation",
            highlight_class: "highlight",
            show_spectral_index: "spectral_index",
            show_temporal_change: "temporal_change",
            show_corroborated_change: "temporal_change",
            show_veg_to_builtup: "temporal_change",
            show_sar_overlay: "sar",
            show_multimodal_agreement: "multimodal_fusion",
          };
          setActiveOverlay({
            url: resp.map_action.overlay_url,
            coordinates: resp.map_action.overlay_coordinates_wgs84,
            label: resp.map_action.legend_title || resp.intent,
            kind: kindMap[resp.map_action.action] || "segmentation",
          });
          setHighlightedClassId(resp.map_action.highlight_class_id);
          setShowSegOverlay(true);
        }
      } catch (err) {
        setNlqError(
          err instanceof Error ? err.message : "Geospatial query failed."
        );
      } finally {
        setNlqLoading(false);
      }
    },
    [
      conversationId,
      conversationHistory,
      observationMode,
      aoiGeometry,
      selectedScene,
      selectedSarScene,
      collection,
      analysisResult,
      sarResult,
      fusionResult,
      temporalResult,
      searchResponse,
      sarSearchResponse,
      startDate,
      endDate,
      maxCloudCover,
      refreshHistory,
    ]
  );

  const handleRunSarAnalysis = useCallback(
    async (sarSceneId: string) => {
      if (!aoiGeometry) return;
      setNlqLoading(true);
      setNlqError(null);
      try {
        const res = await runSARAnalysis({
          scene_id: sarSceneId,
          aoi: aoiGeometry,
        });
        setSarResult(res);
        setActiveOverlay({
          url: res.overlay_url,
          coordinates: res.overlay_corners,
          label: `Sentinel-1 SAR Dual-Pol RGB (${res.acquisition_date})`,
          kind: "sar",
        });
        setShowSegOverlay(true);
        refreshHistory();
      } catch (err) {
        setNlqError(err instanceof Error ? err.message : "SAR analysis failed.");
      } finally {
        setNlqLoading(false);
      }
    },
    [aoiGeometry, refreshHistory]
  );

  const handleRunMultimodalFusion = useCallback(
    async (opticalSceneId: string, sarSceneId: string) => {
      if (!aoiGeometry) return;
      setNlqLoading(true);
      setNlqError(null);
      try {
        const res = await runOpticalSARFusion({
          optical_scene_id: opticalSceneId,
          sar_scene_id: sarSceneId,
          aoi: aoiGeometry,
        });
        setFusionResult(res);
        setActiveOverlay({
          url: res.agreement_overlay_url,
          coordinates: res.overlay_corners,
          label: `Optical+SAR Agreement (${res.optical_acquisition_date} / ${res.sar_acquisition_date})`,
          kind: "multimodal_fusion",
        });
        setShowSegOverlay(true);
        refreshHistory();
      } catch (err) {
        setNlqError(
          err instanceof Error ? err.message : "Optical-SAR fusion failed."
        );
      } finally {
        setNlqLoading(false);
      }
    },
    [aoiGeometry, refreshHistory]
  );

  const handleRunSpectralIndex = useCallback(
    async (indexType: SpectralIndexType) => {
      if (!aoiGeometry || !selectedScene) return;
      setNlqLoading(true);
      setNlqError(null);
      try {
        const res = await computeSpectralIndex({
          index_type: indexType,
          scene_id: selectedScene.scene_id,
          collection: selectedScene.collection,
          aoi: aoiGeometry,
        });
        setSpectralResult(res);
        setActiveOverlay({
          url: res.overlay_url,
          coordinates: res.overlay_coordinates_wgs84,
          label: `${res.index_type} (${res.acquisition_date})`,
          kind: "spectral_index",
        });
        setShowSegOverlay(true);
      } catch (err) {
        setNlqError(err instanceof Error ? err.message : `${indexType} failed.`);
      } finally {
        setNlqLoading(false);
      }
    },
    [aoiGeometry, selectedScene]
  );

  const handleRunTemporalCompare = useCallback(
    async (beforeSceneId: string, afterSceneId: string) => {
      if (!aoiGeometry) return;
      setNlqLoading(true);
      setNlqError(null);
      try {
        const res = await compareTemporalObservations({
          before_scene_id: beforeSceneId,
          after_scene_id: afterSceneId,
          collection: "sentinel-2-l1c",
          aoi: aoiGeometry,
        });
        setTemporalResult(res);
        setActiveOverlay({
          url: res.change_overlay_url,
          coordinates: res.overlay_coordinates_wgs84,
          label: `Predicted Change (${res.before_date} → ${res.after_date})`,
          kind: "temporal_change",
        });
        setShowSegOverlay(true);
        refreshHistory();
      } catch (err) {
        setNlqError(
          err instanceof Error ? err.message : "Temporal comparison failed."
        );
      } finally {
        setNlqLoading(false);
      }
    },
    [aoiGeometry, refreshHistory]
  );

  const handleSortChange = useCallback(
    (nextSort: SortOption) => {
      setSortBy(nextSort);
      if (aoiGeometry && searchResponse) {
        executeSearch(nextSort);
      }
    },
    [aoiGeometry, searchResponse, executeSearch]
  );

  const handleSelectScene = useCallback((scene: SceneResult) => {
    setSelectedScene(scene);
    setInspectorMode("scene");
    setInspectorOpen(true);
    setMobileLeftOpen(false);
    setShowPreviewOverlay(false);
    setAnalysisError(null);
  }, []);

  const handleSelectLocation = useCallback((res: GeocodeResult) => {
    setExploreError(null);
    setCurrentLocationName(res.display_name.split(",")[0]);
    setMapCenter({ lat: res.lat, lon: res.lon });
    setPendingQuestion((prev) => (prev ? { ...prev, needs: "area" } : null));
    setFlyToTarget({
      lat: res.lat,
      lon: res.lon,
      bbox: res.bbox,
      nonce: Date.now(),
    });
  }, []);

  const applyDefaultAreaAt = useCallback((lat: number, lon: number): AOIGeometry => {
    const poly = buildDefaultExplorationPolygon(lat, lon, 1.75);
    const metrics = computeLocalAOIMetrics(poly);
    setAoiGeometry(poly);
    setAoiMetrics(metrics);
    setExploreError(null);
    setError(null);
    setDrawMode("static");
    setFlyToTarget({
      lat: metrics.centroid[1],
      lon: metrics.centroid[0],
      bbox: metrics.bbox,
      nonce: Date.now(),
    });
    return poly;
  }, []);

  const handleExploreExample = useCallback(async () => {
    setExploreError(null);
    setProcessingStage("preparing_results");
    setProcessingDetail("Opening previously computed real Munich satellite example…");
    try {
      const items = historyItems.length > 0 ? historyItems : await fetchAnalysisHistory(15);
      const preferred =
        items.find((i) => i.scene_id.includes("S2B_32UPU_20260929")) || items[0];
      if (!preferred) {
        setExploreError({
          message: "No saved example analysis is currently stored in the database.",
          suggestion: "Select a city like Bengaluru or Munich and run Explore Vegetation.",
        });
        return;
      }
      await handleReopenAnalysis(preferred.analysis_id);
      setIsExampleRecord(true);
      setActiveResultKind("segmentation");
      setCurrentLocationName("Munich (Example)");
      setInspectorOpen(true);
      setMobileLeftOpen(false);
    } catch (err) {
      setExploreError({
        message: err instanceof Error ? err.message : "Could not load saved example.",
      });
    } finally {
      setProcessingStage(null);
      setProcessingDetail(null);
    }
  }, [historyItems, handleReopenAnalysis]);

  const handleExploreDiscovery = useCallback(
    async (action: ExploreDiscoveryAction, aoiOverride?: AOIGeometry | null) => {
      cancelExploreRef.current = false;
      const reqId = ++exploreReqSeqRef.current;
      setExploreError(null);
      setIsExampleRecord(false);

      const targetAoi =
        aoiOverride ?? aoiGeometry ?? applyDefaultAreaAt(mapCenter.lat, mapCenter.lon);

      try {
        // 1. Radar exploration uses live Planetary Computer Sentinel-1 RTC
        if (action === "radar") {
          setProcessingStage("finding_scenes");
          setProcessingDetail("Searching Sentinel-1 all-weather radar archives for your area…");
          const sarResp = await searchSARScenes({
            aoi: targetAoi,
            start_date: isoDaysAgo(180),
            end_date: isoDaysAgo(0),
            limit: 12,
          });
          if (cancelExploreRef.current || reqId !== exploreReqSeqRef.current) return;
          setSarSearchResponse(sarResp);
          const compatibleSar = sarResp.scenes.find(
            (s) => s.compatible_for_rtc_analysis
          );
          if (!compatibleSar) {
            setExploreError({
              message: "No compatible Sentinel-1 dual-polarization radar pass was found for this area in the last 6 months.",
              suggestion: "Try widening the date range in Advanced Mode or pick another region.",
            });
            return;
          }
          setSelectedSarScene(compatibleSar);
          setProcessingStage("analyzing");
          setProcessingDetail(`Analyzing Sentinel-1 radar image from ${compatibleSar.acquisition_date}…`);
          const res = await runSARAnalysis({
            aoi: targetAoi,
            scene_id: compatibleSar.scene_id,
          });
          if (cancelExploreRef.current) return;
          setSarResult(res);
          setActiveOverlay({
            url: res.overlay_url,
            coordinates: res.overlay_corners,
            label: `Radar View (${res.acquisition_date})`,
            kind: "sar",
          });
          setShowSegOverlay(true);
          setActiveResultKind("sar");
          setInspectorOpen(true);
          setMobileLeftOpen(false);
          refreshHistory();
          return;
        }

        // 2. Optical explorations strictly use compatible 13-band Sentinel-2 L1C
        setProcessingStage("finding_scenes");
        setProcessingDetail("Finding the clearest compatible Sentinel-2 optical images…");
        let optResp = await searchScenes({
          aoi: targetAoi,
          start_date: isoDaysAgo(180),
          end_date: isoDaysAgo(0),
          max_cloud_cover: 25,
          collection: "sentinel-2-l1c",
          sort_by: "balanced",
          limit: 20,
        });
        if (cancelExploreRef.current) return;

        let compatible = optResp.scenes.filter(
          (s) => s.compatibility.ready_for_real_inference
        );

        // If cloudy season yielded no scenes <= 25%, transparently widen to <= 50% (still L1C only!)
        if (compatible.length === 0) {
          setProcessingDetail("Checking up to 50% cloud cover for compatible imagery…");
          optResp = await searchScenes({
            aoi: targetAoi,
            start_date: isoDaysAgo(270),
            end_date: isoDaysAgo(0),
            max_cloud_cover: 50,
            collection: "sentinel-2-l1c",
            sort_by: "cloud_asc",
            limit: 20,
          });
          if (cancelExploreRef.current) return;
          compatible = optResp.scenes.filter(
            (s) => s.compatibility.ready_for_real_inference
          );
        }

        setSearchResponse(optResp);

        if (compatible.length === 0) {
          setExploreError({
            message: "No clear compatible Sentinel-2 optical images were available for this area recently.",
            suggestion: "Try Explore Radar Imagery (which sees through clouds) or adjust dates in Advanced Mode.",
          });
          return;
        }

        const bestScene = compatible[0];
        setSelectedScene(bestScene);

        if (action === "temporal") {
          // Find two compatible scenes separated by >= 14 days
          const sortedByDate = [...compatible].sort((a, b) =>
            a.acquisition_date.localeCompare(b.acquisition_date)
          );
          const before = sortedByDate[0];
          const after = sortedByDate[sortedByDate.length - 1];
          if (!before || !after || before.scene_id === after.scene_id) {
            setExploreError({
              message: "At least two clear satellite observations on different dates are needed to compare changes.",
              suggestion: "Try a wider date window in Advanced Mode or explore vegetation on the latest image.",
            });
            return;
          }
          setProcessingStage("retrieving_data");
          setProcessingDetail(`Comparing ${before.acquisition_date} vs ${after.acquisition_date}…`);
          const cmp = await compareTemporalObservations({
            aoi: targetAoi,
            before_scene_id: before.scene_id,
            after_scene_id: after.scene_id,
            collection: "sentinel-2-l1c",
          });
          if (cancelExploreRef.current) return;
          setTemporalResult(cmp);
          setActiveOverlay({
            url: cmp.corroborated_overlay_url || cmp.change_overlay_url,
            coordinates: cmp.overlay_coordinates_wgs84,
            label: `Changes: ${cmp.before_date} → ${cmp.after_date}`,
            kind: "temporal_change",
          });
          setShowSegOverlay(true);
          setActiveResultKind("temporal");
          setInspectorOpen(true);
          setMobileLeftOpen(false);
          refreshHistory();
          return;
        }

        if (action === "vegetation" || action === "water" || action === "urban") {
          const indexType: SpectralIndexType =
            action === "vegetation" ? "NDVI" : action === "water" ? "NDWI" : "NDBI";
          const friendlyLabel =
            action === "vegetation"
              ? "Vegetation (NDVI)"
              : action === "water"
              ? "Water Bodies (NDWI)"
              : "Built-Up Areas (NDBI)";
          setProcessingStage("analyzing");
          setProcessingDetail(
            `Computing ${friendlyLabel} from Sentinel-2 (${bestScene.acquisition_date})…`
          );
          const sp = await computeSpectralIndex({
            aoi: targetAoi,
            scene_id: bestScene.scene_id,
            collection: bestScene.collection,
            index_type: indexType,
          });
          if (cancelExploreRef.current) return;
          setSpectralResult(sp);
          setActiveOverlay({
            url: sp.overlay_url,
            coordinates: sp.overlay_coordinates_wgs84,
            label: `${friendlyLabel} (${sp.acquisition_date})`,
            kind: "spectral_index",
          });
          setShowSegOverlay(true);
          setActiveResultKind("spectral");
          setInspectorOpen(true);
          setMobileLeftOpen(false);
          return;
        }

        // Default: land_types -> real 13-band MS13 U-Net segmentation
        setProcessingStage("retrieving_data");
        setProcessingDetail(
          `Retrieving 13 spectral bands & running AI land-type prediction (${bestScene.acquisition_date})…`
        );
        const seg = await runSegmentationAnalysis({
          aoi: targetAoi,
          scene_id: bestScene.scene_id,
          collection: bestScene.collection,
        });
        if (cancelExploreRef.current) return;
        setAnalysisResult(seg);
        setHighlightedClassId(null);
        setActiveOverlay({
          url: seg.overlay_url,
          coordinates: seg.overlay_coordinates_wgs84,
          label: `Land Types (${seg.acquisition_date})`,
          kind: "segmentation",
        });
        setShowSegOverlay(true);
        setActiveResultKind("segmentation");
        setInspectorOpen(true);
        setMobileLeftOpen(false);
        refreshHistory();
      } catch (err) {
        if (cancelExploreRef.current) return;
        const msg =
          err instanceof APIError
            ? err.message
            : err instanceof Error
            ? err.message
            : "An unexpected network error occurred while retrieving satellite imagery.";
        setExploreError({
          message: msg,
          suggestion:
            "Your selected place and area were preserved. You can retry or switch to Advanced Mode for manual scene selection.",
        });
      } finally {
        setProcessingStage(null);
        setProcessingDetail(null);
      }
    },
    [aoiGeometry, applyDefaultAreaAt, mapCenter, refreshHistory]
  );

  const handleAskFromBar = useCallback(
    async (question: string, aoiOverride?: AOIGeometry | null) => {
      setIsExampleRecord(false);
      setExploreError(null);
      const effectiveAoi = aoiOverride ?? aoiGeometry;
      if (!effectiveAoi) {
        setPendingQuestion({
          query: question,
          needs: currentLocationName || mapZoom >= 7 ? "area" : "location",
        });
        setDesktopLeftOpen(true);
        setMobileLeftOpen(true);
        return;
      }
      setPendingQuestion(null);
      if (question.toLowerCase().includes("radar")) {
        await handleExploreDiscovery("radar", effectiveAoi);
        return;
      }
      setProcessingStage("analyzing");
      setProcessingDetail(`Answering: “${question}” using verified geospatial tools…`);
      try {
        await handleAskQuery(question, effectiveAoi);
        setActiveResultKind("nlq");
        setInspectorMode("intelligence");
        setInspectorOpen(true);
        setMobileLeftOpen(false);
      } finally {
        setProcessingStage(null);
        setProcessingDetail(null);
      }
    },
    [aoiGeometry, currentLocationName, mapZoom, handleAskQuery, handleExploreDiscovery]
  );

  const handleUseDefaultArea = useCallback(() => {
    const poly = applyDefaultAreaAt(mapCenter.lat, mapCenter.lon);
    if (!currentLocationName) {
      setCurrentLocationName("Selected Region");
    }
    setExploreError(null);
    if (pendingQuestion) {
      const q = pendingQuestion.query;
      setPendingQuestion(null);
      void handleAskFromBar(q, poly);
    }
  }, [applyDefaultAreaAt, mapCenter, currentLocationName, pendingQuestion, handleAskFromBar]);

  return (
    <div className="h-screen w-screen flex flex-col bg-[#04070D] text-[#EAF2F8] overflow-hidden">
      <TopBar
        workspaceMode={workspaceMode}
        onWorkspaceModeChange={(mode) => {
          setWorkspaceMode(mode);
          if (mode === "advanced" && inspectorOpen) {
            setInspectorMode("intelligence");
          }
        }}
        mapProjection={mapProjection}
        onMapProjectionChange={setMapProjection}
        health={health}
        baseline={baseline}
        basemap={basemap}
        onBasemapChange={setBasemap}
        visualQuality={visualQuality}
        onVisualQualityChange={(q) => {
          setVisualQuality(q);
          saveVisualQuality(q);
        }}
        onOpenIntelligence={() => {
          if (workspaceMode === "advanced") {
            setInspectorMode("intelligence");
          }
          setInspectorOpen(true);
          setMobileLeftOpen(false);
        }}
        onOpenBaselineModal={() => {
          setWorkspaceMode("advanced");
          setInspectorMode("baseline");
          setInspectorOpen(true);
          setMobileLeftOpen(false);
        }}
        onOpenGuide={() => setShowGuidedTour(true)}
        onToggleMobileSidebar={() => {
          setMobileLeftOpen((v) => !v);
          setInspectorOpen(false);
        }}
        desktopSidebarOpen={desktopLeftOpen}
        onToggleDesktopSidebar={() => setDesktopLeftOpen((v) => !v)}
      />

      <div className="relative flex-1 flex min-h-0 overflow-hidden">
        {/* Left Panel: Floating Exploration Card in Explore Mode, Full Docked Sidebar in Advanced Mode */}
        <div
          className={`${
            mobileLeftOpen
              ? "flex fixed inset-x-0 bottom-12 top-16 sm:top-14 z-30 rounded-t-2xl overflow-hidden border-t border-[#263543] shadow-2xl md:static md:inset-auto md:rounded-none md:border-t-0"
              : "hidden"
          } ${
            desktopLeftOpen
              ? workspaceMode === "explore"
                ? "md:flex md:absolute md:top-16 md:left-3 md:bottom-14 md:z-20 md:max-h-[calc(100%-7.5rem)] md:rounded-2xl md:overflow-hidden md:border md:border-[#263543] md:shadow-[0_24px_64px_rgba(0,0,0,0.68)]"
                : "md:flex md:static"
              : "md:hidden"
          } md:w-auto shrink-0 transition-all`}
        >
          {workspaceMode === "explore" ? (
            <ExplorePanel
              currentLocationName={currentLocationName}
              mapZoom={mapZoom}
              aoiMetrics={aoiMetrics}
              drawMode={drawMode}
              selectedScene={selectedScene}
              selectedSarScene={selectedSarScene}
              activeObjective={activeObjective}
              onSelectObjective={setActiveObjective}
              pendingQuestion={pendingQuestion}
              hasResult={
                inspectorOpen &&
                Boolean(
                  analysisResult ||
                    spectralResult ||
                    temporalResult ||
                    sarResult ||
                    fusionResult ||
                    nlqResponse
                )
              }
              processingStage={processingStage}
              processingDetail={processingDetail}
              exploreError={exploreError}
              historyItems={historyItems}
              onSelectLocation={handleSelectLocation}
              onUseDefaultArea={handleUseDefaultArea}
              onStartDraw={() => {
                setDrawMode("polygon");
                setMobileLeftOpen(false);
              }}
              onEditAoi={() => {
                setDrawMode("select");
                setMobileLeftOpen(false);
              }}
              onClearAoi={handleClearAoi}
              onRunDiscovery={handleExploreDiscovery}
              onCancelProcessing={() => {
                cancelExploreRef.current = true;
                setProcessingStage(null);
                setProcessingDetail(null);
              }}
              onExploreExample={handleExploreExample}
              onReopenAnalysis={async (id) => {
                await handleReopenAnalysis(id);
                setIsExampleRecord(false);
                setActiveResultKind("segmentation");
              }}
              onOpenResult={() => setInspectorOpen(true)}
              onResumePendingQuestion={() => {
                if (pendingQuestion) {
                  void handleAskFromBar(pendingQuestion.query);
                }
              }}
              onDismissPendingQuestion={() => setPendingQuestion(null)}
              onSaveRegion={async () => {
                if (!aoiGeometry) return;
                const me = await fetchCurrentUser().catch(() => ({ authenticated: false }));
                if (!me.authenticated) {
                  window.location.href = "/auth";
                  return;
                }
                const label = currentLocationName || "Saved Region";
                await createSavedRegion({
                  name: label,
                  objective: activeObjective ?? "general",
                  aoi: aoiGeometry,
                });
                setRegionSavedNotice("Saved!");
                window.setTimeout(() => setRegionSavedNotice(null), 2500);
              }}
              regionSavedNotice={regionSavedNotice}
              onSwitchToAdvanced={() => setWorkspaceMode("advanced")}
            />
          ) : (
            <SearchSidebar
              activeTab={activeTab}
              onTabChange={setActiveTab}
              observationMode={observationMode}
              onObservationModeChange={setObservationMode}
              aoiMetrics={aoiMetrics}
              drawMode={drawMode}
              onStartDraw={() => {
                setDrawMode("polygon");
                setMobileLeftOpen(false);
              }}
              onEditAoi={() => {
                setDrawMode("select");
                setMobileLeftOpen(false);
              }}
              onClearAoi={handleClearAoi}
              startDate={startDate}
              endDate={endDate}
              maxCloudCover={maxCloudCover}
              collection={collection}
              sortBy={sortBy}
              collections={collections}
              onStartDateChange={setStartDate}
              onEndDateChange={setEndDate}
              onMaxCloudCoverChange={setMaxCloudCover}
              onCollectionChange={setCollection}
              onSortByChange={handleSortChange}
              onApplyDatePreset={handleApplyDatePreset}
              onSearch={() => executeSearch()}
              loading={loading}
              error={error}
              searchResponse={searchResponse}
              sarSearchResponse={sarSearchResponse}
              selectedSceneId={selectedScene?.scene_id ?? null}
              selectedSarSceneId={selectedSarScene?.scene_id ?? null}
              hoveredSceneId={hoveredSceneId}
              onSelectScene={handleSelectScene}
              onSelectSarScene={(sar) => {
                setSelectedSarScene(sar);
                setInspectorMode("intelligence");
                setInspectorOpen(true);
                setMobileLeftOpen(false);
              }}
              onHoverScene={setHoveredSceneId}
              historyItems={historyItems}
              sarHistoryItems={sarHistoryItems}
              fusionHistoryItems={fusionHistoryItems}
              onReopenAnalysis={handleReopenAnalysis}
              onReopenSarAnalysis={handleReopenSarAnalysis}
              onReopenFusion={handleReopenFusion}
            />
          )}
        </div>

        <MapWorkspace
          workspaceMode={workspaceMode}
          projection={mapProjection}
          basemap={basemap}
          drawMode={drawMode}
          clearAoiSignal={clearAoiSignal}
          flyToTarget={flyToTarget}
          scenes={searchResponse?.scenes ?? []}
          selectedScene={selectedScene}
          hoveredSceneId={hoveredSceneId}
          showPreviewOverlay={showPreviewOverlay}
          previewOpacity={previewOpacity}
          activeOverlay={activeOverlay}
          showSegOverlay={showSegOverlay}
          segOpacity={segOpacity}
          hasAoi={Boolean(aoiGeometry)}
          aoiGeometry={aoiGeometry}
          visualQuality={visualQuality}
          isProcessing={Boolean(processingStage || analysisLoading || nlqLoading)}
          onAoiChange={handleAoiChange}
          onDrawModeChange={setDrawMode}
          onClearAoi={handleClearAoi}
          onSelectLocation={handleSelectLocation}
          onMapCenterChange={setMapCenter}
          onMapZoomChange={setMapZoom}
          bottomOverlaySlot={
            <AskEarthBar
              locationLabel={currentLocationName}
              hasAoi={Boolean(aoiGeometry)}
              hasResult={
                inspectorOpen &&
                Boolean(
                  analysisResult ||
                    spectralResult ||
                    temporalResult ||
                    sarResult ||
                    fusionResult ||
                    nlqResponse
                )
              }
              loading={nlqLoading || Boolean(processingStage)}
              onSubmitQuestion={handleAskFromBar}
            />
          }
        />

        {/* Right Results Drawer: Floating Card in Explore Mode, Full Docked Inspector in Advanced Mode */}
        {inspectorOpen && (
          <div
            className={`fixed inset-x-0 bottom-12 top-20 z-30 rounded-t-2xl overflow-hidden border-t border-[#263543] shadow-2xl md:w-auto shrink-0 flex ${
              workspaceMode === "explore"
                ? "md:absolute md:inset-auto md:top-16 md:right-3 md:bottom-14 md:z-20 md:max-h-[calc(100%-7.5rem)] md:rounded-2xl md:border md:border-[#263543] md:shadow-[0_24px_64px_rgba(0,0,0,0.72)]"
                : "md:static md:inset-auto md:rounded-none md:border-t-0 md:h-full"
            }`}
          >
            {workspaceMode === "explore" &&
            (analysisResult ||
              spectralResult ||
              temporalResult ||
              sarResult ||
              fusionResult ||
              nlqResponse) ? (
              <HumanResultPanel
                activeKind={activeResultKind}
                isExampleRecord={isExampleRecord}
                analysisResult={analysisResult}
                spectralResult={spectralResult}
                temporalResult={temporalResult}
                sarResult={sarResult}
                fusionResult={fusionResult}
                nlqResponse={nlqResponse}
                showOverlay={showSegOverlay}
                overlayOpacity={segOpacity}
                highlightedClassId={highlightedClassId}
                onToggleOverlay={() => setShowSegOverlay((v) => !v)}
                onOpacityChange={setSegOpacity}
                onHighlightClass={handleHighlightClass}
                onFollowUpAction={handleExploreDiscovery}
                onOpenAdvanced={() => {
                  setWorkspaceMode("advanced");
                  setInspectorMode(
                    activeResultKind === "segmentation" ? "scene" : "intelligence"
                  );
                }}
                onClose={() => setInspectorOpen(false)}
              />
            ) : (
              <SceneInspector
                mode={inspectorMode}
                observationMode={observationMode}
                scene={selectedScene}
                selectedSarScene={selectedSarScene}
                scenes={searchResponse?.scenes ?? []}
                sarScenes={sarSearchResponse?.scenes ?? []}
                baseline={baseline}
                showPreviewOverlay={showPreviewOverlay}
                previewOpacity={previewOpacity}
                onTogglePreviewOverlay={() => setShowPreviewOverlay((v) => !v)}
                onPreviewOpacityChange={setPreviewOpacity}
                hasAoi={Boolean(aoiGeometry)}
                aoiAreaKm2={aoiMetrics?.area_km2 ?? null}
                analysisLoading={analysisLoading}
                analysisError={analysisError}
                analysisResult={analysisResult}
                showSegOverlay={showSegOverlay}
                segOpacity={segOpacity}
                highlightedClassId={highlightedClassId}
                onRunSegmentation={handleRunSegmentation}
                onToggleSegOverlay={() => setShowSegOverlay((v) => !v)}
                onSegOpacityChange={setSegOpacity}
                onHighlightClass={handleHighlightClass}
                nlqLoading={nlqLoading}
                nlqResponse={nlqResponse}
                nlqError={nlqError}
                conversationHistory={conversationHistory}
                spectralResult={spectralResult}
                temporalResult={temporalResult}
                sarResult={sarResult}
                fusionResult={fusionResult}
                onAskQuery={handleAskQuery}
                onResetConversation={() => {
                  setConversationId(null);
                  setConversationHistory([]);
                  setNlqResponse(null);
                }}
                onRunSpectralIndex={handleRunSpectralIndex}
                onRunTemporalCompare={handleRunTemporalCompare}
                onRunSarAnalysis={handleRunSarAnalysis}
                onRunMultimodalFusion={handleRunMultimodalFusion}
                onSetMapOverlay={(ov) => {
                  setActiveOverlay(ov);
                  if (ov) setShowSegOverlay(true);
                }}
                onSwitchMode={setInspectorMode}
                onClose={() => setInspectorOpen(false)}
              />
            )}
          </div>
        )}
      </div>

      {/* Lightweight Optional First-Time Guided Tour */}
      <GuidedTour
        open={showGuidedTour}
        onClose={dismissGuidedTour}
        onExploreExample={handleExploreExample}
      />

      {/* Mobile Bottom Exploration Dock (< md) */}
      <nav
        className="md:hidden h-12 w-full bg-[#04070D] border-t border-[#263543] px-2 grid grid-cols-4 gap-1 items-center shrink-0 z-40"
        aria-label="Mobile workspace controls"
      >
        <button
          type="button"
          onClick={() => {
            setWorkspaceMode("explore");
            setMobileLeftOpen((v) => !v);
            setInspectorOpen(false);
          }}
          className={`flex flex-col items-center justify-center py-1 rounded-lg text-[10px] font-medium cursor-pointer ${
            mobileLeftOpen && workspaceMode === "explore"
              ? "text-[#8BD8F7] bg-[#142331]"
              : "text-[#A1B3C5]"
          }`}
        >
          <Compass className="w-4 h-4 mb-0.5" />
          <span>Explore</span>
        </button>
        <button
          type="button"
          onClick={() => {
            setInspectorOpen((v) => !v);
            setMobileLeftOpen(false);
          }}
          className={`flex flex-col items-center justify-center py-1 rounded-lg text-[10px] font-medium cursor-pointer ${
            inspectorOpen ? "text-[#8BD8F7] bg-[#142331]" : "text-[#A1B3C5]"
          }`}
        >
          <Sparkles className="w-4 h-4 mb-0.5" />
          <span>Results</span>
        </button>
        <button
          type="button"
          onClick={() => {
            setWorkspaceMode("advanced");
            setMobileLeftOpen(true);
            setInspectorOpen(false);
          }}
          className={`flex flex-col items-center justify-center py-1 rounded-lg text-[10px] font-medium cursor-pointer ${
            mobileLeftOpen && workspaceMode === "advanced"
              ? "text-[#8BD8F7] bg-[#142331]"
              : "text-[#A1B3C5]"
          }`}
        >
          <SlidersHorizontal className="w-4 h-4 mb-0.5" />
          <span>Advanced</span>
        </button>
        <button
          type="button"
          onClick={() =>
            setBasemap((b) =>
              b === "dark" ? "satellite" : b === "satellite" ? "light" : "dark"
            )
          }
          className="flex flex-col items-center justify-center py-1 rounded-lg text-[10px] font-medium text-[#A1B3C5] cursor-pointer"
        >
          <Layers className="w-4 h-4 mb-0.5" />
          <span className="capitalize">{basemap}</span>
        </button>
      </nav>

      {/* Desktop Mission-Control Telemetry Strip (Advanced mode only) */}
      {workspaceMode === "advanced" && (
        <footer className="hidden md:flex h-7 w-full bg-[#04070D] border-t border-[#263543] px-4 items-center justify-between gap-4 font-mono text-[10.5px] text-[#A1B3C5] shrink-0 select-none overflow-hidden">
          <div className="flex items-center gap-4 min-w-0 truncate">
            <span className="inline-flex items-center gap-1.5 shrink-0">
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  health?.status === "ok" ? "bg-[#69D6A4]" : "bg-[#E6B86A]"
                }`}
              />
              <span className="text-[#EAF2F8]">
                {health?.status === "ok" ? "DATA PROVIDERS READY" : "CONNECTING"}
              </span>
            </span>
            <span className="text-[#263543]">|</span>
            <span>
              VIEW:{" "}
              <strong className="text-[#8BD8F7] font-medium uppercase">
                {workspaceMode}
              </strong>
            </span>
            <span className="text-[#263543]">|</span>
            <span className="truncate">
              {aoiMetrics
                ? `AREA: ${aoiMetrics.area_km2.toFixed(2)} km² (${aoiMetrics.centroid[1].toFixed(3)}°N, ${aoiMetrics.centroid[0].toFixed(3)}°E)`
                : "AREA: Search a place or pick an area to begin"}
            </span>
          </div>

          <div className="flex items-center gap-4 shrink-0">
            {activeOverlay && showSegOverlay && (
              <span className="hidden lg:inline-flex items-center gap-1.5 text-[#69D6A4]">
                <span className="w-1.5 h-1.5 rounded-full bg-[#69D6A4]" />
                {activeOverlay.label}
              </span>
            )}
            <span className="text-[#6F8398]">10 m Auto-UTM</span>
            <span className="text-[#A1B3C5]">
              MS13 U-Net ·{" "}
              {baseline?.validation_miou != null
                ? `${(baseline.validation_miou * 100).toFixed(2)}%`
                : "58.01%"}{" "}
              val mIoU
            </span>
          </div>
        </footer>
      )}
    </div>
  );
}
