"use client";

import { useState } from "react";

interface ExplodedLayer {
  id: string;
  num: string;
  shortTag: string;
  title: string;
  subsystem: string;
  spec: string;
  summary: string;
  accent: string;
  image?: string;
  isNeuralMesh?: boolean;
  bullets: string[];
}

const EXPLODED_LAYERS: ExplodedLayer[] = [
  {
    id: "optical",
    num: "01",
    shortTag: "S2 L1C · 13 BANDS",
    title: "Capture Sunlight & Infrared",
    subsystem: "Element84 Earth Search STAC · B01–B12, B8A, B10",
    spec: "6-worker HTTP range reads · 20× warm AOI cache · Rejects 12-band L2A",
    summary:
      "Pulls only the exact satellite pixels covering your chosen neighborhood, capturing both visible colors and invisible infrared light.",
    accent: "#79CFE5",
    image: "/showcase/munich_rgb_20260929.png",
    bullets: [
      "Preserves exact DFC2020 band order across 10 m, 20 m, and 60 m channels",
      "Single-flight request deduplication prevents redundant remote reads",
      "Persistent AOI cache reused seamlessly across segmentation and indices",
    ],
  },
  {
    id: "spectral",
    num: "02",
    shortTag: "PB 05.11 · INDICES",
    title: "Measure Plant & Water Signals",
    subsystem: "EPSG:32632 10 m Analysis Grid · NDVI / NDWI / NDBI",
    spec: "Authoritative PB04.00+ (−1000 DN) offset · Training-only z-score",
    summary:
      "Aligns every band onto a 10-meter map grid and computes clear vegetation, water, and built-up indicators on cloud-free pixels.",
    accent: "#38B89A",
    image: "/showcase/munich_ndvi_20260929.png",
    bullets: [
      "Exact training-to-live normalization parity with locked DFC2020 statistics",
      "Explicit valid, nodata, and cloud-masked pixel tracking",
      "Zero hallucinated values — indices computed strictly on valid pixels",
    ],
  },
  {
    id: "sar",
    num: "03",
    shortTag: "S1C RTC · VV / VH",
    title: "Add Cloud-Piercing Radar",
    subsystem: "Microsoft Planetary Computer STAC · Dual-Pol Backscatter",
    spec: "Gamma-nought RTC · Co-aligned to S2 UTM grid · Explicit date-gap check",
    summary:
      "Brings in Sentinel-1 radar pulses over the same area so buildings and calm water remain visible even under overcast skies.",
    accent: "#59D1B4",
    image: "/showcase/munich_sar_20261015.png",
    bullets: [
      "Never feeds SAR bands into the locked optical 13-band U-Net",
      "Computes dB statistics, VV/VH ratios, and evidence-level IoU agreement",
      "Flags temporal separation and orbit-geometry differences transparently",
    ],
  },
  {
    id: "unet",
    num: "04",
    shortTag: "MS13 U-NET · 4.32M",
    title: "Map Land Types with AI",
    subsystem: "PyTorch CUDA · 32 → 64 → 128 → 256 → 512 Encoder–Decoder",
    spec: "256×256 overlapping tiles · 58.01% val mIoU · SHA-256 locked",
    summary:
      "Our trained neural network groups every 10-meter square into eight predicted land types — from forests and crops to cities and lakes.",
    accent: "#79CFE5",
    isNeuralMesh: true,
    bullets: [
      "4,321,512 parameters trained with weighted CE + Multiclass Soft Dice",
      "Diagram shows conceptual U-Net topology — not real-time layer activations",
      "Phase V neural optical–SAR architectures remain deployment-locked",
    ],
  },
  {
    id: "evidence",
    num: "05",
    shortTag: "8-CLASS · TOOLS",
    title: "Deliver Grounded Answers",
    subsystem: "Deterministic Geospatial Tools · SQLite / PostgreSQL Persistence",
    spec: "UTM metric km² · Spectral Δ corroborated change · 68 pytest tests",
    summary:
      "Turns every map into verified area measurements, change comparisons, and plain-language answers backed by real numbers.",
    accent: "#38B89A",
    image: "/showcase/munich_segmentation_20260929.png",
    bullets: [
      "Distinguishes model predictions from verified real-world ground truth",
      "Every persisted analysis record is reopenable with full CRS & provenance",
      "Supports configurable LLM/VLM providers with deterministic fallback",
    ],
  },
];

export function TechnologyShowcaseV2() {
  const [activeId, setActiveId] = useState<string>("unet");
  const [showEngDetails, setShowEngDetails] = useState(false);
  const activeIdx = Math.max(
    0,
    EXPLODED_LAYERS.findIndex((l) => l.id === activeId)
  );
  const active = EXPLODED_LAYERS[activeIdx];

  return (
    <section
      id="technology"
      className="relative z-10 scroll-mt-16 py-20 sm:py-28 px-5 sm:px-8 lg:px-12 overflow-hidden"
    >
      <div className="mx-auto max-w-[1440px]">
        {/* Asymmetric Header: Massive Display Headline Right-Aligned / Eyebrow Left */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-end mb-12 lg:mb-16">
          <div className="lg:col-span-4 space-y-3">
            <p className="font-mono text-[11px] uppercase tracking-[0.26em] text-[#79CFE5]">
              03 / How It Works
            </p>
            <p className="text-sm leading-relaxed text-[#9EB0C2]">
              Five aligned steps turn raw satellite images into clear,
              measurable insights. Select any layer to see what happens.
            </p>
          </div>
          <div className="lg:col-span-8 lg:text-right">
            <h2 className="font-display text-4xl sm:text-6xl lg:text-[68px] font-medium tracking-[-0.04em] leading-[0.96] text-[#E9F0F6]">
              From satellite images
              <br />
              to meaningful insights.
            </h2>
          </div>
        </div>

        {/* Monumental 3D-Perspective Exploded Spectral Stack (7 cols) + Editorial Spec Ledger (5 cols) */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-8 items-center">
          {/* True CSS 3D Isometric Floating Spectral Planes */}
          <div className="lg:col-span-7 relative flex flex-col items-center justify-center min-h-[430px] sm:min-h-[560px]">
            {/* Ambient radial depth light under the 3D stack */}
            <div
              className="absolute inset-0 pointer-events-none"
              aria-hidden="true"
              style={{
                background:
                  "radial-gradient(56% 52% at 50% 54%, rgba(121, 207, 229, 0.14) 0%, rgba(56, 184, 154, 0.06) 44%, transparent 74%)",
              }}
            />

            {/* Vertical animated laser-fine spatial data axis */}
            <svg
              className="absolute inset-0 w-full h-full pointer-events-none"
              viewBox="0 0 600 540"
              preserveAspectRatio="xMidYMid meet"
              aria-hidden="true"
            >
              <line
                x1="300"
                y1="56"
                x2="300"
                y2="484"
                stroke="#79CFE5"
                strokeOpacity="0.28"
                strokeWidth="1.2"
                className="animate-flow-line"
              />
              <line
                x1="215"
                y1="96"
                x2="215"
                y2="444"
                stroke="#38B89A"
                strokeOpacity="0.18"
                strokeWidth="1"
                className="animate-flow-line"
              />
              <line
                x1="385"
                y1="96"
                x2="385"
                y2="444"
                stroke="#79CFE5"
                strokeOpacity="0.18"
                strokeWidth="1"
                className="animate-flow-line"
              />
            </svg>

            {/* 3D Isometric Plane Stack */}
            <div
              className="relative w-[270px] sm:w-[390px] h-[390px] sm:h-[500px]"
              style={{ perspective: "1350px" }}
              role="tablist"
              aria-label="Exploded 3D spectral architecture layers"
            >
              {EXPLODED_LAYERS.map((layer, idx) => {
                const isActive = layer.id === active.id;
                // Spread planes dramatically vertically & pull the active plane forward cleanly
                const baseTop = idx * 72 + 24;
                const shiftY =
                  idx < activeIdx ? -24 : idx > activeIdx ? 28 : 0;
                const pullX = isActive ? 22 : 0;

                return (
                  <button
                    key={layer.id}
                    type="button"
                    role="tab"
                    aria-selected={isActive}
                    onClick={() => setActiveId(layer.id)}
                    className="group absolute left-1/2 w-[235px] sm:w-[340px] aspect-[568/378] rounded-xl overflow-hidden text-left transition-all duration-500 cursor-pointer focus-visible:outline-2 focus-visible:outline-[#79CFE5]"
                    style={{
                      top: `${baseTop}px`,
                      zIndex: EXPLODED_LAYERS.length - idx + (isActive ? 20 : 0),
                      transform: `translateX(calc(-50% + ${pullX}px)) translateY(${shiftY}px) rotateX(55deg) rotateZ(-26deg) scale(${
                        isActive ? 1.06 : 0.96
                      })`,
                      border: isActive
                        ? `1.5px solid ${layer.accent}`
                        : "1px solid rgba(233, 240, 246, 0.18)",
                      boxShadow: isActive
                        ? `0 26px 56px rgba(0,0,0,0.82), 0 0 34px ${layer.accent}33`
                        : "0 18px 36px rgba(0,0,0,0.65)",
                      opacity: isActive ? 1 : 0.68,
                    }}
                  >
                    {layer.image ? (
                      <img
                        src={layer.image}
                        alt={layer.title}
                        className="w-full h-full object-cover"
                      />
                    ) : (
                      /* Conceptual 4-stage MS13 U-Net Holographic Tensor Mesh */
                      <div className="w-full h-full bg-[#06111e]/95 orbital-grid-bg flex flex-col items-center justify-center p-4">
                        <svg
                          viewBox="0 0 280 150"
                          className="w-full h-full"
                          aria-hidden="true"
                        >
                          {/* 4-stage encoder -> bottleneck -> decoder tensor blocks */}
                          <rect x="20" y="24" width="24" height="98" rx="4" fill="rgba(121,207,229,0.28)" stroke="#79CFE5" strokeWidth="1.4" />
                          <rect x="58" y="38" width="24" height="72" rx="4" fill="rgba(121,207,229,0.24)" stroke="#79CFE5" strokeWidth="1.4" />
                          <rect x="96" y="52" width="24" height="50" rx="4" fill="rgba(121,207,229,0.22)" stroke="#79CFE5" strokeWidth="1.4" />
                          <rect x="132" y="64" width="28" height="34" rx="4" fill="rgba(56,184,154,0.42)" stroke="#38B89A" strokeWidth="1.6" />
                          <rect x="172" y="52" width="24" height="50" rx="4" fill="rgba(121,207,229,0.22)" stroke="#79CFE5" strokeWidth="1.4" />
                          <rect x="208" y="38" width="24" height="72" rx="4" fill="rgba(56,184,154,0.28)" stroke="#38B89A" strokeWidth="1.4" />
                          <rect x="244" y="24" width="22" height="98" rx="4" fill="rgba(56,184,154,0.38)" stroke="#38B89A" strokeWidth="1.5" />
                          {/* Skip connection bridges */}
                          <line x1="44" y1="32" x2="244" y2="32" stroke="#79CFE5" strokeDasharray="4 4" strokeOpacity="0.8" />
                          <line x1="82" y1="46" x2="208" y2="46" stroke="#79CFE5" strokeDasharray="4 4" strokeOpacity="0.7" />
                          <line x1="120" y1="60" x2="172" y2="60" stroke="#38B89A" strokeDasharray="4 4" strokeOpacity="0.8" />
                          <text x="140" y="138" textAnchor="middle" fill="#79CFE5" fontSize="10" fontFamily="monospace">
                            MS13 U-NET · 32→64→128→256→512
                          </text>
                        </svg>
                      </div>
                    )}

                    {/* Floating corner plane index tag */}
                    <div className="absolute inset-0 bg-gradient-to-t from-[#030609]/85 via-transparent to-transparent pointer-events-none" />
                    <div className="absolute bottom-2.5 left-3 right-3 flex items-center justify-between font-mono text-[10px] tracking-[0.12em]">
                      <span
                        className="px-2 py-0.5 rounded bg-[#030609]/85 font-semibold"
                        style={{ color: layer.accent }}
                      >
                        {layer.num} · {layer.shortTag}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>

            <p className="mt-4 font-mono text-[10px] tracking-[0.08em] text-[#667A8E] text-center">
              Real co-registered Munich rasters · Conceptual U-Net topology (not
              live layer activations)
            </p>
          </div>

          {/* Right Editorial Stage Specification (Clean Borderless Hierarchy) */}
          <div className="lg:col-span-5 space-y-6">
            {/* Compact numeric stage index pills */}
            <div className="flex flex-wrap items-center gap-2">
              {EXPLODED_LAYERS.map((stage) => {
                const selected = stage.id === active.id;
                return (
                  <button
                    key={stage.id}
                    type="button"
                    onClick={() => setActiveId(stage.id)}
                    className={`px-3 py-1.5 rounded-full font-mono text-xs transition-all cursor-pointer border ${
                      selected
                        ? "bg-[#E9F0F6] text-[#030609] border-[#E9F0F6] font-semibold"
                        : "border-[#E9F0F6]/14 text-[#9EB0C2] hover:border-[#79CFE5]/50 hover:text-[#E9F0F6]"
                    }`}
                  >
                    {stage.num}
                  </button>
                );
              })}
            </div>

            <div className="space-y-3">
              <h3 className="font-display text-3xl sm:text-[36px] font-medium tracking-[-0.03em] leading-[1.06] text-[#E9F0F6]">
                {active.title}
              </h3>
              <p className="text-[15.5px] leading-[1.68] text-[#9EB0C2]">
                {active.summary}
              </p>
            </div>

            <div>
              <button
                type="button"
                onClick={() => setShowEngDetails((v) => !v)}
                className="inline-flex items-center gap-2 font-mono text-[11px] text-[#79CFE5] hover:text-[#E9F0F6] transition-colors cursor-pointer"
              >
                <span>
                  {showEngDetails ? "Hide" : "Show"} technical details
                </span>
                <span>{showEngDetails ? "−" : "+"}</span>
              </button>

              {showEngDetails && (
                <div className="mt-4 space-y-3.5 pt-3.5 border-t border-[#E9F0F6]/12">
                  <div
                    className="font-mono text-[11px] uppercase tracking-[0.16em]"
                    style={{ color: active.accent }}
                  >
                    {active.subsystem}
                  </div>
                  <div className="py-2.5 border-y border-[#E9F0F6]/10 font-mono text-xs text-[#79CFE5]">
                    {active.spec}
                  </div>
                  <ul className="space-y-2.5">
                    {active.bullets.map((b) => (
                      <li
                        key={b}
                        className="flex items-start gap-3 text-xs leading-relaxed text-[#E9F0F6]/88"
                      >
                        <span
                          className="mt-1.5 w-1.5 h-1.5 rounded-full shrink-0"
                          style={{ backgroundColor: active.accent }}
                        />
                        <span>{b}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
