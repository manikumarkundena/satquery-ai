"use client";

import {
  Bookmark,
  Building2,
  CalendarClock,
  CheckCircle2,
  ChevronRight,
  Compass,
  Droplets,
  Edit3,
  History,
  Layers,
  MapPin,
  MessageSquareText,
  Pentagon,
  Radio,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  Trees,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import {
  OrbitErrorCard,
  OrbitProcessingBanner,
  type OrbitStage,
} from "@/components/ui/OrbitPrimitives";
import { formatArea } from "@/lib/aoi";
import type {
  AnalysisHistoryItem,
  AOIMetrics,
  DrawMode,
  GeocodeResult,
  SARSceneResult,
  SceneResult,
} from "@/types/geospatial";

export type ExploreDiscoveryAction =
  | "land_types"
  | "vegetation"
  | "water"
  | "urban"
  | "temporal"
  | "radar";

export type ExploreObjectiveId =
  | "agriculture"
  | "water"
  | "urban"
  | "environmental"
  | "disaster"
  | "research";

const OBJECTIVE_PRESETS: {
  id: ExploreObjectiveId;
  label: string;
  action: ExploreDiscoveryAction;
  actionLabel: string;
  disclaimer: string;
}[] = [
  {
    id: "agriculture",
    label: "Agriculture",
    action: "vegetation",
    actionLabel: "Run NDVI Vegetation Check",
    disclaimer:
      "NDVI measures canopy greenness proxy; it does not estimate crop yield, species, or disease.",
  },
  {
    id: "water",
    label: "Water",
    action: "water",
    actionLabel: "Run NDWI Water Check",
    disclaimer:
      "NDWI highlights surface water contrast; it does not measure depth, quality, or flood risk.",
  },
  {
    id: "urban",
    label: "Urban",
    action: "urban",
    actionLabel: "Run Urban / NDBI Check",
    disclaimer:
      "Maps built-up spectral/land-cover signal; not official cadastral or zoning boundaries.",
  },
  {
    id: "environmental",
    label: "Environmental",
    action: "land_types",
    actionLabel: "Run 8-Class Land Cover",
    disclaimer:
      "DFC2020 MS13 U-Net prediction (not ground truth); Wetlands & Barren carry higher uncertainty.",
  },
  {
    id: "disaster",
    label: "Disaster",
    action: "radar",
    actionLabel: "Run All-Weather SAR Check",
    disclaimer:
      "Sentinel-1 RTC backscatter screening for surface disturbance; not an emergency-response feed.",
  },
  {
    id: "research",
    label: "Research",
    action: "land_types",
    actionLabel: "Run Locked MS13 Baseline",
    disclaimer:
      "Locked MS13 U-Net (58.01% mIoU on DFC2020 val); compare E0–E5 benchmarks on /research.",
  },
];

interface ExplorePanelProps {
  currentLocationName: string | null;
  mapZoom?: number;
  aoiMetrics: AOIMetrics | null;
  drawMode: DrawMode;
  selectedScene: SceneResult | null;
  selectedSarScene: SARSceneResult | null;
  activeObjective?: ExploreObjectiveId | null;
  onSelectObjective?: (obj: ExploreObjectiveId) => void;
  pendingQuestion?: { query: string; needs: "location" | "area" } | null;
  hasResult?: boolean;
  processingStage: OrbitStage | null;
  processingDetail: string | null;
  exploreError: { message: string; suggestion?: string } | null;
  historyItems: AnalysisHistoryItem[];
  onSelectLocation: (res: GeocodeResult) => void;
  onUseDefaultArea: () => void;
  onStartDraw: () => void;
  onEditAoi: () => void;
  onClearAoi: () => void;
  onRunDiscovery: (action: ExploreDiscoveryAction) => void;
  onCancelProcessing: () => void;
  onExploreExample: () => void;
  onReopenAnalysis: (analysisId: string) => void;
  onOpenResult?: () => void;
  onResumePendingQuestion?: () => void;
  onDismissPendingQuestion?: () => void;
  onSaveRegion?: () => void;
  regionSavedNotice?: string | null;
  onSwitchToAdvanced: () => void;
}

const QUICK_PLACES: {
  label: string;
  lat: number;
  lon: number;
  display: string;
}[] = [
  { label: "Bengaluru", lat: 12.9716, lon: 77.5946, display: "Bengaluru, India" },
  { label: "Munich", lat: 48.1351, lon: 11.582, display: "Munich, Germany" },
  {
    label: "Lake Constance",
    lat: 47.628,
    lon: 9.381,
    display: "Lake Constance, Germany / Switzerland",
  },
];

const DISCOVERY_ACTIONS: {
  id: ExploreDiscoveryAction;
  title: string;
  hint: string;
  icon: typeof Trees;
  accent: string;
}[] = [
  {
    id: "vegetation",
    title: "Explore vegetation",
    hint: "Parks, trees & greenery",
    icon: Trees,
    accent: "#69D6A4",
  },
  {
    id: "water",
    title: "Find water bodies",
    hint: "Lakes, rivers & canals",
    icon: Droplets,
    accent: "#60A5FA",
  },
  {
    id: "land_types",
    title: "Identify land types",
    hint: "AI land-cover map",
    icon: Layers,
    accent: "#8BD8F7",
  },
  {
    id: "urban",
    title: "Built-up areas",
    hint: "Roads & buildings",
    icon: Building2,
    accent: "#E6B86A",
  },
  {
    id: "temporal",
    title: "Compare over time",
    hint: "Two satellite dates",
    icon: CalendarClock,
    accent: "#8BD8F7",
  },
  {
    id: "radar",
    title: "Radar view",
    hint: "See through clouds",
    icon: Radio,
    accent: "#69D6A4",
  },
];

type FocusedStage = "place" | "area" | "discover" | "result";

export function ExplorePanel({
  currentLocationName,
  mapZoom = 2.3,
  aoiMetrics,
  drawMode,
  selectedScene,
  selectedSarScene,
  activeObjective = null,
  onSelectObjective,
  pendingQuestion = null,
  hasResult = false,
  processingStage,
  processingDetail,
  exploreError,
  historyItems,
  onSelectLocation,
  onUseDefaultArea,
  onStartDraw,
  onEditAoi,
  onClearAoi,
  onRunDiscovery,
  onCancelProcessing,
  onExploreExample,
  onReopenAnalysis,
  onOpenResult,
  onResumePendingQuestion,
  onDismissPendingQuestion,
  onSaveRegion,
  regionSavedNotice,
  onSwitchToAdvanced,
}: ExplorePanelProps) {
  const [subTab, setSubTab] = useState<"explore" | "history">("explore");
  const [lastAction, setLastAction] = useState<ExploreDiscoveryAction | null>(
    null
  );
  const [manualStage, setManualStage] = useState<FocusedStage | null>(null);

  const busy = Boolean(processingStage);
  const localZoomReady = mapZoom >= 7;

  const naturalStage: FocusedStage = hasResult
    ? "result"
    : aoiMetrics
    ? "discover"
    : currentLocationName || localZoomReady
    ? "area"
    : "place";

  useEffect(() => {
    setManualStage(null);
  }, [currentLocationName, Boolean(aoiMetrics), hasResult, localZoomReady]);

  const activeStage = manualStage ?? naturalStage;

  const triggerAction = (action: ExploreDiscoveryAction) => {
    setLastAction(action);
    onRunDiscovery(action);
  };

  return (
    <aside className="w-full md:w-[344px] bg-[#0B1420]/90 backdrop-blur-xl flex flex-col shrink-0 z-20 overflow-hidden">
      {/* Compact Top Sub-Navigation: Explore | Saved */}
      <div className="grid grid-cols-2 border-b border-[#263543]/80 bg-[#04070D]/60 shrink-0">
        <button
          type="button"
          onClick={() => setSubTab("explore")}
          className={`py-2.5 text-xs font-medium flex items-center justify-center gap-1.5 border-b-2 transition-colors cursor-pointer ${
            subTab === "explore"
              ? "border-[#8BD8F7] text-[#EAF2F8]"
              : "border-transparent text-[#A1B3C5] hover:text-[#EAF2F8]"
          }`}
        >
          <Sparkles className="w-3.5 h-3.5 text-[#8BD8F7]" />
          <span>Explore</span>
        </button>
        <button
          type="button"
          onClick={() => setSubTab("history")}
          className={`py-2.5 text-xs font-medium flex items-center justify-center gap-1.5 border-b-2 transition-colors cursor-pointer ${
            subTab === "history"
              ? "border-[#8BD8F7] text-[#EAF2F8]"
              : "border-transparent text-[#A1B3C5] hover:text-[#EAF2F8]"
          }`}
        >
          <History className="w-3.5 h-3.5" />
          <span>Saved</span>
          {historyItems.length > 0 && (
            <span className="px-1.5 py-0.2 rounded-full text-[10px] font-mono bg-[#142331] text-[#8BD8F7]">
              {historyItems.length}
            </span>
          )}
        </button>
      </div>

      {subTab === "explore" ? (
        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {/* Intent-First Prerequisite Guidance Banner (NOT an error!) */}
          {pendingQuestion && !busy && (
            <div
              role="status"
              className="rounded-xl border border-[#8BD8F7]/40 bg-[#8BD8F7]/10 p-3.5 space-y-2.5"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.12em] text-[#8BD8F7]">
                  <MessageSquareText className="w-3.5 h-3.5 shrink-0" />
                  <span>Pending Question</span>
                </div>
                {onDismissPendingQuestion && (
                  <button
                    type="button"
                    onClick={onDismissPendingQuestion}
                    className="text-[#A1B3C5] hover:text-[#EAF2F8] cursor-pointer"
                    aria-label="Dismiss pending question"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
              <p className="text-xs font-medium text-[#EAF2F8] leading-snug">
                “{pendingQuestion.query}”
              </p>
              {aoiMetrics ? (
                <div className="space-y-2">
                  <p className="text-[11px] text-[#69D6A4]">
                    Area selected ({formatArea(aoiMetrics.area_km2)}). Ready to
                    analyze!
                  </p>
                  {onResumePendingQuestion && (
                    <button
                      type="button"
                      onClick={onResumePendingQuestion}
                      className="w-full py-2 rounded-lg bg-[#EAF2F8] hover:bg-white text-[#04070D] text-xs font-semibold cursor-pointer transition-colors"
                    >
                      Answer Question Now
                    </button>
                  )}
                </div>
              ) : (
                <p className="text-[11px] text-[#A1B3C5] leading-relaxed">
                  {currentLocationName || localZoomReady
                    ? "Which area would you like to explore? Click “Explore this area” or draw a custom boundary on the map."
                    : "Which area would you like to explore? Search a city above, pick a place below, or zoom closer on the globe."}
                </p>
              )}
            </div>
          )}

          {/* Interactive Context Breadcrumbs — revisit any earlier stage without losing state */}
          {(currentLocationName || aoiMetrics) && (
            <div className="flex flex-wrap items-center gap-1.5">
              {currentLocationName && (
                <button
                  type="button"
                  onClick={() =>
                    setManualStage(
                      activeStage === "place" ? naturalStage : "place"
                    )
                  }
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] transition-colors cursor-pointer ${
                    activeStage === "place"
                      ? "bg-[#8BD8F7]/20 text-[#EAF2F8] ring-1 ring-[#8BD8F7]/60"
                      : "bg-[#142331]/80 text-[#69D6A4] hover:text-[#EAF2F8]"
                  }`}
                  title="Change location"
                >
                  <MapPin className="w-3 h-3 shrink-0" />
                  <span className="truncate max-w-[140px]">
                    {currentLocationName.split(",")[0]}
                  </span>
                </button>
              )}

              {aoiMetrics && (
                <div className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-[#142331]/80 text-[11px] text-[#EAF2F8]">
                  <button
                    type="button"
                    onClick={() =>
                      setManualStage(
                        activeStage === "area" ? naturalStage : "area"
                      )
                    }
                    className="inline-flex items-center gap-1 hover:text-[#8BD8F7] cursor-pointer"
                    title="Adjust area"
                  >
                    <CheckCircle2 className="w-3 h-3 text-[#69D6A4]" />
                    <span className="font-mono">
                      {formatArea(aoiMetrics.area_km2)}
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={onEditAoi}
                    className="ml-0.5 text-[#A1B3C5] hover:text-[#8BD8F7] cursor-pointer"
                    title="Adjust boundary"
                    aria-label="Adjust boundary"
                  >
                    <Edit3 className="w-2.5 h-2.5" />
                  </button>
                  <button
                    type="button"
                    onClick={onClearAoi}
                    className="text-[#A1B3C5] hover:text-[#E87979] cursor-pointer"
                    title="Clear area"
                    aria-label="Clear area"
                  >
                    <Trash2 className="w-2.5 h-2.5" />
                  </button>
                </div>
              )}

              {aoiMetrics && onSaveRegion && (
                <button
                  type="button"
                  onClick={onSaveRegion}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-[#192B3B]/75 hover:bg-[#192B3B] text-[11px] text-[#8BD8F7] transition-colors cursor-pointer"
                  title="Save region to Personal Dashboard"
                >
                  <Bookmark className="w-3 h-3" />
                  <span>{regionSavedNotice || "Save"}</span>
                </button>
              )}
            </div>
          )}

          {/* STAGE 1: PRIORITIZE LOCATION & EXAMPLE BEFORE PLACE/LOCAL ZOOM */}
          {activeStage === "place" && (
            <div className="space-y-4">
              <div>
                <h2 className="font-display text-base font-medium text-[#EAF2F8]">
                  Where would you like to explore?
                </h2>
                <p className="mt-1 text-xs leading-relaxed text-[#A1B3C5]">
                  Rotate and zoom into any region on the globe, search a city or
                  landmark above, or pick a destination below.
                </p>
              </div>

              <div className="flex flex-wrap gap-1.5">
                {QUICK_PLACES.map((p) => (
                  <button
                    key={p.label}
                    type="button"
                    onClick={() => {
                      onSelectLocation({
                        display_name: p.display,
                        lat: p.lat,
                        lon: p.lon,
                        bbox: null,
                        place_type: "city",
                      });
                      setManualStage(null);
                    }}
                    className="px-3 py-1.5 rounded-full bg-[#142331]/80 hover:bg-[#1b2f41] text-xs text-[#EAF2F8] transition-colors cursor-pointer"
                  >
                    {p.label}
                  </button>
                ))}
              </div>

              <div className="pt-3 border-t border-[#263543]/70 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-xs font-medium text-[#EAF2F8]">
                    New to satellite maps?
                  </div>
                  <div className="text-[11px] text-[#A1B3C5]">
                    Open a real Munich example
                  </div>
                </div>
                <button
                  type="button"
                  disabled={busy}
                  onClick={onExploreExample}
                  className="px-3 py-1.5 rounded-full bg-[#8BD8F7]/15 hover:bg-[#8BD8F7]/25 text-xs font-medium text-[#8BD8F7] transition-colors cursor-pointer shrink-0"
                >
                  Try Example
                </button>
              </div>

              {aoiMetrics && (
                <button
                  type="button"
                  onClick={() => setManualStage("discover")}
                  className="w-full py-2 text-xs text-[#8BD8F7] hover:text-[#EAF2F8] flex items-center justify-center gap-1 cursor-pointer"
                >
                  <span>Back to discovery tools</span>
                  <ChevronRight className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
          )}

          {/* STAGE 2: PRIORITIZE AREA SELECTION (NAMED CITY OR UNNAMED ZOOMED REGION) */}
          {activeStage === "area" && (
            <div className="space-y-4">
              <div>
                <div className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-[#8BD8F7] mb-1">
                  <Compass className="w-3 h-3" />
                  <span>
                    {currentLocationName
                      ? currentLocationName.split(",")[0]
                      : "Unnamed Region in View"}
                  </span>
                </div>
                <h2 className="font-display text-base font-medium text-[#EAF2F8]">
                  Select an area to inspect
                </h2>
                <p className="mt-1 text-xs leading-relaxed text-[#A1B3C5]">
                  Analyze a ~12.25 km² square around the map center, or draw your
                  own boundary directly on the map.
                </p>
              </div>

              <div className="grid grid-cols-1 gap-2">
                <button
                  type="button"
                  onClick={onUseDefaultArea}
                  className="w-full px-3.5 py-2.5 rounded-xl bg-[#EAF2F8] hover:bg-white text-[#04070D] text-xs font-semibold transition-colors cursor-pointer text-center"
                >
                  Explore this area (~12.25 km²)
                </button>
                <button
                  type="button"
                  onClick={onStartDraw}
                  className={`w-full px-3.5 py-2.5 rounded-xl text-xs font-medium flex items-center justify-center gap-1.5 transition-colors cursor-pointer ${
                    drawMode === "polygon"
                      ? "bg-[#8BD8F7] text-[#04070D]"
                      : "bg-[#142331]/90 hover:bg-[#1b2f41] text-[#EAF2F8]"
                  }`}
                >
                  <Pentagon className="w-3.5 h-3.5" />
                  <span>
                    {drawMode === "polygon"
                      ? "Drawing boundary on map…"
                      : "Select custom area"}
                  </span>
                </button>
              </div>

              <button
                type="button"
                onClick={() => setManualStage("place")}
                className="text-[11px] text-[#A1B3C5] hover:text-[#8BD8F7] cursor-pointer"
              >
                ← Pick another place
              </button>
            </div>
          )}

          {/* STAGE 3: PRIORITIZE DISCOVERY ACTIONS & QUESTIONS AFTER AREA IS SELECTED */}
          {activeStage === "discover" && (
            <div className="space-y-3.5">
              <div>
                <h2 className="font-display text-base font-medium text-[#EAF2F8]">
                  What would you like to discover?
                </h2>
                <p className="mt-0.5 text-[11.5px] text-[#A1B3C5]">
                  Choose an application focus, an exploration below, or ask a question.
                </p>
              </div>

              {/* Guided Earth Intelligence Objectives */}
              <div className="space-y-2 rounded-xl border border-[#263543]/80 bg-[#04070D]/55 p-2.5">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#8BD8F7]">
                    Application Focus
                  </span>
                  {activeObjective && (
                    <span className="font-mono text-[10px] text-[#69D6A4] capitalize">
                      {activeObjective}
                    </span>
                  )}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {OBJECTIVE_PRESETS.map((obj) => {
                    const selected = activeObjective === obj.id;
                    return (
                      <button
                        key={obj.id}
                        type="button"
                        onClick={() => onSelectObjective?.(obj.id)}
                        className={`px-2 py-1 rounded-md text-[10.5px] font-medium transition-colors cursor-pointer ${
                          selected
                            ? "bg-[#8BD8F7] text-[#04070D]"
                            : "bg-[#111c29] text-[#A1B3C5] hover:text-[#EAF2F8] hover:bg-[#192b3b]"
                        }`}
                      >
                        {obj.label}
                      </button>
                    );
                  })}
                </div>
                {activeObjective &&
                  (() => {
                    const preset = OBJECTIVE_PRESETS.find(
                      (o) => o.id === activeObjective
                    );
                    if (!preset) return null;
                    return (
                      <div className="pt-1.5 border-t border-[#263543]/60 space-y-1.5">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => triggerAction(preset.action)}
                          className="w-full py-1.5 px-2.5 rounded-lg bg-[#EAF2F8] hover:bg-white disabled:opacity-50 text-[#04070D] text-[11px] font-semibold transition-colors cursor-pointer"
                        >
                          {preset.actionLabel}
                        </button>
                        <p className="text-[10.5px] leading-snug text-[#A1B3C5]">
                          {preset.disclaimer}
                        </p>
                      </div>
                    );
                  })()}
              </div>

              <div className="grid grid-cols-2 gap-2">
                {DISCOVERY_ACTIONS.map((item) => {
                  const Icon = item.icon;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      disabled={busy}
                      onClick={() => triggerAction(item.id)}
                      className="group text-left p-2.5 rounded-xl bg-[#04070D]/60 hover:bg-[#142331] disabled:opacity-50 transition-colors cursor-pointer flex flex-col gap-1.5"
                    >
                      <span
                        className="w-7 h-7 rounded-lg flex items-center justify-center"
                        style={{ backgroundColor: `${item.accent}18` }}
                      >
                        <Icon
                          className="w-3.5 h-3.5"
                          style={{ color: item.accent }}
                        />
                      </span>
                      <div>
                        <div className="text-[12px] font-medium text-[#EAF2F8] leading-snug">
                          {item.title}
                        </div>
                        <div className="text-[10.5px] text-[#A1B3C5] leading-tight mt-0.5">
                          {item.hint}
                        </div>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {/* STAGE 4: PRIORITIZE RESULTS & FOLLOW-UP EXPLORATION AFTER ANALYSIS */}
          {activeStage === "result" && (
            <div className="space-y-3.5">
              <div className="rounded-xl bg-[#04070D]/60 p-3.5 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#69D6A4]">
                    Exploration Ready
                  </span>
                  {selectedScene && (
                    <span className="font-mono text-[10px] text-[#A1B3C5]">
                      {selectedScene.acquisition_date}
                    </span>
                  )}
                  {!selectedScene && selectedSarScene && (
                    <span className="font-mono text-[10px] text-[#A1B3C5]">
                      {selectedSarScene.acquisition_date}
                    </span>
                  )}
                </div>
                <p className="text-xs text-[#EAF2F8] leading-relaxed">
                  Your satellite layer and findings are open on the right. Ask
                  follow-up questions below or try another perspective:
                </p>
                {onOpenResult && (
                  <button
                    type="button"
                    onClick={onOpenResult}
                    className="text-xs font-medium text-[#8BD8F7] hover:text-[#EAF2F8] cursor-pointer"
                  >
                    Focus results panel →
                  </button>
                )}
              </div>

              <button
                type="button"
                onClick={() => setManualStage("discover")}
                className="w-full py-2.5 px-3 rounded-xl bg-[#142331]/80 hover:bg-[#1b2f41] text-xs font-medium text-[#EAF2F8] flex items-center justify-between cursor-pointer transition-colors"
              >
                <span>Run another discovery here</span>
                <ChevronRight className="w-3.5 h-3.5 text-[#8BD8F7]" />
              </button>
            </div>
          )}

          {/* Live Processing Status or Friendly Error Recovery */}
          {processingStage && (
            <OrbitProcessingBanner
              stage={processingStage}
              detail={processingDetail}
              onCancel={onCancelProcessing}
            />
          )}

          {exploreError && !processingStage && (
            <OrbitErrorCard
              message={exploreError.message}
              suggestion={exploreError.suggestion}
              onRetry={lastAction ? () => triggerAction(lastAction) : undefined}
              onSecondaryAction={onSwitchToAdvanced}
              secondaryLabel="Open Advanced Mode"
            />
          )}

          {/* Subtle Switch to Advanced Mode */}
          <div className="pt-2 border-t border-[#263543]/70">
            <button
              type="button"
              onClick={onSwitchToAdvanced}
              className="w-full py-2 px-3 rounded-xl hover:bg-[#142331]/60 text-[11.5px] text-[#A1B3C5] hover:text-[#EAF2F8] flex items-center justify-center gap-2 transition-colors cursor-pointer"
            >
              <SlidersHorizontal className="w-3.5 h-3.5 text-[#8BD8F7]" />
              <span>Advanced research tools</span>
            </button>
          </div>
        </div>
      ) : (
        /* Saved Analyses History Tab */
        <div className="flex-1 overflow-y-auto p-4 space-y-2.5">
          <p className="text-xs text-[#A1B3C5] pb-1">
            Reopen any previously computed satellite analysis with its exact map
            overlay and measurements.
          </p>
          {historyItems.length === 0 ? (
            <div className="rounded-xl bg-[#04070D]/60 p-5 text-center text-xs text-[#6F8398]">
              No saved analyses yet. Pick a place and run an exploration to save
              it here automatically.
            </div>
          ) : (
            historyItems.map((item) => (
              <button
                key={item.analysis_id}
                type="button"
                onClick={() => onReopenAnalysis(item.analysis_id)}
                className="w-full text-left p-3 rounded-xl bg-[#04070D]/65 hover:bg-[#142331]/80 transition-colors cursor-pointer space-y-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-[#EAF2F8]">
                    {item.acquisition_date}
                  </span>
                  <span className="font-mono text-[10.5px] text-[#8BD8F7]">
                    {formatArea(item.valid_area_km2)}
                  </span>
                </div>
                <div className="text-[11px] text-[#A1B3C5]">
                  {item.dominant_class
                    ? `Top land type: ${item.dominant_class}${
                        item.dominant_class_pct != null
                          ? ` (${item.dominant_class_pct.toFixed(1)}%)`
                          : ""
                      }`
                    : "Predicted land-cover analysis"}
                </div>
              </button>
            ))
          )}
        </div>
      )}
    </aside>
  );
}
