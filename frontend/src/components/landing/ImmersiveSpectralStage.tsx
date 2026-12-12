"use client";

import { Info, MoveHorizontal, Pause, Play } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  MUNICH_LAYERS,
  MUNICH_OBSERVATION,
  type ShowcaseLayer,
} from "@/data/showcase";

const FRIENDLY_LAYER_META: Record<
  ShowcaseLayer["id"],
  {
    friendlyName: string;
    techTerm: string;
    plainExplanation: string;
    plainLegend: { label: string; color: string }[];
  }
> = {
  rgb: {
    friendlyName: "Natural View",
    techTerm: "Sentinel-2 Optical RGB",
    plainExplanation:
      "What an astronaut sees looking down through clear skies — streets, rooftops, rivers, and city parks.",
    plainLegend: [],
  },
  ndvi: {
    friendlyName: "Vegetation",
    techTerm: "NDVI Plant Index",
    plainExplanation:
      "Healthy plants reflect invisible near-infrared light. Deep green highlights leafy parks and trees; brown indicates paved urban zones.",
    plainLegend: [
      { label: "Buildings & roads", color: "#8c510a" },
      { label: "Sparse grass", color: "#dfc27d" },
      { label: "Parks & yards", color: "#80cdc1" },
      { label: "Dense trees & canopy", color: "#1b7837" },
    ],
  },
  sar: {
    friendlyName: "Radar View",
    techTerm: "Sentinel-1 C-Band SAR",
    plainExplanation:
      "Active radar pulses bounce off surface textures day and night — even through clouds. Bright zones are buildings; dark lines are smooth water.",
    plainLegend: [
      { label: "Smooth water (low bounce)", color: "#0b1320" },
      { label: "Parks & trees (mixed)", color: "#5b7c99" },
      { label: "Buildings (strong bounce)", color: "#eaf2f8" },
    ],
  },
  segmentation: {
    friendlyName: "Land Types",
    techTerm: "AI Land-Cover Prediction",
    plainExplanation:
      "Our trained AI model groups every 10-meter square into predicted land types such as urban areas, trees, water, and open fields.",
    plainLegend: [
      { label: "Urban & buildings", color: "#dc2626" },
      { label: "Trees & forest", color: "#15803d" },
      { label: "Waterways", color: "#2563eb" },
      { label: "Croplands", color: "#eab308" },
      { label: "Moist land / wetlands*", color: "#06b6d4" },
    ],
  },
  agreement: {
    friendlyName: "Sensor Comparison",
    techTerm: "Optical + Radar Agreement",
    plainExplanation:
      "Compares what sunlight cameras and radar independently detect as built-up areas so you can see where both sensors agree.",
    plainLegend: [
      { label: "Both sensors agree", color: "#69d6a4" },
      { label: "Sunlight camera only", color: "#8bd8f7" },
      { label: "Radar only", color: "#e6b86a" },
    ],
  },
};

export function ImmersiveSpectralStage() {
  const [baseLayerId, setBaseLayerId] = useState<ShowcaseLayer["id"]>("rgb");
  const [compareLayerId, setCompareLayerId] =
    useState<ShowcaseLayer["id"]>("ndvi");
  const [splitPct, setSplitPct] = useState<number>(48);
  const [dragging, setDragging] = useState(false);
  const [sweeping, setSweeping] = useState(false);
  const [showTechNote, setShowTechNote] = useState(false);
  const frameRef = useRef<HTMLDivElement>(null);

  const baseLayer =
    MUNICH_LAYERS.find((l) => l.id === baseLayerId) ?? MUNICH_LAYERS[0];
  const compareLayer =
    MUNICH_LAYERS.find((l) => l.id === compareLayerId) ?? MUNICH_LAYERS[1];

  const baseMeta = FRIENDLY_LAYER_META[baseLayer.id];
  const compareMeta = FRIENDLY_LAYER_META[compareLayer.id];

  useEffect(() => {
    if (!sweeping) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setSweeping(false);
      return;
    }
    let raf = 0;
    const start = performance.now();
    const tick = (now: number) => {
      const t = (now - start) / 1000;
      const pct = 50 + Math.sin(t * 1.15) * 38;
      setSplitPct(Math.round(pct * 10) / 10);
      raf = window.requestAnimationFrame(tick);
    };
    raf = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(raf);
  }, [sweeping]);

  const updateSplitFromClientX = useCallback((clientX: number) => {
    const rect = frameRef.current?.getBoundingClientRect();
    if (!rect || rect.width <= 0) return;
    const pct = ((clientX - rect.left) / rect.width) * 100;
    setSplitPct(Math.max(5, Math.min(95, Math.round(pct * 10) / 10)));
  }, []);

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    setSweeping(false);
    e.currentTarget.setPointerCapture(e.pointerId);
    setDragging(true);
    updateSplitFromClientX(e.clientX);
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!dragging) return;
    updateSplitFromClientX(e.clientX);
  };

  const handlePointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    if (dragging) {
      e.currentTarget.releasePointerCapture(e.pointerId);
      setDragging(false);
    }
  };

  return (
    <section
      id="layers"
      className="relative z-10 scroll-mt-16 py-16 sm:py-24 px-4 sm:px-6 lg:px-10"
    >
      <div className="mx-auto max-w-[1520px]">
        {/* Accessible Plain-Language Heading */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-end mb-8">
          <div className="lg:col-span-7">
            <p className="font-mono text-[11px] uppercase tracking-[0.24em] text-[#8BD8F7] mb-3">
              02 / Beyond Human Vision
            </p>
            <h2 className="font-display text-4xl sm:text-5xl lg:text-[64px] font-medium tracking-[-0.038em] leading-[0.98] text-[#EAF2F8]">
              See what ordinary
              <br />
              images miss.
            </h2>
          </div>

          <div className="lg:col-span-5 space-y-3">
            <p className="text-sm sm:text-[15.5px] leading-relaxed text-[#A1B3C5]">
              Slide across real satellite observations of{" "}
              <span className="text-[#EAF2F8]">Munich</span> to compare everyday
              natural colors with plant health, radar reflections, and
              AI-mapped land types.
            </p>
            <button
              type="button"
              onClick={() => setShowTechNote((v) => !v)}
              className="inline-flex items-center gap-1.5 font-mono text-[11px] text-[#8BD8F7] hover:text-[#EAF2F8] transition-colors cursor-pointer"
            >
              <Info className="w-3.5 h-3.5" />
              <span>
                {showTechNote ? "Hide" : "Show"} technical scene provenance
              </span>
            </button>
          </div>
        </div>

        {showTechNote && (
          <div className="mb-5 px-4 py-3 rounded-xl border border-[#263543] bg-[#0B1420]/90 font-mono text-[11px] text-[#A1B3C5] flex flex-wrap gap-x-6 gap-y-1">
            <span>Optical: {MUNICH_OBSERVATION.opticalScene} (2026-09-29)</span>
            <span>Radar: {MUNICH_OBSERVATION.sarScene} (2026-10-15)</span>
            <span>Grid: {MUNICH_OBSERVATION.crs} · 10 m analysis grid · 19.86 km²</span>
          </div>
        )}

        {/* Friendly Mode Switcher Bar + Sweep Control */}
        <div className="flex flex-wrap items-center justify-between gap-3 mb-5 pb-4 border-b border-[#263543]">
          <div
            className="flex flex-wrap items-center gap-2"
            role="tablist"
            aria-label="Choose a satellite view to compare"
          >
            {MUNICH_LAYERS.filter((l) => l.id !== "rgb").map((layer) => {
              const active = compareLayerId === layer.id;
              const meta = FRIENDLY_LAYER_META[layer.id];
              return (
                <button
                  key={layer.id}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setCompareLayerId(layer.id)}
                  className={`px-4 py-2 rounded-full text-xs font-medium transition-all cursor-pointer border ${
                    active
                      ? "bg-[#EAF2F8] text-[#04070D] border-[#EAF2F8]"
                      : "bg-[#0B1420]/70 text-[#A1B3C5] border-[#263543] hover:border-[#8BD8F7]/60 hover:text-[#EAF2F8]"
                  }`}
                >
                  <span>{meta.friendlyName}</span>
                  <span
                    className={`hidden md:inline ml-1.5 font-mono text-[10px] ${
                      active ? "text-[#04070D]/65" : "text-[#6F8398]"
                    }`}
                  >
                    {meta.techTerm.split(" ")[0]}
                  </span>
                </button>
              );
            })}
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() =>
                setBaseLayerId((prev) => (prev === "rgb" ? "sar" : "rgb"))
              }
              className="px-3 py-1.5 rounded-full border border-[#263543] bg-[#0B1420]/70 hover:border-[#8BD8F7]/60 font-mono text-[11px] text-[#A1B3C5] hover:text-[#EAF2F8] transition-colors cursor-pointer"
            >
              Left:{" "}
              <span className="text-[#EAF2F8]">{baseMeta.friendlyName}</span>
            </button>

            <button
              type="button"
              onClick={() => setSweeping((v) => !v)}
              className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full border font-mono text-[11px] transition-colors cursor-pointer ${
                sweeping
                  ? "border-[#8BD8F7] bg-[#8BD8F7]/16 text-[#8BD8F7]"
                  : "border-[#263543] bg-[#0B1420]/70 text-[#EAF2F8] hover:border-[#8BD8F7]/60"
              }`}
            >
              {sweeping ? (
                <>
                  <Pause className="w-3 h-3" />
                  <span>Pause Sweep</span>
                </>
              ) : (
                <>
                  <Play className="w-3 h-3" />
                  <span>Auto Sweep</span>
                </>
              )}
            </button>
          </div>
        </div>

        {/* Full-Width Real Satellite Imagery Comparator */}
        <div
          ref={frameRef}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerCancel={handlePointerUp}
          className="relative w-full aspect-[568/378] max-h-[76vh] rounded-2xl overflow-hidden border border-[#263543] bg-[#04070D] select-none touch-none cursor-ew-resize shadow-[0_32px_90px_rgba(0,0,0,0.65)]"
          data-testid="imagery-comparator"
        >
          <img
            src={compareLayer.image}
            alt={`${compareMeta.friendlyName} (${compareMeta.techTerm}) over Munich`}
            draggable={false}
            className="absolute inset-0 w-full h-full object-cover"
          />

          <div
            className="absolute inset-0 overflow-hidden"
            style={{ clipPath: `inset(0 ${100 - splitPct}% 0 0)` }}
          >
            <img
              src={baseLayer.image}
              alt={`${baseMeta.friendlyName} (${baseMeta.techTerm}) over Munich`}
              draggable={false}
              className="w-full h-full object-cover"
            />
          </div>

          {/* Crisp divider hairline & handle */}
          <div
            className="absolute inset-y-0 w-px bg-[#EAF2F8] pointer-events-none"
            style={{
              left: `${splitPct}%`,
              boxShadow: "0 0 18px rgba(139, 216, 247, 0.85)",
            }}
          >
            <div className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-10 h-10 rounded-full bg-[#04070D]/92 border border-[#8BD8F7] flex items-center justify-center text-[#8BD8F7] shadow-xl">
              <MoveHorizontal className="w-4 h-4" />
            </div>
          </div>

          {/* Corner plain-language labels */}
          <div className="absolute top-3 left-3 sm:top-5 sm:left-5 px-3 py-1.5 rounded-full bg-[#04070D]/84 backdrop-blur-md border border-[#263543] text-[11px] font-medium text-[#EAF2F8] pointer-events-none">
            {baseMeta.friendlyName}
            <span className="hidden sm:inline font-mono text-[10px] text-[#A1B3C5] ml-1.5">
              · {baseLayer.acquisitionDate.slice(0, 10)}
            </span>
          </div>

          <div className="absolute top-3 right-3 sm:top-5 sm:right-5 px-3 py-1.5 rounded-full bg-[#04070D]/84 backdrop-blur-md border border-[#8BD8F7]/45 text-[11px] font-medium text-[#8BD8F7] pointer-events-none">
            {compareMeta.friendlyName}
            <span className="hidden sm:inline font-mono text-[10px] text-[#EAF2F8]/80 ml-1.5">
              · {compareMeta.techTerm}
            </span>
          </div>

          {/* Bottom Plain-Language Explanation & Live Numbers (desktop) */}
          <div className="hidden md:flex absolute bottom-0 inset-x-0 px-6 py-4 bg-gradient-to-t from-[#04070D]/96 via-[#04070D]/76 to-transparent items-end justify-between gap-6 pointer-events-none">
            <div className="max-w-xl">
              <div className="font-mono text-[10px] uppercase tracking-[0.16em] text-[#69D6A4]">
                Real Satellite Data · Munich, Germany ({compareLayer.acquisitionDate.slice(0, 10)})
              </div>
              <p className="mt-1 text-[13px] leading-relaxed text-[#EAF2F8]">
                {compareMeta.plainExplanation}
              </p>
            </div>

            <div className="flex items-center gap-5 shrink-0">
              {compareLayer.telemetry.map((t) => (
                <div key={t.label} className="text-right">
                  <div className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-[#A1B3C5]">
                    {t.label}
                  </div>
                  <div className="font-display text-base font-medium text-[#EAF2F8]">
                    {t.value}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Accessible Range Slider + Plain-Language Color Legend */}
        <div className="mt-5 grid grid-cols-1 lg:grid-cols-12 gap-5 items-center">
          <div className="lg:col-span-5 flex items-center gap-3">
            <label
              htmlFor="vision-split-slider"
              className="font-mono text-[11px] uppercase tracking-[0.12em] text-[#A1B3C5] shrink-0"
            >
              Compare
            </label>
            <input
              id="vision-split-slider"
              type="range"
              min={5}
              max={95}
              step={1}
              value={Math.round(splitPct)}
              onChange={(e) => {
                setSweeping(false);
                setSplitPct(Number(e.target.value));
              }}
              className="flex-1 accent-[#8BD8F7] cursor-pointer"
              aria-label="Adjust comparison split between natural view and selected satellite view"
            />
            <span className="font-mono text-[11px] text-[#EAF2F8] w-10 text-right">
              {Math.round(splitPct)}%
            </span>
          </div>

          <div className="lg:col-span-7 flex flex-wrap items-center justify-between lg:justify-end gap-x-5 gap-y-2">
            {compareMeta.plainLegend.map((item) => (
              <span
                key={item.label}
                className="inline-flex items-center gap-2 text-xs text-[#A1B3C5]"
              >
                <span
                  className="w-2.5 h-2.5 rounded-xs border border-white/15 shrink-0"
                  style={{ backgroundColor: item.color }}
                />
                {item.label}
              </span>
            ))}
          </div>
        </div>

        {/* Mobile Plain-Language Summary */}
        <div className="mt-5 md:hidden pt-4 border-t border-[#263543] space-y-2.5">
          <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#69D6A4]">
            {compareMeta.friendlyName} · {compareMeta.techTerm}
          </div>
          <p className="text-xs leading-relaxed text-[#A1B3C5]">
            {compareMeta.plainExplanation}
          </p>
        </div>
      </div>
    </section>
  );
}
