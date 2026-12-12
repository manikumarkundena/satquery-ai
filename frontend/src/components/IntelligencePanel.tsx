"use client";

import {
  Activity,
  AlertTriangle,
  ArrowRight,
  ChevronDown,
  ChevronRight,
  Clock,
  Download,
  GitCompare,
  Layers,
  Loader2,
  MessageSquare,
  Radio,
  Send,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { FormEvent, useState } from "react";
import type {
  ActiveMapOverlay,
  ConversationTurn,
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

interface IntelligencePanelProps {
  hasAoi: boolean;
  observationMode: ObservationMode;
  selectedScene: SceneResult | null;
  selectedSarScene: SARSceneResult | null;
  scenes: SceneResult[];
  sarScenes: SARSceneResult[];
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
}

const SUGGESTED_QUERIES = [
  "What percentage of this region is built-up and calculate NDVI?",
  "Compare water bodies using both optical and SAR sensors.",
  "Show corroborated candidate changes between two dates.",
  "Highlight the predicted water bodies.",
  "Run Sentinel-1 SAR backscatter analysis.",
  "How much of the AOI was excluded because of clouds?",
  "What are the limitations of this analysis?",
];

const SOURCE_LABELS: Record<string, { label: string; tone: string }> = {
  satellite_metadata: {
    label: "Satellite Metadata",
    tone: "bg-slate-800/80 border-slate-500/35 text-slate-300",
  },
  segmentation_prediction: {
    label: "Model Prediction",
    tone: "bg-amber-950/50 border-amber-500/35 text-amber-300",
  },
  spectral_measurement: {
    label: "Spectral Index",
    tone: "bg-sky-950/50 border-sky-500/35 text-sky-300",
  },
  sar_measurement: {
    label: "SAR Backscatter",
    tone: "bg-violet-950/50 border-violet-500/35 text-violet-300",
  },
  visual_model_interpretation: {
    label: "VLM Visual",
    tone: "bg-emerald-950/50 border-emerald-500/35 text-emerald-300",
  },
};

export function IntelligencePanel({
  hasAoi,
  observationMode,
  selectedScene,
  selectedSarScene,
  scenes,
  sarScenes,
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
}: IntelligencePanelProps) {
  const [queryText, setQueryText] = useState("");
  const [showTrace, setShowTrace] = useState(true);
  const [showMatrix, setShowMatrix] = useState(false);
  const [wipePercent, setWipePercent] = useState(50);
  const [fusionWipePercent, setFusionWipePercent] = useState(50);

  const l1cScenes = scenes.filter((s) => s.compatibility.ready_for_real_inference);
  const rtcSarScenes = sarScenes.filter((s) => s.compatible_for_rtc_analysis);

  const [compareBeforeId, setCompareBeforeId] = useState<string>("");
  const [compareAfterId, setCompareAfterId] = useState<string>("");

  const effectiveBefore =
    compareBeforeId ||
    (l1cScenes.length >= 2 ? l1cScenes[l1cScenes.length - 1].scene_id : "");
  const effectiveAfter =
    compareAfterId ||
    selectedScene?.scene_id ||
    (l1cScenes.length >= 1 ? l1cScenes[0].scene_id : "");

  const effectiveOpticalForFusion =
    (selectedScene?.compatibility.ready_for_real_inference
      ? selectedScene.scene_id
      : null) || (l1cScenes[0]?.scene_id ?? "");
  const effectiveSarId =
    selectedSarScene?.scene_id || (rtcSarScenes[0]?.scene_id ?? "");

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const trimmed = queryText.trim();
    if (!trimmed || nlqLoading) return;
    setQueryText("");
    onAskQuery(trimmed);
  }

  return (
    <div className="space-y-4">
      {/* Conversational Query Input */}
      <form onSubmit={handleSubmit} className="space-y-2">
        <div className="flex items-center justify-between">
          <label
            htmlFor="nlq-input"
            className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5"
          >
            <Sparkles className="w-3.5 h-3.5 text-amber-400" />
            <span>Multimodal Geospatial Intelligence</span>
          </label>
          <div className="flex items-center gap-1.5">
            <span className="text-[10px] font-mono text-slate-400 uppercase">
              {observationMode} · {hasAoi ? "AOI Bound" : "No AOI"}
            </span>
            {conversationHistory.length > 0 && (
              <button
                type="button"
                onClick={onResetConversation}
                className="text-[10px] text-slate-400 hover:text-amber-300 underline cursor-pointer"
              >
                New
              </button>
            )}
          </div>
        </div>

        <div className="flex gap-1.5">
          <input
            id="nlq-input"
            type="text"
            value={queryText}
            onChange={(e) => setQueryText(e.target.value)}
            placeholder="Ask compound or follow-up questions (optical, SAR, change)…"
            className="flex-1 rounded bg-[#0a1424] border border-slate-400/20 px-2.5 py-2 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-amber-500/70"
          />
          <button
            type="submit"
            disabled={!queryText.trim() || nlqLoading}
            className={`px-3 py-2 rounded text-xs font-semibold flex items-center gap-1 transition-colors ${
              queryText.trim() && !nlqLoading
                ? "bg-amber-500 hover:bg-amber-400 text-slate-950 cursor-pointer"
                : "bg-slate-700/60 text-slate-400 cursor-not-allowed"
            }`}
            aria-label="Run geospatial query"
          >
            {nlqLoading ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Send className="w-3.5 h-3.5" />
            )}
          </button>
        </div>

        {/* Suggested Queries */}
        <div className="flex flex-wrap gap-1 pt-0.5">
          {SUGGESTED_QUERIES.map((sq) => (
            <button
              key={sq}
              type="button"
              disabled={nlqLoading}
              onClick={() => onAskQuery(sq)}
              className="text-left px-2 py-1 rounded bg-[#13233d] hover:bg-[#1a3052] border border-slate-400/15 text-[10px] text-slate-300 hover:text-slate-100 transition-colors cursor-pointer disabled:opacity-50"
            >
              {sq}
            </button>
          ))}
        </div>
      </form>

      {/* Deterministic Quick Tools: Spectral Indices, SAR Backscatter, Optical-SAR Fusion, Two-Date Compare */}
      <div className="rounded-md bg-[#0a1424] border border-slate-400/15 p-2.5 space-y-2.5">
        <div className="flex items-center justify-between">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            Spectral Indices (S2)
          </span>
          <div className="flex gap-1">
            {(["NDVI", "NDWI", "NDBI"] as SpectralIndexType[]).map((idx) => (
              <button
                key={idx}
                type="button"
                disabled={!hasAoi || !selectedScene || nlqLoading}
                onClick={() => onRunSpectralIndex(idx)}
                className="px-2 py-1 rounded bg-[#13233d] hover:border-amber-500/50 border border-slate-400/20 text-[10px] font-mono text-slate-200 cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
              >
                {idx}
              </button>
            ))}
          </div>
        </div>

        {/* Sentinel-1 SAR & Optical-SAR Fusion Controls */}
        {(effectiveSarId || observationMode !== "optical") && (
          <div className="pt-2 border-t border-slate-400/10 space-y-1.5">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-violet-300 flex items-center gap-1">
              <Radio className="w-3 h-3" />
              <span>Sentinel-1 SAR &amp; Optical–SAR Fusion</span>
            </span>
            <div className="grid grid-cols-2 gap-1.5">
              <button
                type="button"
                disabled={!hasAoi || !effectiveSarId || nlqLoading}
                onClick={() => effectiveSarId && onRunSarAnalysis(effectiveSarId)}
                className="py-1.5 px-2 rounded bg-violet-950/40 hover:bg-violet-900/50 border border-violet-400/35 text-[10px] font-medium text-violet-200 cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
              >
                Analyze S1 SAR (dB)
              </button>
              <button
                type="button"
                disabled={
                  !hasAoi ||
                  !effectiveOpticalForFusion ||
                  !effectiveSarId ||
                  nlqLoading
                }
                onClick={() =>
                  effectiveOpticalForFusion &&
                  effectiveSarId &&
                  onRunMultimodalFusion(effectiveOpticalForFusion, effectiveSarId)
                }
                className="py-1.5 px-2 rounded bg-cyan-950/40 hover:bg-cyan-900/50 border border-cyan-400/35 text-[10px] font-medium text-cyan-200 cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
              >
                Optical + SAR Fusion
              </button>
            </div>
          </div>
        )}

        {l1cScenes.length >= 2 && (
          <div className="pt-2 border-t border-slate-400/10 space-y-1.5">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1">
              <GitCompare className="w-3 h-3 text-amber-400" />
              <span>Two-Date Corroborated Change</span>
            </span>
            <div className="grid grid-cols-2 gap-1.5">
              <select
                aria-label="Before observation scene"
                value={effectiveBefore}
                onChange={(e) => setCompareBeforeId(e.target.value)}
                className="rounded bg-[#13233d] border border-slate-400/20 px-1.5 py-1 text-[10px] font-mono text-slate-200"
              >
                {l1cScenes.map((s) => (
                  <option key={s.scene_id} value={s.scene_id}>
                    {s.acquisition_date} ({s.cloud_cover}%)
                  </option>
                ))}
              </select>
              <select
                aria-label="After observation scene"
                value={effectiveAfter}
                onChange={(e) => setCompareAfterId(e.target.value)}
                className="rounded bg-[#13233d] border border-slate-400/20 px-1.5 py-1 text-[10px] font-mono text-slate-200"
              >
                {l1cScenes.map((s) => (
                  <option key={s.scene_id} value={s.scene_id}>
                    {s.acquisition_date} ({s.cloud_cover}%)
                  </option>
                ))}
              </select>
            </div>
            <button
              type="button"
              disabled={
                !hasAoi ||
                nlqLoading ||
                !effectiveBefore ||
                !effectiveAfter ||
                effectiveBefore === effectiveAfter
              }
              onClick={() => onRunTemporalCompare(effectiveBefore, effectiveAfter)}
              className="w-full py-1.5 px-2 rounded bg-[#13233d] hover:bg-[#1a3052] border border-amber-500/35 text-[11px] font-medium text-amber-300 cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
            >
              Compare &amp; Corroborate Dates
            </button>
          </div>
        )}
      </div>

      {/* Recent Conversation History */}
      {conversationHistory.length > 2 && (
        <div className="rounded-md bg-[#0a1424] border border-slate-400/15 p-2.5 space-y-1.5">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            <MessageSquare className="w-3 h-3 text-amber-400" />
            <span>Conversation Context ({Math.floor(conversationHistory.length / 2)} turns)</span>
          </div>
          <div className="max-h-28 overflow-y-auto space-y-1 pr-1">
            {conversationHistory.slice(0, -2).map((t, idx) => (
              <div
                key={idx}
                className={`text-[10px] px-2 py-1 rounded ${
                  t.role === "user"
                    ? "bg-[#13233d] text-slate-200 font-medium"
                    : "bg-[#08111f] text-slate-400"
                }`}
              >
                <span className="font-mono uppercase mr-1 text-[9px] text-amber-400">
                  {t.role === "user" ? "Q:" : "A:"}
                </span>
                {t.content.length > 150 ? `${t.content.slice(0, 150)}…` : t.content}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Live Loading Status */}
      {nlqLoading && (
        <div className="rounded-md bg-[#0a1424] border border-amber-500/35 p-3 flex items-center gap-2.5 text-xs text-amber-200">
          <Loader2 className="w-4 h-4 text-amber-400 animate-spin shrink-0" />
          <div>
            <p className="font-medium">Executing deterministic multimodal tools…</p>
            <p className="text-[10px] text-slate-400 mt-0.5">
              Acquiring cached/live Sentinel-2 &amp; Sentinel-1 rasters on 10 m UTM grids.
            </p>
          </div>
        </div>
      )}

      {/* Error */}
      {nlqError && (
        <div className="rounded-md bg-rose-950/50 border border-rose-500/40 p-3 text-xs text-rose-200">
          {nlqError}
        </div>
      )}

      {/* Grounded Response Card */}
      {nlqResponse && (
        <div className="rounded-md bg-[#0a1424] border border-slate-400/20 p-3.5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <span
              className={`px-2 py-0.5 rounded text-[10px] font-mono uppercase border ${
                nlqResponse.status === "answered"
                  ? "bg-emerald-950/60 border-emerald-500/35 text-emerald-300"
                  : nlqResponse.status === "needs_clarification"
                  ? "bg-amber-950/60 border-amber-500/35 text-amber-300"
                  : "bg-rose-950/60 border-rose-500/35 text-rose-300"
              }`}
            >
              {nlqResponse.status} · {nlqResponse.intent}
            </span>
            <span className="text-[10px] font-mono text-slate-400">
              {nlqResponse.orchestration_mode === "llm_tool_calling"
                ? "LLM Tool-Calling"
                : nlqResponse.orchestration_mode === "vlm_visual_grounded"
                ? "VLM + Deterministic"
                : "Deterministic Fallback"}
            </span>
          </div>

          {/* Evidence Source Provenance Pills */}
          {nlqResponse.evidence_sources && nlqResponse.evidence_sources.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {nlqResponse.evidence_sources.map((src) => {
                const cfg = SOURCE_LABELS[src] ?? {
                  label: src,
                  tone: "bg-slate-800 border-slate-500/30 text-slate-300",
                };
                return (
                  <span
                    key={src}
                    className={`px-1.5 py-0.5 rounded border text-[9px] font-mono ${cfg.tone}`}
                  >
                    {cfg.label}
                  </span>
                );
              })}
            </div>
          )}

          <p className="text-xs text-slate-100 leading-relaxed">{nlqResponse.answer}</p>

          {/* Evidence Cards */}
          {nlqResponse.evidence_cards.length > 0 && (
            <div className="space-y-1.5">
              {nlqResponse.evidence_cards.map((card, i) => {
                const srcBadge = card.source_type ? SOURCE_LABELS[card.source_type] : null;
                return (
                  <div
                    key={i}
                    className="rounded bg-[#101e34] border border-slate-400/15 p-2.5 space-y-0.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[10px] uppercase tracking-wider text-slate-400">
                        {card.title}
                      </span>
                      <span className="text-xs font-mono font-semibold text-amber-300">
                        {card.primary_value}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-300">{card.subtitle}</p>
                    <div className="flex items-center justify-between gap-2 pt-0.5">
                      <p className="text-[10px] font-mono text-slate-500 truncate">
                        {card.provenance}
                      </p>
                      {srcBadge && (
                        <span
                          className={`shrink-0 px-1.5 py-0.2 rounded border text-[9px] font-mono ${srcBadge.tone}`}
                        >
                          {srcBadge.label}
                        </span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* Contextual Follow-up Chips */}
          {nlqResponse.suggested_followups.length > 0 && (
            <div className="flex flex-wrap gap-1 pt-0.5">
              {nlqResponse.suggested_followups.slice(0, 3).map((fu) => (
                <button
                  key={fu}
                  type="button"
                  disabled={nlqLoading}
                  onClick={() => onAskQuery(fu)}
                  className="px-2 py-0.5 rounded bg-[#13233d] hover:bg-[#1d355b] border border-amber-500/25 text-[10px] text-amber-200 cursor-pointer"
                >
                  ↪ {fu}
                </button>
              ))}
            </div>
          )}

          {/* Tool Execution Trace */}
          {nlqResponse.tool_trace.length > 0 && (
            <div className="border-t border-slate-400/15 pt-2">
              <button
                type="button"
                onClick={() => setShowTrace((v) => !v)}
                className="flex items-center gap-1 text-[11px] font-medium text-slate-300 hover:text-slate-100 cursor-pointer"
              >
                {showTrace ? (
                  <ChevronDown className="w-3.5 h-3.5" />
                ) : (
                  <ChevronRight className="w-3.5 h-3.5" />
                )}
                <Activity className="w-3 h-3 text-amber-400" />
                <span>Tool Execution Trace ({nlqResponse.tool_trace.length})</span>
              </button>
              {showTrace && (
                <div className="mt-2 space-y-1.5">
                  {nlqResponse.tool_trace.map((step) => (
                    <div
                      key={step.step}
                      className="rounded bg-[#08111f] border border-slate-400/10 p-2 text-[10px] space-y-0.5"
                    >
                      <div className="flex items-center justify-between font-mono">
                        <span className="text-amber-300">
                          #{step.step} {step.tool_name}
                        </span>
                        <span className="text-slate-400 flex items-center gap-1">
                          <Clock className="w-2.5 h-2.5" />
                          {step.duration_ms.toFixed(0)} ms · {step.status}
                        </span>
                      </div>
                      <p className="text-slate-300 leading-snug">{step.summary}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Limitations Disclosure */}
          {nlqResponse.limitations.length > 0 && (
            <div className="rounded bg-amber-950/25 border border-amber-500/25 p-2.5 space-y-1">
              <div className="flex items-center gap-1.5 text-[10px] font-semibold text-amber-300 uppercase">
                <ShieldAlert className="w-3 h-3" />
                <span>Limitations &amp; Scientific Boundaries</span>
              </div>
              {nlqResponse.limitations.slice(0, 3).map((lim, i) => (
                <p key={i} className="text-[10px] text-slate-300 leading-snug">
                  • {lim}
                </p>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Sentinel-1 SAR Backscatter Detail Panel */}
      {sarResult && (
        <div className="rounded-md bg-[#0a1424] border border-violet-500/35 p-3.5 space-y-2.5">
          <div className="flex items-center justify-between gap-2">
            <h4 className="text-xs font-semibold text-violet-200 flex items-center gap-1.5">
              <Radio className="w-3.5 h-3.5 text-violet-400" />
              <span>Sentinel-1 RTC SAR ({sarResult.acquisition_date})</span>
            </h4>
            <a
              href={sarResult.geotiff_url}
              download
              className="px-2 py-0.5 rounded bg-violet-500/20 border border-violet-400/40 text-[10px] text-violet-200 flex items-center gap-1"
            >
              <Download className="w-3 h-3" />
              <span>GeoTIFF</span>
            </a>
          </div>
          <p className="text-[10px] font-mono text-slate-400">
            {sarResult.platform} · {sarResult.orbit_direction} · {sarResult.polarizations_used.join("+")} · {sarResult.crs} · {sarResult.valid_area_km2.toFixed(2)} km²
          </p>
          <div className="grid grid-cols-3 gap-1.5 text-center">
            <div className="rounded bg-[#101e34] border border-slate-400/15 p-2">
              <div className="text-[9px] uppercase text-slate-400">VV Mean</div>
              <div className="text-xs font-mono font-semibold text-violet-200">
                {sarResult.vv_stats ? `${sarResult.vv_stats.mean_db.toFixed(2)} dB` : "N/A"}
              </div>
            </div>
            <div className="rounded bg-[#101e34] border border-slate-400/15 p-2">
              <div className="text-[9px] uppercase text-slate-400">VH Mean</div>
              <div className="text-xs font-mono font-semibold text-violet-200">
                {sarResult.vh_stats ? `${sarResult.vh_stats.mean_db.toFixed(2)} dB` : "N/A"}
              </div>
            </div>
            <div className="rounded bg-[#101e34] border border-slate-400/15 p-2">
              <div className="text-[9px] uppercase text-slate-400">VV/VH Ratio</div>
              <div className="text-xs font-mono font-semibold text-amber-300">
                {sarResult.vv_vh_ratio_stats
                  ? `${sarResult.vv_vh_ratio_stats.mean_db.toFixed(2)} dB`
                  : "N/A"}
              </div>
            </div>
          </div>
          <div className="grid grid-cols-3 gap-1">
            <button
              type="button"
              onClick={() =>
                onSetMapOverlay({
                  url: sarResult.overlay_url,
                  coordinates: sarResult.overlay_corners,
                  label: `S1 SAR Dual-Pol RGB (${sarResult.acquisition_date})`,
                  kind: "sar",
                })
              }
              className="py-1 px-1.5 rounded bg-[#13233d] hover:border-violet-400/60 border border-slate-400/20 text-[10px] text-slate-200 cursor-pointer"
            >
              Dual-Pol RGB
            </button>
            {sarResult.vv_overlay_url && (
              <button
                type="button"
                onClick={() =>
                  onSetMapOverlay({
                    url: sarResult.vv_overlay_url!,
                    coordinates: sarResult.overlay_corners,
                    label: `S1 SAR VV dB (${sarResult.acquisition_date})`,
                    kind: "sar",
                  })
                }
                className="py-1 px-1.5 rounded bg-[#13233d] hover:border-violet-400/60 border border-slate-400/20 text-[10px] text-slate-200 cursor-pointer"
              >
                VV dB
              </button>
            )}
            {sarResult.vh_overlay_url && (
              <button
                type="button"
                onClick={() =>
                  onSetMapOverlay({
                    url: sarResult.vh_overlay_url!,
                    coordinates: sarResult.overlay_corners,
                    label: `S1 SAR VH dB (${sarResult.acquisition_date})`,
                    kind: "sar",
                  })
                }
                className="py-1 px-1.5 rounded bg-[#13233d] hover:border-violet-400/60 border border-slate-400/20 text-[10px] text-slate-200 cursor-pointer"
              >
                VH dB
              </button>
            )}
          </div>
          <p className="text-[10px] text-slate-400 leading-snug">
            {sarResult.scientific_disclaimer}
          </p>
        </div>
      )}

      {/* Optical-SAR Evidence-Level Fusion & Side-by-Side Swipe Panel */}
      {fusionResult && (
        <div className="rounded-md bg-[#0a1424] border border-cyan-500/40 p-3.5 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h4 className="text-xs font-semibold text-cyan-200 flex items-center gap-1.5">
              <Layers className="w-3.5 h-3.5 text-cyan-400" />
              <span>Optical + SAR Evidence Fusion</span>
            </h4>
            <span className="text-[10px] font-mono text-slate-400">
              Δ {fusionResult.temporal_gap_days}d · {fusionResult.crs}
            </span>
          </div>

          <div className="rounded bg-cyan-950/35 border border-cyan-500/30 px-2 py-1 text-[10px] text-cyan-200">
            Evidence-level fusion on common 10 m UTM grid — NOT a trained multimodal neural network.
          </div>

          {/* Interactive Optical <-> SAR Swipe Viewer */}
          <div className="space-y-1.5">
            <div className="relative aspect-[4/3] w-full rounded overflow-hidden bg-[#08111f] border border-slate-400/20 select-none">
              <img
                src={fusionResult.sar_overlay_url}
                alt={`Sentinel-1 SAR RTC (${fusionResult.sar_acquisition_date})`}
                className="absolute inset-0 w-full h-full object-contain"
              />
              <div
                className="absolute inset-0 overflow-hidden"
                style={{ clipPath: `inset(0 ${100 - fusionWipePercent}% 0 0)` }}
              >
                <img
                  src={fusionResult.optical_overlay_url}
                  alt={`Sentinel-2 Optical Segmentation (${fusionResult.optical_acquisition_date})`}
                  className="w-full h-full object-contain"
                />
              </div>
              <div
                className="absolute top-0 bottom-0 w-0.5 bg-cyan-400 pointer-events-none"
                style={{ left: `${fusionWipePercent}%` }}
              />
              <span className="absolute top-1.5 left-1.5 px-1.5 py-0.5 rounded bg-[#08111f]/85 text-[10px] font-mono text-amber-300">
                Optical S2: {fusionResult.optical_acquisition_date}
              </span>
              <span className="absolute top-1.5 right-1.5 px-1.5 py-0.5 rounded bg-[#08111f]/85 text-[10px] font-mono text-violet-300">
                SAR S1: {fusionResult.sar_acquisition_date}
              </span>
            </div>
            <div className="flex items-center gap-2 text-[10px] font-mono text-slate-400">
              <span>Optical</span>
              <input
                type="range"
                aria-label="Optical and SAR comparison slider"
                min={0}
                max={100}
                value={fusionWipePercent}
                onChange={(e) => setFusionWipePercent(Number(e.target.value))}
                className="flex-1 accent-cyan-400 cursor-pointer"
              />
              <span>SAR</span>
            </div>
          </div>

          {/* Fusion Map Overlay Switchers */}
          <div className="grid grid-cols-3 gap-1">
            <button
              type="button"
              onClick={() =>
                onSetMapOverlay({
                  url: fusionResult.agreement_overlay_url,
                  coordinates: fusionResult.overlay_corners,
                  label: `Optical+SAR Agreement (${fusionResult.temporal_gap_days}d gap)`,
                  kind: "multimodal_fusion",
                })
              }
              className="py-1 px-1.5 rounded bg-cyan-950/60 hover:border-cyan-400 border border-cyan-500/40 text-[10px] text-cyan-200 cursor-pointer"
            >
              Agreement
            </button>
            <button
              type="button"
              onClick={() =>
                onSetMapOverlay({
                  url: fusionResult.optical_overlay_url,
                  coordinates: fusionResult.overlay_corners,
                  label: `Aligned Optical S2 (${fusionResult.optical_acquisition_date})`,
                  kind: "segmentation",
                })
              }
              className="py-1 px-1.5 rounded bg-[#13233d] border border-slate-400/20 text-[10px] text-slate-200 cursor-pointer"
            >
              Optical S2
            </button>
            <button
              type="button"
              onClick={() =>
                onSetMapOverlay({
                  url: fusionResult.sar_overlay_url,
                  coordinates: fusionResult.overlay_corners,
                  label: `Aligned SAR S1 (${fusionResult.sar_acquisition_date})`,
                  kind: "sar",
                })
              }
              className="py-1 px-1.5 rounded bg-[#13233d] border border-slate-400/20 text-[10px] text-slate-200 cursor-pointer"
            >
              SAR S1
            </button>
          </div>

          {/* Cross-Sensor Domain Comparison Cards */}
          <div className="space-y-1.5">
            {fusionResult.domain_comparisons.map((d) => (
              <div
                key={d.domain}
                className="rounded bg-[#101e34] border border-slate-400/15 p-2 text-[10px] space-y-0.5"
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold uppercase text-slate-200">
                    {d.domain.replace("_", " ")}
                  </span>
                  <span className="font-mono text-cyan-300">
                    IoU {d.agreement_iou.toFixed(2)} · Joint {d.joint_agreement_area_km2.toFixed(3)} km²
                  </span>
                </div>
                <div className="text-slate-400 font-mono">
                  Opt {d.optical_pct.toFixed(1)}% ({d.optical_area_km2.toFixed(2)} km²) vs SAR{" "}
                  {d.sar_pct.toFixed(1)}% ({d.sar_area_km2.toFixed(2)} km²)
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Spectral Index Detail Panel */}
      {spectralResult && (
        <div className="rounded-md bg-[#0a1424] border border-sky-500/35 p-3.5 space-y-2.5">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-semibold text-sky-200 flex items-center gap-1.5">
              <Layers className="w-3.5 h-3.5 text-sky-400" />
              <span>
                {spectralResult.index_type} Analysis ({spectralResult.acquisition_date})
              </span>
            </h4>
            <button
              type="button"
              onClick={() =>
                onSetMapOverlay({
                  url: spectralResult.overlay_url,
                  coordinates: spectralResult.overlay_coordinates_wgs84,
                  label: `${spectralResult.index_type} (${spectralResult.acquisition_date})`,
                  kind: "spectral_index",
                })
              }
              className="px-2 py-0.5 rounded bg-sky-500/20 border border-sky-500/40 text-[10px] text-sky-200 cursor-pointer"
            >
              Show on Map
            </button>
          </div>
          <div className="text-[10px] font-mono text-slate-400">
            {spectralResult.formula} · Mean {spectralResult.mean.toFixed(3)} · Median{" "}
            {spectralResult.median.toFixed(3)}
          </div>
          <div className="space-y-1.5">
            {spectralResult.category_breakdown.map((cat) => (
              <div key={cat.label} className="space-y-0.5">
                <div className="flex justify-between text-[10px]">
                  <span className="flex items-center gap-1.5 text-slate-200">
                    <span
                      className="w-2.5 h-2.5 rounded-sm"
                      style={{ backgroundColor: cat.color_hex }}
                    />
                    {cat.label} ({cat.range_label})
                  </span>
                  <span className="font-mono text-slate-300">
                    {cat.percentage_valid.toFixed(1)}%
                  </span>
                </div>
                <div className="w-full h-1.5 rounded bg-slate-800 overflow-hidden">
                  <div
                    className="h-full"
                    style={{
                      width: `${Math.min(100, cat.percentage_valid)}%`,
                      backgroundColor: cat.color_hex,
                    }}
                  />
                </div>
              </div>
            ))}
          </div>
          <p className="text-[10px] text-slate-400 leading-snug">
            {spectralResult.interpretation_disclaimer}
          </p>
        </div>
      )}

      {/* Temporal Change Comparison & Corroborated Candidate Reliability Panel */}
      {temporalResult && (
        <div className="rounded-md bg-[#0a1424] border border-amber-500/35 p-3.5 space-y-3">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-semibold text-amber-200 flex items-center gap-1.5">
              <GitCompare className="w-3.5 h-3.5 text-amber-400" />
              <span>Temporal Change &amp; Corroboration</span>
            </h4>
            <span className="text-[10px] font-mono text-slate-400">
              {temporalResult.before_date} <ArrowRight className="inline w-2.5 h-2.5" />{" "}
              {temporalResult.after_date}
            </span>
          </div>

          {/* Three-Tier Scientific Reliability Summary */}
          <div className="grid grid-cols-3 gap-1.5 text-center">
            <div className="rounded bg-[#101e34] border border-slate-400/15 p-2">
              <div className="text-[9px] uppercase text-slate-400">Raw Diff</div>
              <div className="text-xs font-mono font-semibold text-amber-300">
                {temporalResult.changed_percentage.toFixed(1)}%
              </div>
              <div className="text-[9px] font-mono text-slate-500">
                {temporalResult.changed_area_km2.toFixed(2)} km²
              </div>
            </div>
            <div className="rounded bg-[#101e34] border border-slate-400/15 p-2">
              <div className="text-[9px] uppercase text-slate-400">Low-Conf &lt;0.6</div>
              <div className="text-xs font-mono font-semibold text-slate-300">
                {temporalResult.low_confidence_changed_pct != null
                  ? `${temporalResult.low_confidence_changed_pct.toFixed(1)}%`
                  : "—"}
              </div>
              <div className="text-[9px] font-mono text-slate-500">Uncalibrated</div>
            </div>
            <div className="rounded bg-rose-950/35 border border-rose-500/35 p-2">
              <div className="text-[9px] uppercase text-rose-300">Corroborated</div>
              <div className="text-xs font-mono font-semibold text-rose-200">
                {temporalResult.corroborated_change_pct != null
                  ? `${temporalResult.corroborated_change_pct.toFixed(2)}%`
                  : "—"}
              </div>
              <div className="text-[9px] font-mono text-rose-300/80">
                {temporalResult.corroborated_change_area_km2 != null
                  ? `${temporalResult.corroborated_change_area_km2.toFixed(3)} km²`
                  : "Candidate"}
              </div>
            </div>
          </div>

          {temporalResult.seasonal_compatibility && (
            <div className="text-[10px] font-mono text-slate-300 bg-[#101e34] rounded px-2 py-1 border border-slate-400/15">
              Seasonal compatibility: {temporalResult.seasonal_compatibility}
            </div>
          )}

          {/* Interactive Before / After Wipe Slider */}
          <div className="space-y-1.5">
            <div className="relative aspect-[4/3] w-full rounded overflow-hidden bg-[#08111f] border border-slate-400/20 select-none">
              <img
                src={temporalResult.after_overlay_url}
                alt={`Predicted land cover after (${temporalResult.after_date})`}
                className="absolute inset-0 w-full h-full object-contain"
              />
              <div
                className="absolute inset-0 overflow-hidden"
                style={{ clipPath: `inset(0 ${100 - wipePercent}% 0 0)` }}
              >
                <img
                  src={temporalResult.before_overlay_url}
                  alt={`Predicted land cover before (${temporalResult.before_date})`}
                  className="w-full h-full object-contain"
                />
              </div>
              <div
                className="absolute top-0 bottom-0 w-0.5 bg-amber-400 pointer-events-none"
                style={{ left: `${wipePercent}%` }}
              />
              <span className="absolute top-1.5 left-1.5 px-1.5 py-0.5 rounded bg-[#08111f]/85 text-[10px] font-mono text-slate-200">
                Before: {temporalResult.before_date}
              </span>
              <span className="absolute top-1.5 right-1.5 px-1.5 py-0.5 rounded bg-[#08111f]/85 text-[10px] font-mono text-amber-300">
                After: {temporalResult.after_date}
              </span>
            </div>
            <div className="flex items-center gap-2 text-[10px] font-mono text-slate-400">
              <span>Before</span>
              <input
                type="range"
                aria-label="Before and after comparison slider"
                min={0}
                max={100}
                value={wipePercent}
                onChange={(e) => setWipePercent(Number(e.target.value))}
                className="flex-1 accent-amber-500 cursor-pointer"
              />
              <span>After</span>
            </div>
          </div>

          {/* Map Overlay Layer Switches */}
          <div className="grid grid-cols-3 gap-1">
            {temporalResult.corroborated_overlay_url && (
              <button
                type="button"
                onClick={() =>
                  onSetMapOverlay({
                    url: temporalResult.corroborated_overlay_url!,
                    coordinates: temporalResult.overlay_coordinates_wgs84,
                    label: `Corroborated Candidate Change (${temporalResult.before_date} → ${temporalResult.after_date})`,
                    kind: "temporal_change",
                  })
                }
                className="py-1.5 px-1.5 rounded bg-rose-950/60 hover:border-rose-400 border border-rose-500/45 text-[10px] font-medium text-rose-200 cursor-pointer"
              >
                Corroborated
              </button>
            )}
            <button
              type="button"
              onClick={() =>
                onSetMapOverlay({
                  url: temporalResult.change_overlay_url,
                  coordinates: temporalResult.overlay_coordinates_wgs84,
                  label: `All Predicted Diff (${temporalResult.before_date} → ${temporalResult.after_date})`,
                  kind: "temporal_change",
                })
              }
              className="py-1.5 px-1.5 rounded bg-[#13233d] hover:border-amber-500/50 border border-slate-400/20 text-[10px] text-slate-200 cursor-pointer"
            >
              Raw Diff
            </button>
            <button
              type="button"
              onClick={() =>
                onSetMapOverlay({
                  url: temporalResult.veg_to_urban_overlay_url,
                  coordinates: temporalResult.overlay_coordinates_wgs84,
                  label: `Predicted Veg → Built-up (${temporalResult.before_date} → ${temporalResult.after_date})`,
                  kind: "temporal_change",
                })
              }
              className="py-1.5 px-1.5 rounded bg-[#13233d] hover:border-rose-400/60 border border-slate-400/20 text-[10px] text-slate-200 cursor-pointer"
            >
              Veg → Built
            </button>
          </div>

          {/* Class Area Deltas */}
          <div className="space-y-1 text-[10px]">
            <div className="flex justify-between font-mono text-slate-400 pb-1 border-b border-slate-400/10">
              <span>Class</span>
              <span>Delta (km² / %)</span>
            </div>
            {temporalResult.class_deltas
              .filter((d) => d.before_area_km2 > 0 || d.after_area_km2 > 0)
              .map((d) => (
                <div key={d.class_id} className="flex items-center justify-between">
                  <span className="flex items-center gap-1.5 text-slate-200">
                    <span
                      className="w-2 h-2 rounded-sm"
                      style={{ backgroundColor: d.color_hex }}
                    />
                    {d.class_name}
                  </span>
                  <span
                    className={`font-mono ${
                      d.delta_area_km2 > 0
                        ? "text-emerald-300"
                        : d.delta_area_km2 < 0
                        ? "text-rose-300"
                        : "text-slate-400"
                    }`}
                  >
                    {d.delta_area_km2 >= 0 ? "+" : ""}
                    {d.delta_area_km2.toFixed(3)} km² ({d.delta_pct >= 0 ? "+" : ""}
                    {d.delta_pct.toFixed(1)}%)
                  </span>
                </div>
              ))}
          </div>

          {/* Collapsible 8x8 Transition Matrix */}
          <div className="border-t border-slate-400/15 pt-2">
            <button
              type="button"
              onClick={() => setShowMatrix((v) => !v)}
              className="flex items-center gap-1 text-[11px] font-medium text-slate-300 hover:text-slate-100 cursor-pointer"
            >
              {showMatrix ? (
                <ChevronDown className="w-3.5 h-3.5" />
              ) : (
                <ChevronRight className="w-3.5 h-3.5" />
              )}
              <span>Land-Cover Transition Matrix (pixels)</span>
            </button>
            {showMatrix && (
              <div className="mt-2 overflow-x-auto">
                <table className="w-full text-[9px] font-mono border-collapse">
                  <thead>
                    <tr>
                      <th className="text-left p-1 text-slate-400 border-b border-slate-400/15">
                        From\To
                      </th>
                      {temporalResult.class_names.map((cn) => (
                        <th
                          key={cn}
                          className="p-1 text-right text-slate-400 border-b border-slate-400/15"
                          title={cn}
                        >
                          {cn.slice(0, 3)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {temporalResult.transition_matrix.map((row, rIdx) => (
                      <tr key={rIdx} className="border-b border-slate-400/10">
                        <td className="p-1 text-slate-300">
                          {temporalResult.class_names[rIdx]?.slice(0, 4)}
                        </td>
                        {row.map((val, cIdx) => (
                          <td
                            key={cIdx}
                            className={`p-1 text-right ${
                              rIdx === cIdx
                                ? "text-slate-400"
                                : val > 0
                                ? "text-amber-300"
                                : "text-slate-600"
                            }`}
                          >
                            {val > 0 ? val : "·"}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Seasonal & Uncertainty Warnings */}
          <div className="rounded bg-amber-950/30 border border-amber-500/30 p-2 text-[10px] text-amber-100/90 space-y-1">
            <div className="flex items-center gap-1 font-semibold text-amber-300">
              <AlertTriangle className="w-3 h-3" />
              <span>Candidate Change — Not Independently Verified Ground Truth</span>
            </div>
            {temporalResult.warnings.map((w, idx) => (
              <p key={idx} className="leading-snug text-slate-300">
                {w}
              </p>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
