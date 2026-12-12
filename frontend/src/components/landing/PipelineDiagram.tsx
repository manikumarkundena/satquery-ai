"use client";

import { useState } from "react";

interface PipelineStage {
  index: string;
  title: string;
  shortTitle: string;
  subsystem: string;
  description: string;
  specification: string;
  guarantees: string[];
}

const PIPELINE_STAGES: PipelineStage[] = [
  {
    index: "01",
    title: "Satellite Observation",
    shortTitle: "Observation",
    subsystem: "STAC Discovery Engine",
    description:
      "Queries live public STAC catalogues across Sentinel-2 Level-1C optical imagery (Element84 Earth Search) and Sentinel-1 RTC C-band radar (Microsoft Planetary Computer) intersected strictly against the user's WGS84 AOI polygon.",
    specification: "Sentinel-2 L1C (13 bands) + Sentinel-1 RTC (VV / VH)",
    guarantees: [
      "Live catalogue queries only — zero mock scenes",
      "Strict 13-band spectral compatibility enforcement",
      "Rejects incompatible 12-band L2A inputs explicitly",
    ],
  },
  {
    index: "02",
    title: "Spectral Acquisition",
    shortTitle: "Acquisition",
    subsystem: "Windowed COG / JP2 Cache",
    description:
      "Performs bounded-concurrency windowed HTTP range reads strictly inside the AOI bounding box rather than downloading multi-gigabyte granules, persisting reusable spectral arrays keyed by scene, AOI hash, resolution, and baseline.",
    specification: "6-worker ThreadPool · Persistent AOI cache (20× warm speedup)",
    guarantees: [
      "In-flight deduplication prevents duplicate remote reads",
      "Reuses cached bands across segmentation and NDVI/NDWI/NDBI",
      "Handles signed SAS tokens for Planetary Computer SAR assets",
    ],
  },
  {
    index: "03",
    title: "Radiometric Preprocessing",
    shortTitle: "Preprocessing",
    subsystem: "CRS & Calibration Harmonizer",
    description:
      "Reprojects 10 m, 20 m, and 60 m optical bands plus SAR backscatter onto a common UTM metric grid, parses ESA Processing Baseline ≥ 04.00 radiometric offsets from authoritative metadata, and applies training-only z-score normalization.",
    specification: "EPSG UTM 10 m grid · PB 05.11 (−1000 DN) harmonization",
    guarantees: [
      "Exact parity with DFC2020 training-only band statistics",
      "Never synthesizes or zero-pads missing B10 bands",
      "Tracks valid, nodata, and cloud-masked pixel fractions",
    ],
  },
  {
    index: "04",
    title: "ML Inference",
    shortTitle: "ML Inference",
    subsystem: "Locked MS13 U-Net (PyTorch CUDA)",
    description:
      "Executes tiled 256×256 overlapping inference on GPU using the locked 13-band U-Net checkpoint, producing georeferenced 8-class land-cover GeoTIFFs and per-pixel uncalibrated softmax confidence maps.",
    specification: "4,321,512 params · 58.01% val mIoU · 8 land-cover classes",
    guarantees: [
      "Immutable SHA-256 verified checkpoint on disk",
      "Georeferencing & CRS preserved in every GeoTIFF output",
      "Separates model predictions from real-world ground truth",
    ],
  },
  {
    index: "05",
    title: "Geospatial Tools",
    shortTitle: "Geo Tools",
    subsystem: "Deterministic Analytical Registry",
    description:
      "Executes validated Python/Rasterio tools for exact metric area integration, spectral indices (NDVI, NDWI, NDBI), SAR backscatter & VV/VH ratios, evidence-level optical–SAR agreement, and uncertainty-corroborated temporal change.",
    specification: "Metric UTM pixel integration · Spectral Δ corroboration",
    guarantees: [
      "Every area, percentage, and index computed deterministically",
      "Flags low-confidence (< 0.60) multi-date transitions",
      "Persists full provenance in SQLAlchemy / SQLite / PostgreSQL",
    ],
  },
  {
    index: "06",
    title: "Evidence-Grounded Answers",
    shortTitle: "Intelligence",
    subsystem: "Conversational Orchestrator",
    description:
      "Resolves multi-step natural language queries and follow-ups against registered tool outputs and persisted analysis records. Supports configurable LLM/VLM adapters with transparent deterministic fallback when credentials are unset.",
    specification: "Tool execution trace · Provenance tags · Numeric guardrails",
    guarantees: [
      "LLMs never compute areas or invent satellite observations",
      "Every response cites scene IDs, dates, CRS, and limitations",
      "Transparently discloses deterministic vs LLM execution mode",
    ],
  },
];

export function PipelineDiagram() {
  const [activeIndex, setActiveIndex] = useState(0);
  const active = PIPELINE_STAGES[activeIndex];

  return (
    <section
      id="technology"
      className="relative scroll-mt-16 py-24 sm:py-32 px-5 sm:px-8 lg:px-12 border-t border-[#79CFE5]/10 bg-[#050A10] orbital-grid-bg"
    >
      <div className="mx-auto max-w-[1320px]">
        <div className="max-w-2xl mb-14">
          <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-[#79CFE5] mb-3">
            03 / From Data to Intelligence
          </p>
          <h2 className="font-display text-3xl sm:text-4xl lg:text-[44px] font-medium tracking-[-0.025em] leading-[1.08] text-[#E9F0F6]">
            Deterministic physics in.
            <br />
            Traceable evidence out.
          </h2>
          <p className="mt-4 text-sm sm:text-[15px] leading-relaxed text-[#9EB0C2]">
            Every answer in SatQuery AI passes through an inspectable six-stage
            geospatial pipeline. Select any stage to inspect its exact
            engineering specification and scientific safeguards.
          </p>
        </div>

        {/* Interactive architectural node flow */}
        <div className="relative mb-10">
          {/* Desktop horizontal connecting track SVG */}
          <div
            className="hidden lg:block absolute top-9 left-8 right-8 h-px pointer-events-none"
            aria-hidden="true"
          >
            <div className="w-full h-px bg-[#79CFE5]/20" />
            <div
              className="h-px bg-[#79CFE5] transition-all duration-300 -mt-px"
              style={{
                width: `${(activeIndex / (PIPELINE_STAGES.length - 1)) * 100}%`,
              }}
            />
          </div>

          <div
            className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3"
            role="tablist"
            aria-label="SatQuery AI analytical pipeline stages"
          >
            {PIPELINE_STAGES.map((stage, idx) => {
              const selected = idx === activeIndex;
              const reached = idx <= activeIndex;
              return (
                <button
                  key={stage.index}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  onClick={() => setActiveIndex(idx)}
                  className={`group relative text-left p-4 rounded-xl border transition-all cursor-pointer ${
                    selected
                      ? "bg-[#0C1520] border-[#79CFE5]/75 shadow-[0_0_24px_rgba(121,207,229,0.12)]"
                      : "bg-[#030609]/82 border-[#E9F0F6]/10 hover:border-[#79CFE5]/35"
                  }`}
                >
                  <div className="flex items-center justify-between mb-3">
                    <span
                      className={`font-mono text-[11px] tracking-[0.12em] ${
                        selected ? "text-[#79CFE5]" : "text-[#667A8E]"
                      }`}
                    >
                      {stage.index}
                    </span>
                    <span
                      className={`w-2 h-2 rounded-full transition-colors ${
                        selected
                          ? "bg-[#79CFE5] shadow-[0_0_8px_#79CFE5]"
                          : reached
                          ? "bg-[#38B89A]/70"
                          : "bg-[#667A8E]/40"
                      }`}
                    />
                  </div>
                  <div className="font-display text-sm font-medium text-[#E9F0F6] leading-snug">
                    {stage.shortTitle}
                  </div>
                  <div className="mt-1 font-mono text-[10px] text-[#667A8E] truncate">
                    {stage.subsystem}
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        {/* Active Stage Technical Blueprint Panel */}
        <div
          className="rounded-xl border border-[#79CFE5]/18 bg-[#0C1520]/80 p-6 sm:p-8 grid grid-cols-1 lg:grid-cols-12 gap-8"
          role="tabpanel"
        >
          <div className="lg:col-span-7 space-y-4">
            <div className="flex flex-wrap items-center gap-3">
              <span className="px-2.5 py-0.5 rounded bg-[#79CFE5]/14 border border-[#79CFE5]/35 font-mono text-[11px] text-[#79CFE5]">
                STAGE {active.index}
              </span>
              <span className="font-mono text-xs text-[#9EB0C2]">
                {active.subsystem}
              </span>
            </div>

            <h3 className="font-display text-2xl sm:text-3xl font-medium tracking-[-0.02em] text-[#E9F0F6]">
              {active.title}
            </h3>

            <p className="text-sm sm:text-[15px] leading-relaxed text-[#9EB0C2]">
              {active.description}
            </p>

            <div className="pt-2">
              <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-md bg-[#030609]/80 border border-[#E9F0F6]/10 font-mono text-xs text-[#E9F0F6]">
                <span className="w-1.5 h-1.5 rounded-full bg-[#38B89A]" />
                {active.specification}
              </div>
            </div>
          </div>

          <div className="lg:col-span-5 border-t lg:border-t-0 lg:border-l border-[#E9F0F6]/10 pt-5 lg:pt-0 lg:pl-8 flex flex-col justify-center">
            <div className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-[#667A8E] mb-3.5">
              Scientific & Engineering Guarantees
            </div>
            <ul className="space-y-3">
              {active.guarantees.map((g) => (
                <li
                  key={g}
                  className="flex items-start gap-2.5 text-sm text-[#E9F0F6]/90 leading-snug"
                >
                  <span className="mt-1.5 w-1.5 h-1.5 rounded-full bg-[#79CFE5] shrink-0" />
                  <span>{g}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    </section>
  );
}
