"use client";

import {
  AlertTriangle,
  ArrowRight,
  ChevronDown,
  ChevronUp,
  Download,
  Eye,
  EyeOff,
  ShieldCheck,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { useState } from "react";
import { OrbitBadge } from "@/components/ui/OrbitPrimitives";
import type { ExploreDiscoveryAction } from "./ExplorePanel";
import type {
  AnalysisRunResponse,
  MultimodalFusionResponse,
  NLQueryResponse,
  SARAnalysisResponse,
  SpectralIndexResponse,
  TemporalCompareResponse,
} from "@/types/geospatial";

export type ActiveResultKind =
  | "segmentation"
  | "spectral"
  | "temporal"
  | "sar"
  | "fusion"
  | "nlq";

interface HumanResultPanelProps {
  activeKind: ActiveResultKind;
  isExampleRecord?: boolean;
  analysisResult: AnalysisRunResponse | null;
  spectralResult: SpectralIndexResponse | null;
  temporalResult: TemporalCompareResponse | null;
  sarResult: SARAnalysisResponse | null;
  fusionResult: MultimodalFusionResponse | null;
  nlqResponse: NLQueryResponse | null;
  showOverlay: boolean;
  overlayOpacity: number;
  highlightedClassId: number | null;
  onToggleOverlay: () => void;
  onOpacityChange: (val: number) => void;
  onHighlightClass: (classId: number | null) => void;
  onFollowUpAction: (action: ExploreDiscoveryAction) => void;
  onOpenAdvanced: () => void;
  onClose: () => void;
}

export function HumanResultPanel({
  activeKind,
  isExampleRecord = false,
  analysisResult,
  spectralResult,
  temporalResult,
  sarResult,
  fusionResult,
  nlqResponse,
  showOverlay,
  overlayOpacity,
  highlightedClassId,
  onToggleOverlay,
  onOpacityChange,
  onHighlightClass,
  onFollowUpAction,
  onOpenAdvanced,
  onClose,
}: HumanResultPanelProps) {
  const [showScience, setShowScience] = useState(false);

  let headline = "Satellite Discovery";
  let heroValue = "";
  let heroLabel = "";
  let whatWeFound = "";
  let whatItMeans = "";
  let reliabilityNote = "";
  let provenanceLines: { k: string; v: string }[] = [];
  let geotiffUrl: string | null = null;
  let followUps: { label: string; action: ExploreDiscoveryAction }[] = [
    { label: "Explore vegetation here", action: "vegetation" },
    { label: "Check radar view", action: "radar" },
    { label: "Compare over time", action: "temporal" },
  ];

  if (activeKind === "nlq" && nlqResponse) {
    headline = "Answer from Satellite Data";
    heroValue = nlqResponse.intent.replace(/_/g, " ");
    heroLabel = "Analysis Type";
    whatWeFound = nlqResponse.answer;
    whatItMeans =
      nlqResponse.orchestration_mode === "llm_tool_calling"
        ? "This answer was synthesized using verified geospatial tools on real satellite observations."
        : "This answer was computed directly by deterministic geospatial tools using real satellite data (transparent fallback when external LLM keys are unset).";
    reliabilityNote =
      nlqResponse.limitations?.[0] ||
      "Measurements come from 10-meter gridded satellite observations and model predictions rather than on-site ground surveys.";
    provenanceLines = [
      { k: "Mode", v: nlqResponse.orchestration_mode || "deterministic_fallback" },
      { k: "Provider", v: nlqResponse.llm_provider_status },
      {
        k: "Tools Executed",
        v:
          nlqResponse.tool_trace
            ?.map((t) => `${t.tool_name} (${t.status})`)
            .join(", ") || "Registered geospatial tools",
      },
    ];
  } else if (activeKind === "spectral" && spectralResult) {
    const idx = spectralResult.index_type;
    const isVeg = idx === "NDVI";
    const isWater = idx === "NDWI";
    headline = isVeg
      ? "Vegetation & Green Cover"
      : isWater
      ? "Water & Moisture Distribution"
      : "Built-Up Surface Index";
    heroValue = spectralResult.mean.toFixed(2);
    heroLabel = isVeg
      ? "Average Vegetation Index (NDVI)"
      : isWater
      ? "Average Water Index (NDWI)"
      : "Average Built-Up Index (NDBI)";

    const buckets = spectralResult.category_breakdown ?? [];
    const topBucket = [...buckets].sort(
      (a, b) => b.percentage_valid - a.percentage_valid
    )[0];

    whatWeFound = isVeg
      ? `Across ${spectralResult.valid_area_km2.toFixed(2)} km² of clear imagery (${spectralResult.acquisition_date}), the average vegetation score is ${spectralResult.mean.toFixed(2)}${
          topBucket
            ? `, with ${topBucket.percentage_valid.toFixed(1)}% classified as ${topBucket.label.toLowerCase()}`
            : ""
        }.`
      : isWater
      ? `Water-sensitive reflectance highlights open water and moist channels across ${spectralResult.valid_area_km2.toFixed(2)} km² on ${spectralResult.acquisition_date}.`
      : `Built-up reflectance highlights paved roads, rooftops, and bare ground across ${spectralResult.valid_area_km2.toFixed(2)} km² on ${spectralResult.acquisition_date}.`;

    whatItMeans = isVeg
      ? "NDVI compares near-infrared and red sunlight reflected by leaves (ranging from −1 to +1). Higher positive values indicate greener, denser canopy — though NDVI alone is an optical indicator, not verified ecological ground truth."
      : isWater
      ? "NDWI highlights open water in blue tones because water absorbs near-infrared light strongly. Narrow streams under 10 meters wide can blend with nearby vegetation."
      : "NDBI compares short-wave and near-infrared light to separate buildings and concrete from green plants, though dry bare soil can sometimes look similar.";

    const totalPx = spectralResult.valid_pixels + spectralResult.cloud_masked_pixels;
    const clearPct = totalPx > 0 ? (spectralResult.valid_pixels / totalPx) * 100 : 100;
    reliabilityNote = `${clearPct.toFixed(1)}% of your selected area was clear and cloud-free on ${spectralResult.acquisition_date}. ${spectralResult.interpretation_disclaimer}`;
    provenanceLines = [
      { k: "Formula", v: spectralResult.formula },
      { k: "Scene ID", v: spectralResult.scene_id },
      { k: "Date", v: spectralResult.acquisition_date },
      { k: "Grid / CRS", v: `${spectralResult.crs} · ${spectralResult.pixel_resolution_m} m` },
    ];
    followUps = [
      { label: "Identify all land types", action: "land_types" },
      { label: "Compare changes over time", action: "temporal" },
      { label: "Explore radar view", action: "radar" },
    ];
  } else if (activeKind === "segmentation" && analysisResult) {
    const sorted = [...analysisResult.class_statistics].sort(
      (a, b) => b.percentage_valid - a.percentage_valid
    );
    const dominant = sorted[0];
    headline = "Predicted Land Types";
    heroValue = dominant ? `${dominant.percentage_valid.toFixed(1)}%` : "8 Classes";
    heroLabel = dominant
      ? `Largest Predicted Type: ${dominant.class_name}`
      : "Land-Cover Map";
    whatWeFound = dominant
      ? `Across ${analysisResult.valid_area_km2.toFixed(2)} km² (${analysisResult.acquisition_date}), the largest predicted land type is ${dominant.class_name} (${dominant.area_km2.toFixed(2)} km²). Tap any land type below to highlight it on the map.`
      : `Land-cover segmentation completed over ${analysisResult.valid_area_km2.toFixed(2)} km².`;
    whatItMeans =
      "Our 13-band AI model reads visible and invisible light to predict 8 land types on a 10-meter analysis grid. These are automated AI predictions — not independently verified land-survey records.";
    reliabilityNote =
      analysisResult.quality_warnings?.[0] ||
      "Strongest validation accuracy on Water (98.3% IoU), Forest (79.6%), and Urban (74.0%); rare classes like Wetlands and Barren carry higher uncertainty.";
    geotiffUrl = analysisResult.geotiff_download_url;
    provenanceLines = [
      { k: "Model", v: `${analysisResult.model_run_name} (58.01% val mIoU)` },
      { k: "Scene ID", v: analysisResult.scene_id },
      { k: "Date", v: analysisResult.acquisition_date },
      { k: "CRS", v: `${analysisResult.crs} · ${analysisResult.pixel_resolution_m} m` },
      { k: "Valid Area", v: `${analysisResult.valid_area_km2.toFixed(2)} km²` },
    ];
    followUps = [
      { label: "Explore vegetation (NDVI)", action: "vegetation" },
      { label: "Explore radar view", action: "radar" },
      { label: "Compare two dates", action: "temporal" },
    ];
  } else if (activeKind === "temporal" && temporalResult) {
    headline = "Changes Over Time";
    const corrPct =
      temporalResult.corroborated_change_pct ?? temporalResult.changed_percentage;
    const corrArea =
      temporalResult.corroborated_change_area_km2 ?? temporalResult.changed_area_km2;
    headline = "Changes Over Time";
    heroValue = `${corrPct.toFixed(1)}%`;
    heroLabel = "Corroborated Candidate Change";
    whatWeFound = `Comparing ${temporalResult.before_date} to ${temporalResult.after_date} (${temporalResult.days_apart} days apart): raw AI predictions differed across ${temporalResult.changed_percentage.toFixed(1)}% of pixels, while high-confidence spectrally corroborated candidate changes cover ${corrPct.toFixed(1)}% (${corrArea.toFixed(2)} km²).`;
    whatItMeans =
      "Raw differences often reflect seasonal leaves, sun angle, or low-confidence pixels rather than permanent construction or deforestation. Corroborated regions show agreement between high model confidence and actual light-spectrum shifts — but still require human verification to confirm real-world change.";
    reliabilityNote =
      temporalResult.warnings?.[0] ||
      `Compared ${temporalResult.intersection_valid_area_km2.toFixed(2)} km² of shared cloud-free area across both dates.`;
    provenanceLines = [
      { k: "Before Scene", v: `${temporalResult.before_date} (${temporalResult.before_scene_id})` },
      { k: "After Scene", v: `${temporalResult.after_date} (${temporalResult.after_scene_id})` },
      { k: "Raw vs Corroborated", v: `${temporalResult.changed_percentage.toFixed(1)}% raw → ${corrPct.toFixed(1)}% corroborated` },
      { k: "Grid / CRS", v: temporalResult.common_crs },
    ];
  } else if (activeKind === "sar" && sarResult) {
    headline = "All-Weather Radar View";
    const vvMean = sarResult.vv_stats?.mean_db ?? 0;
    const vhMean = sarResult.vh_stats?.mean_db ?? 0;
    const waterPct = sarResult.low_backscatter_water_like_pct ?? 0;
    heroValue = `${vvMean.toFixed(1)} dB`;
    heroLabel = "Average Radar Signal (VV)";
    whatWeFound = `Sentinel-1 radar observed ${sarResult.valid_area_km2.toFixed(2)} km² on ${sarResult.acquisition_date}. Bright areas show strong radar reflections from buildings and steep structures; dark areas show smooth water-like surfaces (${waterPct.toFixed(1)}%).`;
    whatItMeans =
      "Unlike sunlight cameras, C-band radar penetrates clouds and darkness to sense surface roughness and geometry. Radar does not see inside solid buildings or measure plant color directly.";
    const totalSarPx = sarResult.valid_pixels + sarResult.excluded_pixels;
    const validSarPct = totalSarPx > 0 ? (sarResult.valid_pixels / totalSarPx) * 100 : 100;
    reliabilityNote =
      sarResult.quality_warnings?.[0] ||
      `Orbit pass: ${sarResult.orbit_direction ?? "RTC"} · ${validSarPct.toFixed(1)}% valid pixels.`;
    geotiffUrl = sarResult.geotiff_url;
    provenanceLines = [
      { k: "Radar Scene", v: sarResult.scene_id },
      { k: "Date", v: sarResult.acquisition_date },
      { k: "VV / VH Mean", v: `${vvMean.toFixed(2)} dB / ${vhMean.toFixed(2)} dB` },
      { k: "CRS", v: `${sarResult.crs} · ${sarResult.pixel_size_m} m` },
    ];
  } else if (activeKind === "fusion" && fusionResult) {
    headline = "Optical + Radar Agreement";
    const primaryDomain = fusionResult.domain_comparisons[0];
    const iou = primaryDomain?.agreement_iou ?? 0;
    heroValue = `${(iou * 100).toFixed(0)}%`;
    heroLabel = primaryDomain
      ? `Cross-Sensor ${primaryDomain.domain.replace("_", " ")} Agreement (IoU)`
      : "Cross-Sensor Agreement";
    whatWeFound = `Combined Sentinel-2 optical (${fusionResult.optical_acquisition_date}) and Sentinel-1 radar (${fusionResult.sar_acquisition_date}, ${fusionResult.temporal_gap_days} days apart) across ${fusionResult.joint_valid_area_km2.toFixed(2)} km².`;
    whatItMeans =
      "Evidence-level comparison intersects independent sunlight and radar indicators to highlight where both satellites agree — increasing confidence without claiming a trained neural fusion model.";
    reliabilityNote =
      fusionResult.warnings?.[0] ||
      "Temporary differences between the optical and radar dates can explain minor disagreements.";
    provenanceLines = [
      { k: "Optical Scene", v: fusionResult.optical_scene_id },
      { k: "Radar Scene", v: fusionResult.sar_scene_id },
      { k: "Date Gap", v: `${fusionResult.temporal_gap_days} days` },
    ];
  }

  return (
    <aside className="w-full md:w-[376px] lg:w-[392px] h-full bg-[#0B1420]/94 backdrop-blur-xl flex flex-col shrink-0 z-20 overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 border-b border-[#263543] bg-[#04070D]/80 flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <span className="font-display text-sm font-semibold text-[#EAF2F8] truncate">
            {headline}
          </span>
          {isExampleRecord && <OrbitBadge tone="cyan">Example</OrbitBadge>}
        </div>
        <button
          type="button"
          onClick={onClose}
          className="p-1.5 rounded-lg text-[#A1B3C5] hover:text-[#EAF2F8] hover:bg-[#142331] cursor-pointer"
          aria-label="Close results panel"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Scrollable Human-Centered Body */}
      <div className="flex-1 overflow-y-auto p-4 space-y-5">
        {isExampleRecord && (
          <div className="px-3 py-2 rounded-lg border border-[#8BD8F7]/30 bg-[#8BD8F7]/10 text-[11px] text-[#EAF2F8]">
            Previously computed real Munich example. Pick any city on the left to
            run live analysis on your own area.
          </div>
        )}

        {/* 1. WHAT WE DISCOVERED */}
        <div className="rounded-xl border border-[#263543] bg-[#04070D] p-4 space-y-2.5">
          <div className="font-mono text-[10px] uppercase tracking-[0.16em] text-[#8BD8F7]">
            What we discovered
          </div>
          {heroValue && (
            <div className="flex items-baseline gap-3 flex-wrap">
              <span className="font-display text-4xl font-medium tracking-[-0.03em] text-[#EAF2F8]">
                {heroValue}
              </span>
              <span className="text-xs text-[#69D6A4]">{heroLabel}</span>
            </div>
          )}
          <p className="text-[13px] leading-relaxed text-[#EAF2F8]/92">
            {whatWeFound}
          </p>
        </div>

        {/* 2. ON THE MAP */}
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-[#8BD8F7]">
              On the map
            </span>
            <button
              type="button"
              onClick={onToggleOverlay}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11px] font-medium cursor-pointer transition-colors ${
                showOverlay
                  ? "border-[#8BD8F7]/50 bg-[#8BD8F7]/15 text-[#EAF2F8]"
                  : "border-[#263543] bg-[#04070D] text-[#A1B3C5]"
              }`}
            >
              {showOverlay ? (
                <>
                  <Eye className="w-3 h-3 text-[#8BD8F7]" />
                  <span>Layer Visible</span>
                </>
              ) : (
                <>
                  <EyeOff className="w-3 h-3" />
                  <span>Layer Hidden</span>
                </>
              )}
            </button>
          </div>

          <div className="flex items-center gap-3 px-3 py-2 rounded-lg border border-[#263543] bg-[#04070D]">
            <label
              htmlFor="explore-overlay-opacity"
              className="text-[11px] text-[#A1B3C5] shrink-0"
            >
              Opacity
            </label>
            <input
              id="explore-overlay-opacity"
              type="range"
              min={0.15}
              max={1}
              step={0.05}
              value={overlayOpacity}
              onChange={(e) => onOpacityChange(Number(e.target.value))}
              className="flex-1 accent-[#8BD8F7] cursor-pointer"
            />
            <span className="font-mono text-[11px] text-[#EAF2F8] w-9 text-right">
              {Math.round(overlayOpacity * 100)}%
            </span>
          </div>

          {/* Interactive Class Breakdown for Segmentation */}
          {activeKind === "segmentation" && analysisResult && (
            <div className="space-y-1.5">
              <div className="text-[11px] text-[#A1B3C5]">
                Tap any land type to highlight it on the map:
              </div>
              {analysisResult.class_statistics
                .filter((c) => c.percentage_valid >= 0.1)
                .sort((a, b) => b.percentage_valid - a.percentage_valid)
                .map((cls) => {
                  const active = highlightedClassId === cls.class_id;
                  return (
                    <button
                      key={cls.class_id}
                      type="button"
                      onClick={() =>
                        onHighlightClass(active ? null : cls.class_id)
                      }
                      className={`w-full text-left px-3 py-2 rounded-lg border transition-colors cursor-pointer ${
                        active
                          ? "border-[#8BD8F7] bg-[#142331]"
                          : "border-[#263543] bg-[#04070D] hover:border-[#8BD8F7]/45"
                      }`}
                    >
                      <div className="flex items-center justify-between text-xs mb-1">
                        <span className="flex items-center gap-2 font-medium text-[#EAF2F8]">
                          <span
                            className="w-2.5 h-2.5 rounded-xs shrink-0"
                            style={{ backgroundColor: cls.color_hex }}
                          />
                          {cls.class_name}
                        </span>
                        <span className="font-mono text-[11px] text-[#A1B3C5]">
                          {cls.percentage_valid.toFixed(1)}% ({cls.area_km2.toFixed(2)} km²)
                        </span>
                      </div>
                      <div className="h-1 w-full rounded-full bg-[#142331] overflow-hidden">
                        <div
                          className="h-full rounded-full"
                          style={{
                            width: `${Math.min(100, cls.percentage_valid)}%`,
                            backgroundColor: cls.color_hex,
                          }}
                        />
                      </div>
                    </button>
                  );
                })}
            </div>
          )}

          {/* Category Breakdown for Spectral Indices */}
          {activeKind === "spectral" &&
            spectralResult &&
            spectralResult.category_breakdown.length > 0 && (
              <div className="space-y-1.5">
                {spectralResult.category_breakdown.map((b) => (
                  <div
                    key={b.label}
                    className="px-3 py-2 rounded-lg border border-[#263543] bg-[#04070D] flex items-center justify-between text-xs gap-2"
                  >
                    <span className="flex items-center gap-2 text-[#EAF2F8] min-w-0 truncate">
                      <span
                        className="w-2.5 h-2.5 rounded-xs shrink-0"
                        style={{ backgroundColor: b.color_hex }}
                      />
                      <span className="truncate">{b.label}</span>
                    </span>
                    <span className="font-mono text-[11px] text-[#8BD8F7] shrink-0">
                      {b.percentage_valid.toFixed(1)}% ({b.area_km2.toFixed(2)} km²)
                    </span>
                  </div>
                ))}
              </div>
            )}
        </div>

        {/* 3. WHAT THIS MEANS */}
        <div className="space-y-1.5 pt-3 border-t border-[#263543]">
          <div className="font-mono text-[10px] uppercase tracking-[0.16em] text-[#69D6A4]">
            What this means
          </div>
          <p className="text-xs leading-relaxed text-[#A1B3C5]">{whatItMeans}</p>
        </div>

        {/* 4. RELIABILITY & LIMITATIONS */}
        <div className="rounded-xl border border-[#E6B86A]/30 bg-[#E6B86A]/8 p-3.5 space-y-1.5">
          <div className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-[#E6B86A]">
            <AlertTriangle className="w-3.5 h-3.5" />
            <span>Reliability & Limitations</span>
          </div>
          <p className="text-xs leading-relaxed text-[#EAF2F8]/88">
            {reliabilityNote}
          </p>
        </div>

        {/* 5. EXPLORE NEXT */}
        <div className="space-y-2 pt-2 border-t border-[#263543]">
          <div className="font-mono text-[10px] uppercase tracking-[0.16em] text-[#A1B3C5]">
            Explore next
          </div>
          <div className="flex flex-wrap gap-1.5">
            {followUps.map((f) => (
              <button
                key={f.label}
                type="button"
                onClick={() => onFollowUpAction(f.action)}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full border border-[#263543] bg-[#04070D] hover:border-[#8BD8F7] text-xs text-[#EAF2F8] transition-colors cursor-pointer"
              >
                <span>{f.label}</span>
                <ArrowRight className="w-3 h-3 text-[#8BD8F7]" />
              </button>
            ))}
          </div>
        </div>

        {/* EXPANDABLE SCIENTIFIC DETAILS & PROVENANCE */}
        <div className="rounded-xl border border-[#263543] bg-[#04070D] overflow-hidden">
          <button
            type="button"
            onClick={() => setShowScience((v) => !v)}
            className="w-full px-3.5 py-2.5 flex items-center justify-between text-xs font-medium text-[#A1B3C5] hover:text-[#EAF2F8] cursor-pointer"
            aria-expanded={showScience}
          >
            <span className="inline-flex items-center gap-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-[#69D6A4]" />
              <span>Scientific Details & Provenance</span>
            </span>
            {showScience ? (
              <ChevronUp className="w-3.5 h-3.5" />
            ) : (
              <ChevronDown className="w-3.5 h-3.5" />
            )}
          </button>

          {showScience && (
            <div className="px-3.5 pb-3.5 pt-2 border-t border-[#263543] space-y-2.5">
              <dl className="space-y-1.5 font-mono text-[10.5px]">
                {provenanceLines.map((row) => (
                  <div key={row.k} className="flex justify-between gap-3">
                    <dt className="text-[#6F8398] shrink-0">{row.k}</dt>
                    <dd className="text-[#EAF2F8] text-right break-all">
                      {row.v}
                    </dd>
                  </div>
                ))}
              </dl>

              <div className="flex flex-wrap items-center gap-2 pt-2">
                {geotiffUrl && (
                  <a
                    href={geotiffUrl}
                    download
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#142331] hover:bg-[#1c3042] border border-[#263543] text-[11px] font-medium text-[#EAF2F8]"
                  >
                    <Download className="w-3.5 h-3.5 text-[#8BD8F7]" />
                    <span>Download GeoTIFF</span>
                  </a>
                )}
                <button
                  type="button"
                  onClick={onOpenAdvanced}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#263543] hover:border-[#8BD8F7] text-[11px] text-[#8BD8F7] cursor-pointer"
                >
                  <SlidersHorizontal className="w-3.5 h-3.5" />
                  <span>Inspect in Advanced Mode</span>
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </aside>
  );
}
