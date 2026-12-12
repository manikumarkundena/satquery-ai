"use client";

import { MoveHorizontal } from "lucide-react";
import { useCallback, useRef, useState } from "react";
import {
  MUNICH_LAYERS,
  MUNICH_OBSERVATION,
  type ShowcaseLayer,
} from "@/data/showcase";

export function BeyondVisionCompare() {
  const [baseLayerId, setBaseLayerId] = useState<ShowcaseLayer["id"]>("rgb");
  const [compareLayerId, setCompareLayerId] =
    useState<ShowcaseLayer["id"]>("segmentation");
  const [splitPct, setSplitPct] = useState<number>(52);
  const [dragging, setDragging] = useState(false);
  const frameRef = useRef<HTMLDivElement>(null);

  const baseLayer =
    MUNICH_LAYERS.find((l) => l.id === baseLayerId) ?? MUNICH_LAYERS[0];
  const compareLayer =
    MUNICH_LAYERS.find((l) => l.id === compareLayerId) ?? MUNICH_LAYERS[3];

  const updateSplitFromClientX = useCallback((clientX: number) => {
    const rect = frameRef.current?.getBoundingClientRect();
    if (!rect || rect.width <= 0) return;
    const pct = ((clientX - rect.left) / rect.width) * 100;
    setSplitPct(Math.max(4, Math.min(96, Math.round(pct * 10) / 10)));
  }, []);

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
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
      className="relative scroll-mt-16 py-24 sm:py-32 px-5 sm:px-8 lg:px-12 border-t border-[#79CFE5]/10 bg-[#030609]"
    >
      <div className="mx-auto max-w-[1320px]">
        {/* Section header */}
        <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-6 mb-12">
          <div className="max-w-2xl">
            <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-[#79CFE5] mb-3">
              02 / Beyond Human Vision
            </p>
            <h2 className="font-display text-3xl sm:text-4xl lg:text-[44px] font-medium tracking-[-0.025em] leading-[1.08] text-[#E9F0F6]">
              One Earth corridor.
              <br />
              Five physical sensing layers.
            </h2>
          </div>
          <p className="text-sm sm:text-[15px] leading-relaxed text-[#9EB0C2] max-w-md">
            Drag the optical comparator across pixel-aligned Sentinel-2 L1C and
            Sentinel-1C RTC products acquired over{" "}
            <span className="text-[#E9F0F6]">{MUNICH_OBSERVATION.region}</span>{" "}
            ({MUNICH_OBSERVATION.gridPixels}).
          </p>
        </div>

        {/* Layer selection bar */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* Interactive Comparator Viewport */}
          <div className="lg:col-span-8 space-y-4">
            {/* Layer selector pills for the revealed (right) layer */}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div
                className="flex flex-wrap items-center gap-1.5"
                role="tablist"
                aria-label="Select analytical overlay layer"
              >
                {MUNICH_LAYERS.filter((l) => l.id !== "rgb").map((layer) => {
                  const active = compareLayerId === layer.id;
                  return (
                    <button
                      key={layer.id}
                      type="button"
                      role="tab"
                      aria-selected={active}
                      onClick={() => setCompareLayerId(layer.id)}
                      className={`px-3 py-1.5 rounded-full text-xs font-medium transition-colors cursor-pointer border ${
                        active
                          ? "bg-[#79CFE5]/16 border-[#79CFE5]/70 text-[#E9F0F6]"
                          : "bg-[#0C1520]/60 border-[#E9F0F6]/10 text-[#9EB0C2] hover:text-[#E9F0F6] hover:border-[#79CFE5]/30"
                      }`}
                    >
                      {layer.shortLabel}
                    </button>
                  );
                })}
              </div>

              {/* Left baseline toggle */}
              <div className="flex items-center gap-2 font-mono text-[11px] text-[#9EB0C2]">
                <span>Left:</span>
                <button
                  type="button"
                  onClick={() =>
                    setBaseLayerId((prev) => (prev === "rgb" ? "sar" : "rgb"))
                  }
                  className="px-2.5 py-1 rounded border border-[#E9F0F6]/15 bg-[#0C1520] hover:border-[#79CFE5]/50 text-[#E9F0F6] transition-colors cursor-pointer"
                >
                  {baseLayer.shortLabel}
                </button>
              </div>
            </div>

            {/* Pixel-aligned split image stage */}
            <div
              ref={frameRef}
              onPointerDown={handlePointerDown}
              onPointerMove={handlePointerMove}
              onPointerUp={handlePointerUp}
              onPointerCancel={handlePointerUp}
              className="relative w-full aspect-[568/378] rounded-xl overflow-hidden border border-[#79CFE5]/22 bg-[#070E16] select-none touch-none cursor-ew-resize"
              data-testid="imagery-comparator"
            >
              {/* Right / Analytical layer (full underneath) */}
              <img
                src={compareLayer.image}
                alt={`${compareLayer.label} over Munich`}
                draggable={false}
                className="absolute inset-0 w-full h-full object-cover"
              />

              {/* Left / Base layer (clipped to splitPct) */}
              <div
                className="absolute inset-0 overflow-hidden"
                style={{ clipPath: `inset(0 ${100 - splitPct}% 0 0)` }}
              >
                <img
                  src={baseLayer.image}
                  alt={`${baseLayer.label} over Munich`}
                  draggable={false}
                  className="w-full h-full object-cover"
                />
              </div>

              {/* Divider hairline & handle */}
              <div
                className="absolute inset-y-0 w-px bg-[#E9F0F6]/85 shadow-[0_0_12px_rgba(121,207,229,0.8)] pointer-events-none"
                style={{ left: `${splitPct}%` }}
              >
                <div className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-9 h-9 rounded-full bg-[#030609]/92 border border-[#79CFE5] flex items-center justify-center text-[#79CFE5] shadow-lg">
                  <MoveHorizontal className="w-4 h-4" />
                </div>
              </div>

              {/* Corner sensor labels */}
              <div className="absolute top-2.5 left-2.5 sm:top-3 sm:left-3 px-2 sm:px-2.5 py-1 rounded bg-[#030609]/85 backdrop-blur-sm border border-[#E9F0F6]/15 font-mono text-[9.5px] sm:text-[10px] tracking-[0.08em] uppercase text-[#E9F0F6] pointer-events-none">
                {baseLayer.shortLabel}
                <span className="hidden sm:inline">
                  {" "}
                  · {baseLayer.acquisitionDate.slice(0, 10)}
                </span>
              </div>
              <div className="absolute top-2.5 right-2.5 sm:top-3 sm:right-3 px-2 sm:px-2.5 py-1 rounded bg-[#030609]/85 backdrop-blur-sm border border-[#79CFE5]/35 font-mono text-[9.5px] sm:text-[10px] tracking-[0.08em] uppercase text-[#79CFE5] pointer-events-none">
                {compareLayer.shortLabel}
                <span className="hidden sm:inline">
                  {" "}
                  · {compareLayer.acquisitionDate.slice(0, 10)}
                </span>
              </div>

              {/* Bottom geospatial provenance strip */}
              <div className="absolute bottom-0 inset-x-0 px-3.5 py-2 bg-gradient-to-t from-[#030609]/92 via-[#030609]/70 to-transparent flex flex-wrap items-center justify-between gap-2 font-mono text-[10px] text-[#9EB0C2] pointer-events-none">
                <span>
                  {MUNICH_OBSERVATION.coordinates} · {MUNICH_OBSERVATION.crs}
                </span>
                <span>Split {Math.round(splitPct)}%</span>
              </div>
            </div>

            {/* Keyboard-accessible range control synced with drag comparator */}
            <div className="flex items-center gap-3">
              <label
                htmlFor="vision-split-slider"
                className="font-mono text-[11px] text-[#9EB0C2] shrink-0"
              >
                Comparator Position
              </label>
              <input
                id="vision-split-slider"
                type="range"
                min={4}
                max={96}
                step={1}
                value={Math.round(splitPct)}
                onChange={(e) => setSplitPct(Number(e.target.value))}
                className="flex-1 accent-[#79CFE5] cursor-pointer"
                aria-label="Adjust comparison split between optical and analytical layers"
              />
              <span className="font-mono text-[11px] text-[#E9F0F6] w-10 text-right">
                {Math.round(splitPct)}%
              </span>
            </div>
          </div>

          {/* Right Technical Readout Panel */}
          <aside className="lg:col-span-4 rounded-xl border border-[#E9F0F6]/10 bg-[#0C1520]/65 p-6 space-y-5">
            <div>
              <span className="inline-flex items-center gap-2 font-mono text-[10.5px] uppercase tracking-[0.14em] text-[#38B89A]">
                <span className="w-1.5 h-1.5 rounded-full bg-[#38B89A]" />
                Verified Satellite Product
              </span>
              <h3 className="mt-2 font-display text-xl font-medium text-[#E9F0F6]">
                {compareLayer.label}
              </h3>
              <p className="mt-2 text-sm leading-relaxed text-[#9EB0C2]">
                {compareLayer.summary}
              </p>
            </div>

            {/* Key measurements */}
            <div className="grid grid-cols-3 gap-2.5 pt-1">
              {compareLayer.telemetry.map((t) => (
                <div
                  key={t.label}
                  className="rounded-lg border border-[#E9F0F6]/8 bg-[#030609]/65 p-2.5"
                >
                  <div className="font-mono text-[9.5px] uppercase tracking-[0.08em] text-[#667A8E]">
                    {t.label}
                  </div>
                  <div className="mt-1 font-mono text-xs font-medium text-[#E9F0F6]">
                    {t.value}
                  </div>
                </div>
              ))}
            </div>

            {/* Legend where applicable */}
            {compareLayer.legend && (
              <div className="pt-2 border-t border-[#E9F0F6]/10">
                <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#667A8E] mb-2.5">
                  Layer Legend
                </div>
                <div className="grid grid-cols-2 gap-2">
                  {compareLayer.legend.map((item) => (
                    <div
                      key={item.label}
                      className="flex items-center gap-2 text-xs text-[#9EB0C2]"
                    >
                      <span
                        className="w-2.5 h-2.5 rounded-xs shrink-0 border border-white/15"
                        style={{ backgroundColor: item.color }}
                      />
                      <span className="truncate">{item.label}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Strict provenance metadata */}
            <dl className="pt-3 border-t border-[#E9F0F6]/10 space-y-2 font-mono text-[11px]">
              <div className="flex justify-between gap-3">
                <dt className="text-[#667A8E]">Sensor</dt>
                <dd className="text-[#E9F0F6] text-right">{compareLayer.sensor}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-[#667A8E]">Scene ID</dt>
                <dd className="text-[#79CFE5] text-right break-all">
                  {compareLayer.sceneId}
                </dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-[#667A8E]">Grid / CRS</dt>
                <dd className="text-[#E9F0F6] text-right">
                  {compareLayer.resolution} · {compareLayer.crs}
                </dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-[#667A8E]">Provenance</dt>
                <dd className="text-[#9EB0C2] text-right">{compareLayer.source}</dd>
              </div>
            </dl>
          </aside>
        </div>
      </div>
    </section>
  );
}
