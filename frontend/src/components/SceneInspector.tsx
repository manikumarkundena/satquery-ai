"use client";

import {
  AlertCircle,
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Cpu,
  Download,
  ExternalLink,
  Eye,
  EyeOff,
  Layers,
  Loader2,
  Lock,
  Play,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-react";
import { IntelligencePanel } from "@/components/IntelligencePanel";
import type {
  ActiveMapOverlay,
  AnalysisRunResponse,
  ConversationTurn,
  LockedModelBaseline,
  MultimodalFusionResponse,
  NLQueryResponse,
  ObservationMode,
  SARAnalysisResponse,
  SARSceneResult,
  SceneResult,
  SpectralIndexResponse,
  SpectralIndexType,
  TemporalCompareResponse,
} from "@/types/geospatial";

interface SceneInspectorProps {
  mode: "scene" | "intelligence" | "baseline";
  observationMode: ObservationMode;
  scene: SceneResult | null;
  selectedSarScene: SARSceneResult | null;
  scenes: SceneResult[];
  sarScenes: SARSceneResult[];
  baseline: LockedModelBaseline | null;
  showPreviewOverlay: boolean;
  previewOpacity: number;
  onTogglePreviewOverlay: () => void;
  onPreviewOpacityChange: (val: number) => void;
  hasAoi: boolean;
  aoiAreaKm2: number | null;
  analysisLoading: boolean;
  analysisError: string | null;
  analysisResult: AnalysisRunResponse | null;
  showSegOverlay: boolean;
  segOpacity: number;
  highlightedClassId: number | null;
  onRunSegmentation: () => void;
  onToggleSegOverlay: () => void;
  onSegOpacityChange: (val: number) => void;
  onHighlightClass: (classId: number | null) => void;
  nlqLoading: boolean;
  nlqResponse: NLQueryResponse | null;
  nlqError: string | null;
  conversationHistory: ConversationTurn[];
  spectralResult: SpectralIndexResponse | null;
  temporalResult: TemporalCompareResponse | null;
  sarResult: SARAnalysisResponse | null;
  fusionResult: MultimodalFusionResponse | null;
  onAskQuery: (query: string) => void;
  onResetConversation: () => void;
  onRunSpectralIndex: (indexType: SpectralIndexType) => void;
  onRunTemporalCompare: (beforeSceneId: string, afterSceneId: string) => void;
  onRunSarAnalysis: (sarSceneId: string) => void;
  onRunMultimodalFusion: (opticalSceneId: string, sarSceneId: string) => void;
  onSetMapOverlay: (overlay: ActiveMapOverlay | null) => void;
  onSwitchMode: (mode: "scene" | "intelligence" | "baseline") => void;
  onClose: () => void;
}

const ALL_13_BANDS = [
  "B01",
  "B02",
  "B03",
  "B04",
  "B05",
  "B06",
  "B07",
  "B08",
  "B8A",
  "B09",
  "B10",
  "B11",
  "B12",
];

export function SceneInspector({
  mode,
  observationMode,
  scene,
  selectedSarScene,
  scenes,
  sarScenes,
  baseline,
  showPreviewOverlay,
  previewOpacity,
  onTogglePreviewOverlay,
  onPreviewOpacityChange,
  hasAoi,
  aoiAreaKm2,
  analysisLoading,
  analysisError,
  analysisResult,
  showSegOverlay,
  segOpacity,
  highlightedClassId,
  onRunSegmentation,
  onToggleSegOverlay,
  onSegOpacityChange,
  onHighlightClass,
  nlqLoading,
  nlqResponse,
  nlqError,
  conversationHistory,
  spectralResult,
  temporalResult,
  sarResult,
  fusionResult,
  onAskQuery,
  onResetConversation,
  onRunSpectralIndex,
  onRunTemporalCompare,
  onRunSarAnalysis,
  onRunMultimodalFusion,
  onSetMapOverlay,
  onSwitchMode,
  onClose,
}: SceneInspectorProps) {
  const isCompatible = Boolean(scene?.compatibility.ready_for_real_inference);
  const aoiTooLarge = aoiAreaKm2 !== null && aoiAreaKm2 > 100.0;
  const canRun = isCompatible && hasAoi && !aoiTooLarge && !analysisLoading;

  const activeResult =
    analysisResult && (!scene || analysisResult.scene_id === scene.scene_id)
      ? analysisResult
      : null;

  return (
    <aside className="w-full md:w-[388px] lg:w-[412px] h-full bg-[#060C14] border-l border-[#79CFE5]/14 flex flex-col shrink-0 z-20 overflow-hidden">
      {/* Header */}
      <div className="px-3 py-2.5 border-b border-[#79CFE5]/14 bg-[#030609] flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-1">
          {(scene || activeResult) && (
            <button
              type="button"
              onClick={() => onSwitchMode("scene")}
              className={`px-2 py-1 rounded text-xs font-medium transition-colors cursor-pointer ${
                mode === "scene"
                  ? "bg-[#79CFE5]/18 text-[#79CFE5]"
                  : "text-[#9EB0C2] hover:text-[#E9F0F6]"
              }`}
            >
              Scene
            </button>
          )}
          <button
            type="button"
            onClick={() => onSwitchMode("intelligence")}
            className={`px-2 py-1 rounded text-xs font-medium flex items-center gap-1 transition-colors cursor-pointer ${
              mode === "intelligence"
                ? "bg-[#79CFE5]/18 text-[#79CFE5]"
                : "text-[#9EB0C2] hover:text-[#E9F0F6]"
            }`}
          >
            <Sparkles className="w-3 h-3" />
            <span>Intelligence</span>
          </button>
          <button
            type="button"
            onClick={() => onSwitchMode("baseline")}
            className={`px-2 py-1 rounded text-xs font-medium transition-colors cursor-pointer ${
              mode === "baseline"
                ? "bg-[#79CFE5]/18 text-[#79CFE5]"
                : "text-[#9EB0C2] hover:text-[#E9F0F6]"
            }`}
          >
            Model
          </button>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="p-1 text-slate-400 hover:text-slate-100 rounded hover:bg-slate-700/40 cursor-pointer"
          aria-label="Close inspector"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Body */}
      <div className="flex-1 overflow-y-auto p-4 space-y-5">
        {mode === "intelligence" ? (
          <IntelligencePanel
            hasAoi={hasAoi}
            observationMode={observationMode}
            selectedScene={scene}
            selectedSarScene={selectedSarScene}
            scenes={scenes}
            sarScenes={sarScenes}
            nlqLoading={nlqLoading}
            nlqResponse={nlqResponse}
            nlqError={nlqError}
            conversationHistory={conversationHistory}
            spectralResult={spectralResult}
            temporalResult={temporalResult}
            sarResult={sarResult}
            fusionResult={fusionResult}
            onAskQuery={onAskQuery}
            onResetConversation={onResetConversation}
            onRunSpectralIndex={onRunSpectralIndex}
            onRunTemporalCompare={onRunTemporalCompare}
            onRunSarAnalysis={onRunSarAnalysis}
            onRunMultimodalFusion={onRunMultimodalFusion}
            onSetMapOverlay={onSetMapOverlay}
          />
        ) : mode === "scene" && (scene || activeResult) ? (
          <>
            {/* Live Segmentation Output Panel */}
            {activeResult && (
              <section className="rounded-md bg-[#0a1424] border border-emerald-500/40 p-3.5 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5">
                    <BarChart3 className="w-4 h-4 text-emerald-400" />
                    <h3 className="text-xs font-semibold text-emerald-200">
                      Land-Cover Prediction
                    </h3>
                  </div>
                  <span className="text-[10px] font-mono text-slate-400">
                    {activeResult.crs} · {activeResult.pixel_resolution_m}m
                  </span>
                </div>

                {/* Explicit Model Prediction vs Ground Truth Notice */}
                <div className="text-[10px] text-amber-200/90 bg-amber-950/30 border border-amber-500/25 rounded px-2 py-1">
                  Model prediction (MS13 U-Net, 58.01% val mIoU) — not verified ground truth.
                  Click any class below to highlight it on the map.
                </div>

                {/* Overlay Opacity & Reset */}
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={onToggleSegOverlay}
                    className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded text-xs font-medium border transition-colors cursor-pointer ${
                      showSegOverlay
                        ? "bg-amber-500/20 border-amber-500/60 text-amber-300"
                        : "bg-[#13233d] border-slate-400/15 text-slate-200 hover:border-amber-500/40"
                    }`}
                  >
                    {showSegOverlay ? (
                      <>
                        <Eye className="w-3.5 h-3.5" />
                        <span>Overlay On</span>
                      </>
                    ) : (
                      <>
                        <EyeOff className="w-3.5 h-3.5" />
                        <span>Show Overlay</span>
                      </>
                    )}
                  </button>
                  <div className="flex items-center gap-1.5 flex-1">
                    <span className="text-[10px] font-mono text-slate-400">
                      {Math.round(segOpacity * 100)}%
                    </span>
                    <input
                      type="range"
                      aria-label="Segmentation overlay opacity"
                      min={10}
                      max={100}
                      value={Math.round(segOpacity * 100)}
                      onChange={(e) => onSegOpacityChange(Number(e.target.value) / 100)}
                      disabled={!showSegOverlay}
                      className="w-full accent-amber-500 cursor-pointer disabled:opacity-40"
                    />
                  </div>
                </div>

                {/* Summary Area Stats */}
                <div className="grid grid-cols-2 gap-2 text-[11px] bg-[#101e34] rounded p-2 border border-slate-400/10">
                  <div>
                    <span className="text-slate-400 block text-[10px]">Valid AOI Area</span>
                    <span className="font-mono text-slate-100">
                      {activeResult.valid_area_km2.toFixed(3)} km²
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400 block text-[10px]">Cloud / Masked</span>
                    <span className="font-mono text-slate-100">
                      {activeResult.cloud_masked_pixels.toLocaleString()} px
                    </span>
                  </div>
                </div>

                {/* Interactive Class Highlight Rows */}
                <div className="space-y-1">
                  {highlightedClassId !== null && (
                    <button
                      type="button"
                      onClick={() => onHighlightClass(null)}
                      className="text-[10px] text-amber-400 hover:text-amber-300 underline mb-1 cursor-pointer"
                    >
                      Reset to all 8 classes
                    </button>
                  )}
                  {activeResult.class_statistics.map((cls) => {
                    const isHl = highlightedClassId === cls.class_id;
                    return (
                      <button
                        key={cls.class_id}
                        type="button"
                        onClick={() =>
                          onHighlightClass(isHl ? null : cls.class_id)
                        }
                        className={`w-full text-left p-1 rounded transition-colors cursor-pointer space-y-0.5 ${
                          isHl
                            ? "bg-amber-500/15 ring-1 ring-amber-500/50"
                            : "hover:bg-slate-800/60"
                        }`}
                        title={`Click to highlight predicted ${cls.class_name} on map`}
                      >
                        <div className="flex items-center justify-between text-[11px]">
                          <div className="flex items-center gap-2 min-w-0">
                            <span
                              className="w-2.5 h-2.5 rounded-sm shrink-0 border border-white/25"
                              style={{ backgroundColor: cls.color_hex }}
                            />
                            <span className="text-slate-200 truncate">
                              {cls.class_name}
                            </span>
                          </div>
                          <div className="font-mono text-[10px] text-slate-300 shrink-0 ml-2">
                            {cls.area_km2.toFixed(3)} km² ({cls.percentage_valid.toFixed(1)}%)
                          </div>
                        </div>
                        <div className="w-full h-1.5 rounded-full bg-slate-800 overflow-hidden">
                          <div
                            className="h-full rounded-full"
                            style={{
                              width: `${Math.min(100, Math.max(0, cls.percentage_valid))}%`,
                              backgroundColor: cls.color_hex,
                            }}
                          />
                        </div>
                      </button>
                    );
                  })}
                </div>

                {/* Quality Warnings */}
                {activeResult.quality_warnings && activeResult.quality_warnings.length > 0 && (
                  <div className="rounded bg-[#08111f] border border-amber-500/20 p-2 space-y-1 text-[10px] text-slate-300">
                    <div className="font-semibold text-amber-300 flex items-center gap-1">
                      <AlertTriangle className="w-3 h-3" />
                      <span>Data Quality &amp; Uncertainty Notes</span>
                    </div>
                    {activeResult.quality_warnings.slice(0, 3).map((w, i) => (
                      <p key={i} className="leading-snug">
                        • {w}
                      </p>
                    ))}
                  </div>
                )}

                {/* Verified Diagnostics */}
                <div className="pt-2 border-t border-slate-400/15 text-[10px] font-mono text-slate-400 space-y-0.5">
                  <div>
                    ID: {activeResult.analysis_id} ·{" "}
                    {activeResult.reused_from_cache ? "Persisted" : "Fresh Run"}
                  </div>
                  <div>
                    Tensor: [{activeResult.tensor_diagnostics.tensor_shape.join("×")}] ·{" "}
                    {activeResult.tensor_diagnostics.num_tiles} tiles (
                    {activeResult.tensor_diagnostics.device})
                  </div>
                  <div>
                    Offset: {activeResult.tensor_diagnostics.radiometric_offset_source || "STAC"} ·{" "}
                    Infer: {activeResult.tensor_diagnostics.inference_time_ms.toFixed(0)} ms
                  </div>
                </div>

                <a
                  href={activeResult.geotiff_download_url}
                  download
                  className="w-full py-2 px-3 rounded bg-[#13233d] hover:bg-[#1a3052] border border-slate-400/20 text-xs font-medium text-slate-100 flex items-center justify-center gap-1.5 transition-colors"
                >
                  <Download className="w-3.5 h-3.5 text-amber-400" />
                  <span>Download Georeferenced GeoTIFF</span>
                </a>
              </section>
            )}

            {/* Scene Preview & Controls */}
            {scene && (
              <>
                <div className="space-y-2">
                  <div className="relative aspect-[4/3] w-full rounded-md overflow-hidden bg-[#08111f] border border-slate-400/20 flex items-center justify-center">
                    {scene.preview.thumbnail_url ? (
                      <img
                        src={scene.preview.thumbnail_url}
                        alt={`True-color preview for ${scene.scene_id}`}
                        className="w-full h-full object-cover"
                      />
                    ) : (
                      <div className="text-center px-4 text-xs text-slate-400">
                        No public JPEG preview available for this scene.
                      </div>
                    )}
                    <div className="absolute top-2 left-2 px-2 py-0.5 rounded bg-[#08111f]/85 border border-slate-400/20 text-[10px] font-mono text-slate-200">
                      {scene.processing_level} · {scene.acquisition_date}
                    </div>
                    {scene.cloud_cover != null && (
                      <div className="absolute top-2 right-2 px-2 py-0.5 rounded bg-[#08111f]/85 border border-slate-400/20 text-[10px] font-mono text-amber-300">
                        {scene.cloud_cover.toFixed(1)}% Cloud
                      </div>
                    )}
                  </div>

                  {scene.preview.thumbnail_url && scene.bbox && (
                    <div className="rounded-md bg-[#0a1424] border border-slate-400/15 p-2.5 flex items-center justify-between gap-3">
                      <button
                        type="button"
                        onClick={onTogglePreviewOverlay}
                        className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded text-xs font-medium border transition-colors cursor-pointer ${
                          showPreviewOverlay
                            ? "bg-amber-500/20 border-amber-500/60 text-amber-300"
                            : "bg-[#13233d] border-slate-400/15 text-slate-200 hover:border-amber-500/40"
                        }`}
                      >
                        {showPreviewOverlay ? (
                          <>
                            <Eye className="w-3.5 h-3.5" />
                            <span>Preview On</span>
                          </>
                        ) : (
                          <>
                            <EyeOff className="w-3.5 h-3.5" />
                            <span>Scene Preview</span>
                          </>
                        )}
                      </button>
                      <div className="flex items-center gap-2 flex-1">
                        <span className="text-[10px] font-mono text-slate-400">Opacity</span>
                        <input
                          type="range"
                          min={15}
                          max={100}
                          value={Math.round(previewOpacity * 100)}
                          onChange={(e) =>
                            onPreviewOpacityChange(Number(e.target.value) / 100)
                          }
                          disabled={!showPreviewOverlay}
                          className="w-full accent-amber-500 cursor-pointer disabled:opacity-40"
                        />
                      </div>
                    </div>
                  )}
                </div>

                {/* Model Compatibility & Execution Action */}
                <section
                  className={`rounded-md border p-3.5 space-y-2.5 ${
                    isCompatible
                      ? "bg-emerald-950/25 border-emerald-500/35"
                      : "bg-amber-950/30 border-amber-500/35"
                  }`}
                >
                  <div className="flex items-start gap-2">
                    {isCompatible ? (
                      <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                    ) : (
                      <ShieldAlert className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                    )}
                    <div>
                      <h3
                        className={`text-xs font-semibold ${
                          isCompatible ? "text-emerald-200" : "text-amber-200"
                        }`}
                      >
                        {isCompatible
                          ? "13-Band L1C Compatible · Ready for Inference"
                          : "Segmentation Rejected · Incompatible Spectral Input"}
                      </h3>
                      <p className="text-[11px] text-slate-300 mt-0.5 leading-relaxed">
                        {scene.compatibility.recommended_action}
                      </p>
                    </div>
                  </div>

                  {scene.compatibility.blockers.length > 0 && (
                    <div className="space-y-1.5">
                      {scene.compatibility.blockers.map((blocker, idx) => (
                        <div
                          key={idx}
                          className="text-[11px] text-rose-200 bg-rose-950/40 border border-rose-500/25 rounded p-2 leading-relaxed"
                        >
                          {blocker}
                        </div>
                      ))}
                    </div>
                  )}

                  {scene.compatibility.warnings.length > 0 && (
                    <div className="space-y-1.5">
                      {scene.compatibility.warnings.map((warn, idx) => (
                        <div
                          key={idx}
                          className="text-[11px] text-amber-200/90 bg-[#0a1424] border border-amber-500/20 rounded p-2 leading-relaxed flex items-start gap-1.5"
                        >
                          <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
                          <span>{warn}</span>
                        </div>
                      ))}
                    </div>
                  )}

                  {aoiTooLarge && isCompatible && (
                    <div className="text-[11px] text-amber-200 bg-amber-950/50 border border-amber-500/35 rounded p-2 flex items-start gap-1.5">
                      <AlertCircle className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
                      <span>
                        AOI area ({aoiAreaKm2?.toFixed(1)} km²) exceeds the 100 km² interactive
                        limit. Resize or redraw a smaller AOI.
                      </span>
                    </div>
                  )}

                  {analysisError && (
                    <div className="text-[11px] text-rose-200 bg-rose-950/50 border border-rose-500/40 rounded p-2 flex items-start gap-1.5">
                      <AlertCircle className="w-3.5 h-3.5 text-rose-400 shrink-0 mt-0.5" />
                      <span>{analysisError}</span>
                    </div>
                  )}

                  {isCompatible ? (
                    <button
                      type="button"
                      disabled={!canRun}
                      onClick={onRunSegmentation}
                      className={`w-full py-2.5 px-3 rounded text-xs font-semibold flex items-center justify-center gap-2 transition-colors ${
                        canRun
                          ? "bg-amber-500 hover:bg-amber-400 text-slate-950 shadow-md cursor-pointer"
                          : "bg-slate-700/60 text-slate-400 cursor-not-allowed"
                      }`}
                    >
                      {analysisLoading ? (
                        <>
                          <Loader2 className="w-4 h-4 animate-spin" />
                          <span>Acquiring 13 Bands &amp; Running MS13 U-Net…</span>
                        </>
                      ) : (
                        <>
                          <Play className="w-3.5 h-3.5 fill-current" />
                          <span>
                            {activeResult
                              ? "Re-run Land-Cover Segmentation"
                              : "Run Land-Cover Segmentation"}
                          </span>
                        </>
                      )}
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled
                      className="w-full py-2 px-3 rounded bg-slate-800/80 border border-slate-500/25 text-xs font-medium text-slate-400 flex items-center justify-center gap-1.5 cursor-not-allowed"
                    >
                      <Lock className="w-3.5 h-3.5" />
                      <span>Incompatible (Select sentinel-2-l1c 13-Band Scene)</span>
                    </button>
                  )}
                </section>

                {/* 13-Band Availability Matrix */}
                <section className="space-y-2">
                  <div className="flex items-center justify-between">
                    <h3 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                      <Layers className="w-3.5 h-3.5" />
                      <span>Spectral Band Alignment</span>
                    </h3>
                    <span className="text-[11px] font-mono text-slate-300">
                      {scene.available_spectral_bands.length}/13 bands
                    </span>
                  </div>
                  <div className="grid grid-cols-5 gap-1.5">
                    {ALL_13_BANDS.map((band) => {
                      const present = scene.available_spectral_bands.includes(band);
                      return (
                        <div
                          key={band}
                          className={`px-1.5 py-1 rounded text-center text-[11px] font-mono border ${
                            present
                              ? "bg-emerald-950/40 border-emerald-500/30 text-emerald-300"
                              : "bg-rose-950/40 border-rose-500/40 text-rose-300 line-through"
                          }`}
                        >
                          {band}
                        </div>
                      );
                    })}
                    <div
                      className={`col-span-2 px-1.5 py-1 rounded text-center text-[11px] font-mono border ${
                        scene.has_scl_mask
                          ? "bg-sky-950/40 border-sky-500/30 text-sky-300"
                          : "bg-slate-800/60 border-slate-500/20 text-slate-400"
                      }`}
                    >
                      {scene.has_scl_mask ? "SCL Mask ✓" : "L1C QA Mask"}
                    </div>
                  </div>
                </section>

                {/* Scene Metadata */}
                <section className="space-y-2">
                  <div className="flex items-center justify-between">
                    <h3 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                      Scene Metadata
                    </h3>
                    {scene.stac_item_url && (
                      <a
                        href={scene.stac_item_url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-[11px] text-amber-400 hover:text-amber-300 flex items-center gap-1"
                      >
                        <span>STAC JSON</span>
                        <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                  </div>

                  <div className="rounded-md bg-[#0a1424] border border-slate-400/15 p-3 space-y-2 text-xs">
                    <div>
                      <span className="text-[10px] text-slate-400 block">Scene ID</span>
                      <span className="font-mono text-[11px] text-slate-100 break-all">
                        {scene.scene_id}
                      </span>
                    </div>
                    <div className="grid grid-cols-2 gap-2.5 pt-1 border-t border-slate-400/10">
                      <div>
                        <span className="text-[10px] text-slate-400 block">Acquisition UTC</span>
                        <span className="font-mono text-[11px] text-slate-200">
                          {scene.acquisition_datetime.replace("T", " ").slice(0, 19)}Z
                        </span>
                      </div>
                      <div>
                        <span className="text-[10px] text-slate-400 block">Platform</span>
                        <span className="font-mono text-[11px] text-slate-200 uppercase">
                          {scene.platform || "Sentinel-2"}
                        </span>
                      </div>
                      <div>
                        <span className="text-[10px] text-slate-400 block">MGRS / EPSG</span>
                        <span className="font-mono text-[11px] text-slate-200">
                          {scene.mgrs_tile || "—"} / {scene.epsg ? `EPSG:${scene.epsg}` : "—"}
                        </span>
                      </div>
                      <div>
                        <span className="text-[10px] text-slate-400 block">
                          Processing Baseline
                        </span>
                        <span className="font-mono text-[11px] text-slate-200">
                          {scene.processing_baseline || "Unknown"}
                        </span>
                      </div>
                    </div>
                  </div>
                </section>
              </>
            )}
          </>
        ) : baseline ? (
          /* Locked ML Baseline View */
          <>
            <div className="rounded-md bg-[#0a1424] border border-amber-500/30 p-3.5 space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Cpu className="w-4 h-4 text-amber-400" />
                  <h3 className="text-xs font-semibold text-slate-100">
                    Locked Validation Champion
                  </h3>
                </div>
                <span className="px-2 py-0.5 rounded bg-emerald-950/60 border border-emerald-500/35 text-[10px] font-mono text-emerald-300 flex items-center gap-1">
                  <CheckCircle2 className="w-3 h-3" />
                  Verified
                </span>
              </div>

              <div className="text-[11px] font-mono text-amber-300 break-all">
                {baseline.checkpoint_path}
              </div>

              <div className="grid grid-cols-3 gap-2 pt-1">
                <div className="rounded bg-[#13233d] p-2 text-center">
                  <span className="text-[10px] text-slate-400 block">Val mIoU</span>
                  <span className="text-sm font-mono font-semibold text-slate-50">
                    {baseline.validation_miou != null
                      ? `${(baseline.validation_miou * 100).toFixed(2)}%`
                      : "—"}
                  </span>
                </div>
                <div className="rounded bg-[#13233d] p-2 text-center">
                  <span className="text-[10px] text-slate-400 block">Macro F1</span>
                  <span className="text-sm font-mono font-semibold text-slate-50">
                    {baseline.validation_macro_f1 != null
                      ? `${(baseline.validation_macro_f1 * 100).toFixed(2)}%`
                      : "—"}
                  </span>
                </div>
                <div className="rounded bg-[#13233d] p-2 text-center">
                  <span className="text-[10px] text-slate-400 block">Overall Acc</span>
                  <span className="text-sm font-mono font-semibold text-slate-50">
                    {baseline.validation_overall_accuracy != null
                      ? `${(baseline.validation_overall_accuracy * 100).toFixed(2)}%`
                      : "—"}
                  </span>
                </div>
              </div>

              <div className="text-[11px] text-slate-300 space-y-1 pt-2 border-t border-slate-400/15">
                <div>
                  <span className="text-slate-400">Architecture: </span>
                  <span className="font-mono text-[10px]">{baseline.architecture}</span>
                </div>
                <div>
                  <span className="text-slate-400">Training Domain: </span>
                  <span>{baseline.training_domain}</span>
                </div>
                <div>
                  <span className="text-slate-400">Test Partition: </span>
                  <span className="text-emerald-300">Strictly Untouched (986 patches)</span>
                </div>
              </div>
            </div>

            <section className="space-y-2">
              <h3 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Land-Cover Taxonomy ({baseline.num_classes} Classes)
              </h3>
              <div className="grid grid-cols-2 gap-1.5">
                {baseline.classes.map((cls) => (
                  <div
                    key={cls.id}
                    className="flex items-center gap-2 px-2.5 py-1.5 rounded bg-[#0a1424] border border-slate-400/15 text-xs text-slate-200"
                  >
                    <span
                      className="w-3 h-3 rounded-sm shrink-0 border border-white/20"
                      style={{ backgroundColor: cls.color_hex }}
                    />
                    <span className="font-mono text-[10px] text-slate-400">
                      {cls.id}
                    </span>
                    <span className="truncate">{cls.name}</span>
                  </div>
                ))}
              </div>
            </section>

            <section className="rounded-md bg-emerald-950/25 border border-emerald-500/30 p-3 text-[11px] text-emerald-100/90 leading-relaxed space-y-1.5">
              <div className="font-semibold text-emerald-300 flex items-center gap-1.5">
                <ShieldCheck className="w-3.5 h-3.5" />
                <span>Spectral Compatibility Policy</span>
              </div>
              <p>{baseline.inference_gate_reason}</p>
            </section>
          </>
        ) : (
          <div className="text-xs text-slate-400">Loading model baseline…</div>
        )}
      </div>
    </aside>
  );
}
