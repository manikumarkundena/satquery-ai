"use client";

import {
  AlertCircle,
  AlertTriangle,
  Calendar,
  Cloud,
  Database,
  Edit3,
  History,
  Image as ImageIcon,
  Loader2,
  Pentagon,
  Radio,
  Search,
  SlidersHorizontal,
  Trash2,
} from "lucide-react";
import { FormEvent } from "react";
import { formatArea } from "@/lib/aoi";
import type {
  AnalysisHistoryItem,
  AOIMetrics,
  CollectionInfo,
  DrawMode,
  MultimodalHistoryItem,
  ObservationMode,
  SARHistoryItem,
  SARSceneResult,
  SARSearchResponse,
  SceneResult,
  SceneSearchResponse,
  SortOption,
} from "@/types/geospatial";

interface SearchSidebarProps {
  activeTab: "query" | "scenes" | "history";
  onTabChange: (tab: "query" | "scenes" | "history") => void;
  observationMode: ObservationMode;
  onObservationModeChange: (mode: ObservationMode) => void;
  aoiMetrics: AOIMetrics | null;
  drawMode: DrawMode;
  onStartDraw: () => void;
  onEditAoi: () => void;
  onClearAoi: () => void;
  startDate: string;
  endDate: string;
  maxCloudCover: number;
  collection: string;
  sortBy: SortOption;
  collections: CollectionInfo[];
  onStartDateChange: (val: string) => void;
  onEndDateChange: (val: string) => void;
  onMaxCloudCoverChange: (val: number) => void;
  onCollectionChange: (val: string) => void;
  onSortByChange: (val: SortOption) => void;
  onApplyDatePreset: (days: number) => void;
  onSearch: () => void;
  loading: boolean;
  error: string | null;
  searchResponse: SceneSearchResponse | null;
  sarSearchResponse: SARSearchResponse | null;
  selectedSceneId: string | null;
  selectedSarSceneId: string | null;
  hoveredSceneId: string | null;
  onSelectScene: (scene: SceneResult) => void;
  onSelectSarScene: (scene: SARSceneResult) => void;
  onHoverScene: (sceneId: string | null) => void;
  historyItems: AnalysisHistoryItem[];
  sarHistoryItems: SARHistoryItem[];
  fusionHistoryItems: MultimodalHistoryItem[];
  onReopenAnalysis: (analysisId: string) => void;
  onReopenSarAnalysis: (sarId: string) => void;
  onReopenFusion: (fusionId: string) => void;
}

export function SearchSidebar({
  activeTab,
  onTabChange,
  observationMode,
  onObservationModeChange,
  aoiMetrics,
  drawMode,
  onStartDraw,
  onEditAoi,
  onClearAoi,
  startDate,
  endDate,
  maxCloudCover,
  collection,
  sortBy,
  collections,
  onStartDateChange,
  onEndDateChange,
  onMaxCloudCoverChange,
  onCollectionChange,
  onSortByChange,
  onApplyDatePreset,
  onSearch,
  loading,
  error,
  searchResponse,
  sarSearchResponse,
  selectedSceneId,
  selectedSarSceneId,
  hoveredSceneId,
  onSelectScene,
  onSelectSarScene,
  onHoverScene,
  historyItems,
  sarHistoryItems,
  fusionHistoryItems,
  onReopenAnalysis,
  onReopenSarAnalysis,
  onReopenFusion,
}: SearchSidebarProps) {
  const scenes = searchResponse?.scenes ?? [];
  const sarScenes = sarSearchResponse?.scenes ?? [];
  const totalScenesCount =
    observationMode === "sar"
      ? sarScenes.length
      : observationMode === "combined"
      ? scenes.length + sarScenes.length
      : scenes.length;
  const totalHistoryCount =
    historyItems.length + sarHistoryItems.length + fusionHistoryItems.length;
  const selectedCollection = collections.find((c) => c.id === collection);

  const dateInvalid =
    Boolean(startDate && endDate) && new Date(startDate) > new Date(endDate);
  const canSearch = Boolean(aoiMetrics) && !dateInvalid && !loading;

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (canSearch) onSearch();
  }

  return (
    <aside className="w-full md:w-[356px] lg:w-[372px] h-full bg-[#060C14] border-r border-[#79CFE5]/14 flex flex-col shrink-0 z-20 overflow-hidden">
      {/* Top Tabs */}
      <div className="grid grid-cols-3 border-b border-[#79CFE5]/14 bg-[#030609] shrink-0">
        <button
          type="button"
          onClick={() => onTabChange("query")}
          className={`py-2.5 text-xs font-medium flex items-center justify-center gap-1 border-b-2 transition-colors cursor-pointer ${
            activeTab === "query"
              ? "border-[#79CFE5] text-[#E9F0F6] bg-[#060C14]"
              : "border-transparent text-[#9EB0C2] hover:text-[#E9F0F6]"
          }`}
        >
          <SlidersHorizontal className="w-3.5 h-3.5" />
          <span>Query</span>
        </button>
        <button
          type="button"
          onClick={() => onTabChange("scenes")}
          className={`py-2.5 text-xs font-medium flex items-center justify-center gap-1 border-b-2 transition-colors cursor-pointer ${
            activeTab === "scenes"
              ? "border-[#79CFE5] text-[#E9F0F6] bg-[#060C14]"
              : "border-transparent text-[#9EB0C2] hover:text-[#E9F0F6]"
          }`}
        >
          <ImageIcon className="w-3.5 h-3.5" />
          <span>Scenes</span>
          {totalScenesCount > 0 && (
            <span className="px-1.5 py-0.2 rounded-full text-[10px] font-mono bg-[#79CFE5]/18 text-[#79CFE5]">
              {totalScenesCount}
            </span>
          )}
        </button>
        <button
          type="button"
          onClick={() => onTabChange("history")}
          className={`py-2.5 text-xs font-medium flex items-center justify-center gap-1 border-b-2 transition-colors cursor-pointer ${
            activeTab === "history"
              ? "border-[#79CFE5] text-[#E9F0F6] bg-[#060C14]"
              : "border-transparent text-[#9EB0C2] hover:text-[#E9F0F6]"
          }`}
        >
          <History className="w-3.5 h-3.5" />
          <span>History</span>
          {totalHistoryCount > 0 && (
            <span className="px-1.5 py-0.2 rounded-full text-[10px] font-mono bg-[#0C1520] border border-[#E9F0F6]/12 text-[#E9F0F6]">
              {totalHistoryCount}
            </span>
          )}
        </button>
      </div>

      {/* Tab Body */}
      {activeTab === "query" ? (
        <form
          onSubmit={handleSubmit}
          className="flex-1 overflow-y-auto p-4 space-y-5"
        >
          {/* Observation Sensor Mode */}
          <section className="space-y-1.5">
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
              <Radio className="w-3.5 h-3.5 text-amber-400" />
              <span>Observation Sensor Mode</span>
            </h2>
            <div className="grid grid-cols-3 gap-1 p-1 rounded-md bg-[#0a1424] border border-slate-400/15">
              {(
                [
                  { id: "optical", label: "Optical S2" },
                  { id: "sar", label: "SAR S1" },
                  { id: "combined", label: "Combined" },
                ] as { id: ObservationMode; label: string }[]
              ).map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => onObservationModeChange(m.id)}
                  className={`py-1.5 px-2 rounded text-[11px] font-medium transition-colors cursor-pointer ${
                    observationMode === m.id
                      ? "bg-amber-500 text-slate-950 font-semibold"
                      : "text-slate-300 hover:text-slate-100 hover:bg-[#13233d]"
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>
          </section>

          {/* Section 1: Area of Interest */}
          <section className="space-y-2.5">
            <div className="flex items-center justify-between">
              <h2 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                1. Area of Interest (AOI)
              </h2>
              {aoiMetrics && (
                <span className="text-[11px] font-mono text-amber-400">
                  {formatArea(aoiMetrics.area_km2)}
                </span>
              )}
            </div>

            <div className="grid grid-cols-3 gap-1.5">
              <button
                type="button"
                onClick={onStartDraw}
                className={`flex items-center justify-center gap-1.5 py-2 px-2 rounded text-xs font-medium border transition-colors cursor-pointer ${
                  drawMode === "polygon"
                    ? "bg-amber-500/20 border-amber-500 text-amber-300"
                    : "bg-[#13233d] border-slate-400/15 text-slate-200 hover:border-amber-500/40"
                }`}
              >
                <Pentagon className="w-3.5 h-3.5" />
                <span>{aoiMetrics ? "Redraw" : "Draw"}</span>
              </button>
              <button
                type="button"
                onClick={onEditAoi}
                disabled={!aoiMetrics}
                className={`flex items-center justify-center gap-1.5 py-2 px-2 rounded text-xs font-medium border transition-colors ${
                  drawMode === "select"
                    ? "bg-amber-500/20 border-amber-500 text-amber-300 cursor-pointer"
                    : aoiMetrics
                    ? "bg-[#13233d] border-slate-400/15 text-slate-200 hover:border-amber-500/40 cursor-pointer"
                    : "bg-[#101c30] border-slate-400/10 text-slate-500 cursor-not-allowed"
                }`}
              >
                <Edit3 className="w-3.5 h-3.5" />
                <span>Edit</span>
              </button>
              <button
                type="button"
                onClick={onClearAoi}
                disabled={!aoiMetrics}
                className={`flex items-center justify-center gap-1.5 py-2 px-2 rounded text-xs font-medium border transition-colors ${
                  aoiMetrics
                    ? "bg-[#13233d] border-slate-400/15 text-slate-300 hover:border-rose-400/40 hover:text-rose-300 cursor-pointer"
                    : "bg-[#101c30] border-slate-400/10 text-slate-500 cursor-not-allowed"
                }`}
              >
                <Trash2 className="w-3.5 h-3.5" />
                <span>Clear</span>
              </button>
            </div>

            {aoiMetrics ? (
              <div className="rounded-md bg-[#0a1424] border border-slate-400/15 p-3 space-y-2">
                <div className="grid grid-cols-2 gap-2 text-[11px]">
                  <div>
                    <span className="text-slate-400 block">Geodesic Area</span>
                    <span className="font-mono text-slate-100">
                      {aoiMetrics.area_km2.toFixed(2)} km²
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400 block">Hectares / Vertices</span>
                    <span className="font-mono text-slate-100">
                      {aoiMetrics.area_hectares.toLocaleString()} ha · {aoiMetrics.vertex_count}v
                    </span>
                  </div>
                </div>
                <div className="pt-1.5 border-t border-slate-400/10 text-[10px] font-mono text-slate-400 space-y-0.5">
                  <div>
                    Centroid: {aoiMetrics.centroid[1].toFixed(4)}°N,{" "}
                    {aoiMetrics.centroid[0].toFixed(4)}°E
                  </div>
                  <div className="truncate">
                    BBox: [{aoiMetrics.bbox.map((v) => v.toFixed(3)).join(", ")}]
                  </div>
                </div>
              </div>
            ) : (
              <div className="rounded-md bg-[#0a1424] border border-dashed border-slate-400/20 p-3 text-xs text-slate-400 leading-relaxed">
                Click <span className="text-amber-400 font-medium">Draw</span> and click
                points on the map to outline your area of interest. Click the first vertex
                (or double-click) to close the polygon.
              </div>
            )}
          </section>

          {/* Section 2: Temporal Filter */}
          <section className="space-y-2.5">
            <div className="flex items-center justify-between">
              <h2 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                <Calendar className="w-3.5 h-3.5 text-slate-400" />
                <span>2. Observation Window</span>
              </h2>
              <div className="flex items-center gap-1">
                {[
                  { label: "30D", days: 30 },
                  { label: "90D", days: 90 },
                  { label: "6M", days: 180 },
                  { label: "1Y", days: 365 },
                ].map((preset) => (
                  <button
                    key={preset.label}
                    type="button"
                    onClick={() => onApplyDatePreset(preset.days)}
                    className="px-1.5 py-0.5 text-[10px] font-mono rounded bg-[#13233d] hover:bg-slate-700/70 text-slate-300 border border-slate-400/15 cursor-pointer"
                  >
                    {preset.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2.5">
              <label className="block space-y-1">
                <span className="text-[11px] text-slate-400">Start Date</span>
                <input
                  type="date"
                  value={startDate}
                  onChange={(e) => onStartDateChange(e.target.value)}
                  required
                  className="w-full rounded bg-[#0a1424] border border-slate-400/20 px-2.5 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:border-amber-500/70"
                />
              </label>
              <label className="block space-y-1">
                <span className="text-[11px] text-slate-400">End Date</span>
                <input
                  type="date"
                  value={endDate}
                  onChange={(e) => onEndDateChange(e.target.value)}
                  required
                  className="w-full rounded bg-[#0a1424] border border-slate-400/20 px-2.5 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:border-amber-500/70"
                />
              </label>
            </div>
            {dateInvalid && (
              <p className="text-[11px] text-rose-400 flex items-center gap-1">
                <AlertCircle className="w-3.5 h-3.5 shrink-0" />
                <span>Start date must be on or before end date.</span>
              </p>
            )}
          </section>

          {/* Section 3: Cloud Cover */}
          <section className="space-y-2">
            <div className="flex items-center justify-between">
              <label
                htmlFor="cloud-slider"
                className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5"
              >
                <Cloud className="w-3.5 h-3.5 text-slate-400" />
                <span>3. Max Cloud Cover</span>
              </label>
              <div className="flex items-center gap-1">
                <input
                  type="number"
                  min={0}
                  max={100}
                  step={1}
                  value={maxCloudCover}
                  onChange={(e) => {
                    const num = Number(e.target.value);
                    if (!Number.isNaN(num)) {
                      onMaxCloudCoverChange(Math.max(0, Math.min(100, num)));
                    }
                  }}
                  className="w-14 text-right rounded bg-[#0a1424] border border-slate-400/20 px-1.5 py-0.5 text-xs font-mono text-amber-400 focus:outline-none focus:border-amber-500/70"
                />
                <span className="text-xs font-mono text-slate-400">%</span>
              </div>
            </div>
            <input
              id="cloud-slider"
              type="range"
              min={0}
              max={100}
              step={1}
              value={maxCloudCover}
              onChange={(e) => onMaxCloudCoverChange(Number(e.target.value))}
              className="w-full accent-amber-500 cursor-pointer"
            />
            <div className="flex justify-between text-[10px] font-mono text-slate-500">
              <span>0% Clear</span>
              <span>25%</span>
              <span>50%</span>
              <span>100% Any</span>
            </div>
          </section>

          {/* Section 4: STAC Collection */}
          <section className="space-y-2">
            <label
              htmlFor="stac-collection"
              className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5"
            >
              <Database className="w-3.5 h-3.5 text-slate-400" />
              <span>4. STAC Collection</span>
            </label>
            <select
              id="stac-collection"
              value={collection}
              onChange={(e) => onCollectionChange(e.target.value)}
              className="w-full rounded bg-[#0a1424] border border-slate-400/20 px-2.5 py-2 text-xs text-slate-100 focus:outline-none focus:border-amber-500/70"
            >
              {(collections.length > 0
                ? collections
                : [
                    {
                      id: "sentinel-2-l1c",
                      title: "Sentinel-2 Level-1C (TOA, 13 bands · AI Ready)",
                      processing_level: "L1C",
                      band_count: 13,
                      has_b10_cirrus: true,
                      public_https_cogs: true,
                      has_scl_mask: false,
                      notes:
                        "Scientifically compatible 13-band L1C TOA imagery (B01–B12 including B10 Cirrus).",
                    },
                  ]
              ).map((col) => (
                <option key={col.id} value={col.id}>
                  {col.title} ({col.band_count} bands)
                </option>
              ))}
            </select>
            {selectedCollection && (
              <p className="text-[11px] text-slate-400 leading-snug">
                {selectedCollection.notes}
              </p>
            )}
          </section>

          {/* Error Banner */}
          {error && (
            <div className="rounded-md bg-rose-950/50 border border-rose-500/40 p-3 text-xs text-rose-200 flex items-start gap-2">
              <AlertCircle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
              <div className="leading-relaxed">{error}</div>
            </div>
          )}

          {/* Submit CTA */}
          <div className="pt-1">
            <button
              type="submit"
              disabled={!canSearch}
              className={`w-full py-2.5 px-4 rounded-md text-xs font-semibold flex items-center justify-center gap-2 transition-colors ${
                canSearch
                  ? "bg-amber-500 hover:bg-amber-400 text-slate-950 shadow-md cursor-pointer"
                  : "bg-slate-700/50 text-slate-400 cursor-not-allowed"
              }`}
            >
              {loading ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  <span>Querying Element84 STAC…</span>
                </>
              ) : (
                <>
                  <Search className="w-4 h-4" />
                  <span>
                    {observationMode === "sar"
                      ? "Search Sentinel-1 SAR (RTC)"
                      : observationMode === "combined"
                      ? "Search Optical S2 + SAR S1"
                      : "Search Sentinel-2 Imagery"}
                  </span>
                </>
              )}
            </button>
            {!aoiMetrics && (
              <p className="text-[11px] text-slate-500 text-center mt-2">
                Draw an AOI polygon on the map to enable imagery search.
              </p>
            )}
          </div>
        </form>
      ) : activeTab === "history" ? (
        /* Persisted Multimodal Analysis History Tab */
        <div className="flex-1 overflow-y-auto p-3 space-y-3">
          {totalHistoryCount === 0 ? (
            <div className="h-48 flex flex-col items-center justify-center text-center px-4 text-xs text-slate-400 gap-2">
              <History className="w-6 h-6 text-slate-600" />
              <p>
                Completed optical, SAR, and multimodal fusion runs are persisted automatically
                here so you can reopen previous results anytime.
              </p>
            </div>
          ) : (
            <>
              {fusionHistoryItems.length > 0 && (
                <div className="space-y-1.5">
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-cyan-400 px-1">
                    Optical–SAR Fusions ({fusionHistoryItems.length})
                  </p>
                  {fusionHistoryItems.map((item) => (
                    <button
                      key={item.fusion_id}
                      type="button"
                      onClick={() => onReopenFusion(item.fusion_id)}
                      className="w-full text-left rounded-md bg-[#0a1424] hover:bg-[#13233d] border border-cyan-500/25 hover:border-cyan-400/60 p-2.5 space-y-1 transition-colors cursor-pointer"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[11px] font-mono font-semibold text-cyan-200">
                          S2 {item.optical_date} + S1 {item.sar_date}
                        </span>
                        <span className="text-[10px] font-mono text-amber-300">
                          {item.joint_valid_area_km2.toFixed(2)} km²
                        </span>
                      </div>
                      <div className="flex items-center justify-between text-[10px] font-mono text-slate-400">
                        <span>Δ {item.temporal_gap_days}d · Evidence Fusion</span>
                        <span>{item.crs}</span>
                      </div>
                    </button>
                  ))}
                </div>
              )}

              {sarHistoryItems.length > 0 && (
                <div className="space-y-1.5">
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-violet-300 px-1">
                    Sentinel-1 SAR Runs ({sarHistoryItems.length})
                  </p>
                  {sarHistoryItems.map((item) => (
                    <button
                      key={item.sar_analysis_id}
                      type="button"
                      onClick={() => onReopenSarAnalysis(item.sar_analysis_id)}
                      className="w-full text-left rounded-md bg-[#0a1424] hover:bg-[#13233d] border border-violet-500/25 hover:border-violet-400/60 p-2.5 space-y-1 transition-colors cursor-pointer"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[11px] font-mono font-semibold text-violet-200">
                          {item.acquisition_date} · {item.orbit_direction ?? "SAR"}
                        </span>
                        <span className="text-[10px] font-mono text-amber-300">
                          {item.valid_area_km2.toFixed(2)} km²
                        </span>
                      </div>
                      <div className="flex items-center justify-between text-[10px] font-mono text-slate-400">
                        <span>
                          VV {item.vv_mean_db?.toFixed(1) ?? "—"} dB · VH{" "}
                          {item.vh_mean_db?.toFixed(1) ?? "—"} dB
                        </span>
                        <span>{item.crs}</span>
                      </div>
                    </button>
                  ))}
                </div>
              )}

              {historyItems.length > 0 && (
                <div className="space-y-1.5">
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 px-1">
                    Optical S2 Land-Cover Runs ({historyItems.length})
                  </p>
                  {historyItems.map((item) => (
                    <button
                      key={item.analysis_id}
                      type="button"
                      onClick={() => onReopenAnalysis(item.analysis_id)}
                      className="w-full text-left rounded-md bg-[#0a1424] hover:bg-[#13233d] border border-slate-400/15 hover:border-amber-500/45 p-3 space-y-1.5 transition-colors cursor-pointer"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-mono font-semibold text-slate-100">
                          {item.acquisition_date}
                        </span>
                        <span className="text-[10px] font-mono text-amber-300">
                          {item.valid_area_km2.toFixed(2)} km²
                        </span>
                      </div>
                      <p className="text-[10px] font-mono text-slate-400 truncate">
                        {item.scene_id}
                      </p>
                      <div className="flex items-center justify-between text-[10px] text-slate-300 pt-0.5">
                        <span>
                          {item.dominant_class
                            ? `${item.dominant_class} (${item.dominant_class_pct?.toFixed(1)}%)`
                            : item.analysis_id}
                        </span>
                        <span className="font-mono text-slate-500">{item.crs}</span>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      ) : (
        /* Scenes Tab */
        <div className="flex-1 flex flex-col overflow-hidden">
          {/* Scenes Header & Sort */}
          <div className="px-4 py-2.5 border-b border-slate-400/15 bg-[#0a1424]/70 flex items-center justify-between gap-2 shrink-0">
            <div className="text-[11px] text-slate-300">
              {searchResponse ? (
                <span>
                  <strong className="font-mono text-slate-100">
                    {searchResponse.returned_count}
                  </strong>
                  {searchResponse.total_matched != null && (
                    <span className="text-slate-400">
                      {" "}
                      of {searchResponse.total_matched}
                    </span>
                  )}{" "}
                  scenes
                </span>
              ) : (
                <span className="text-slate-400">No search run yet</span>
              )}
            </div>
            <select
              aria-label="Sort scenes"
              value={sortBy}
              onChange={(e) => onSortByChange(e.target.value as SortOption)}
              className="rounded bg-[#13233d] border border-slate-400/20 px-2 py-1 text-[11px] text-slate-200 focus:outline-none focus:border-amber-500/60"
            >
              <option value="balanced">Sort: Best Balanced</option>
              <option value="cloud_asc">Sort: Least Cloudy</option>
              <option value="date_desc">Sort: Most Recent</option>
              <option value="date_asc">Sort: Oldest First</option>
            </select>
          </div>

          {/* Warnings */}
          {searchResponse && searchResponse.warnings.length > 0 && (
            <div className="mx-3 mt-3 rounded-md bg-amber-950/40 border border-amber-500/30 p-2.5 text-[11px] text-amber-200 flex items-start gap-2">
              <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
              <div className="space-y-1">
                {searchResponse.warnings.map((w, i) => (
                  <p key={i}>{w}</p>
                ))}
              </div>
            </div>
          )}

          {/* Scene List */}
          <div className="flex-1 overflow-y-auto p-3 space-y-2.5">
            {sarScenes.length > 0 && (observationMode === "sar" || observationMode === "combined") && (
              <div className="space-y-2 pb-2 border-b border-slate-400/15">
                <p className="text-[10px] font-semibold uppercase tracking-wider text-violet-300 px-0.5 flex items-center gap-1">
                  <Radio className="w-3 h-3" />
                  <span>Sentinel-1 SAR RTC ({sarScenes.length})</span>
                </p>
                {sarScenes.map((sar) => {
                  const isSel = sar.scene_id === selectedSarSceneId;
                  return (
                    <button
                      key={sar.scene_id}
                      type="button"
                      onClick={() => onSelectSarScene(sar)}
                      className={`w-full text-left rounded-md border p-2.5 space-y-1 transition-colors cursor-pointer ${
                        isSel
                          ? "bg-violet-500/15 border-violet-400/70"
                          : "bg-[#0a1424] border-slate-400/15 hover:border-violet-400/40"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-mono font-semibold text-slate-100">
                          {sar.acquisition_date}
                        </span>
                        <span className="text-[10px] font-mono text-violet-300 uppercase">
                          {sar.orbit_direction ?? "IW"} · {sar.polarizations.join("+")}
                        </span>
                      </div>
                      <p className="text-[10px] font-mono text-slate-400 truncate">
                        {sar.scene_id}
                      </p>
                      <div className="flex items-center justify-between text-[10px] text-slate-400">
                        <span>{sar.platform ?? "sentinel-1"} · 10 m RTC</span>
                        <span className="font-mono">{sar.crs ?? "UTM"}</span>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}

            {loading ? (
              <div className="h-48 flex flex-col items-center justify-center text-xs text-slate-400 gap-2">
                <Loader2 className="w-5 h-5 text-amber-400 animate-spin" />
                <span>Searching live satellite STAC catalogs…</span>
              </div>
            ) : scenes.length === 0 && sarScenes.length === 0 ? (
              <div className="h-48 flex flex-col items-center justify-center text-center px-4 text-xs text-slate-400 gap-2">
                <ImageIcon className="w-6 h-6 text-slate-600" />
                <p>
                  {searchResponse
                    ? "No matching scenes found for these filters."
                    : "Run a STAC search from the Query & AOI tab to browse real Sentinel-2 scenes."}
                </p>
              </div>
            ) : (
              scenes.map((scene) => {
                const isSelected = scene.scene_id === selectedSceneId;
                const isHovered = scene.scene_id === hoveredSceneId;
                const cloudVal = scene.cloud_cover ?? 100;
                const cloudColor =
                  cloudVal <= 10
                    ? "text-emerald-400"
                    : cloudVal <= 25
                    ? "text-amber-400"
                    : "text-rose-400";

                return (
                  <button
                    key={scene.scene_id}
                    type="button"
                    onClick={() => onSelectScene(scene)}
                    onMouseEnter={() => onHoverScene(scene.scene_id)}
                    onMouseLeave={() => onHoverScene(null)}
                    className={`w-full text-left rounded-md border p-2.5 flex gap-3 transition-colors cursor-pointer ${
                      isSelected
                        ? "bg-amber-500/12 border-amber-500/70"
                        : isHovered
                        ? "bg-[#162845] border-slate-400/35"
                        : "bg-[#0a1424] border-slate-400/15 hover:border-slate-400/30"
                    }`}
                  >
                    {/* Thumbnail */}
                    <div className="w-16 h-16 rounded bg-[#13233d] border border-slate-400/15 overflow-hidden shrink-0 flex items-center justify-center">
                      {scene.preview.thumbnail_url ? (
                        <img
                          src={scene.preview.thumbnail_url}
                          alt={`RGB preview of ${scene.scene_id}`}
                          className="w-full h-full object-cover"
                          loading="lazy"
                        />
                      ) : (
                        <ImageIcon className="w-5 h-5 text-slate-500" />
                      )}
                    </div>

                    {/* Details */}
                    <div className="min-w-0 flex-1 flex flex-col justify-between">
                      <div>
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-mono font-semibold text-slate-100">
                            {scene.acquisition_date}
                          </span>
                          <span className={`text-[11px] font-mono font-medium ${cloudColor}`}>
                            {scene.cloud_cover != null
                              ? `${scene.cloud_cover.toFixed(1)}% cloud`
                              : "N/A"}
                          </span>
                        </div>
                        <p className="text-[10px] font-mono text-slate-400 truncate mt-0.5">
                          {scene.scene_id}
                        </p>
                      </div>

                      <div className="flex flex-wrap items-center gap-1.5 mt-2">
                        {scene.mgrs_tile && (
                          <span className="px-1.5 py-0.5 rounded bg-slate-800 text-[10px] font-mono text-slate-300">
                            T{scene.mgrs_tile}
                          </span>
                        )}
                        <span className="px-1.5 py-0.5 rounded bg-slate-800 text-[10px] font-mono text-slate-300">
                          {scene.processing_level}
                        </span>
                        <span className="px-1.5 py-0.5 rounded bg-slate-800 text-[10px] font-mono text-slate-300">
                          {scene.available_spectral_bands.length}/13 bands
                        </span>
                        {scene.compatibility.ready_for_real_inference ? (
                          <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-[10px] font-mono text-emerald-300">
                            AI Ready
                          </span>
                        ) : scene.missing_model_bands.includes("B10") ? (
                          <span className="px-1.5 py-0.5 rounded bg-amber-500/15 text-[10px] font-mono text-amber-300">
                            No B10
                          </span>
                        ) : null}
                      </div>
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </div>
      )}
    </aside>
  );
}
