"use client";

import { AlertTriangle, ShieldCheck } from "lucide-react";
import { useState } from "react";
import {
  LAKE_CONSTANCE_OBSERVATION,
  VERIFIED_MODEL_METRICS,
} from "@/data/showcase";

/**
 * Computes SVG coordinates on the scientific Precision (x) vs Recall (y) scatter plane
 * spanning 25%..100% on both axes so all 8 verified DFC2020 classes distribute clearly.
 */
function toPlotX(precisionPct: number): number {
  const minP = 25;
  const maxP = 102;
  const left = 64;
  const width = 472;
  return left + ((precisionPct - minP) / (maxP - minP)) * width;
}

function toPlotY(recallPct: number): number {
  const minR = 25;
  const maxR = 102;
  const top = 34;
  const height = 286;
  return top + height - ((recallPct - minR) / (maxR - minR)) * height;
}

function isoF1Path(f1: number): string {
  const pts: string[] = [];
  for (let p = 32; p <= 100; p += 2) {
    const pDec = p / 100;
    const denom = 2 * pDec - f1;
    if (denom <= 0.04) continue;
    const rPct = ((f1 * pDec) / denom) * 100;
    if (rPct >= 26 && rPct <= 101) {
      pts.push(
        `${pts.length === 0 ? "M" : "L"} ${toPlotX(p).toFixed(1)} ${toPlotY(
          rPct
        ).toFixed(1)}`
      );
    }
  }
  return pts.join(" ");
}

export function ScientificFoundationV2() {
  const [activeClassName, setActiveClassName] = useState<string>("Water");
  const activeClass =
    VERIFIED_MODEL_METRICS.perClassValidation.find(
      (c) => c.name === activeClassName
    ) ?? VERIFIED_MODEL_METRICS.perClassValidation[0];

  const activeX = toPlotX(activeClass.precision);
  const activeY = toPlotY(activeClass.recall);

  return (
    <section
      id="research"
      className="relative z-10 scroll-mt-16 py-20 sm:py-28 px-5 sm:px-8 lg:px-12 border-t border-[#E9F0F6]/8"
    >
      <div className="mx-auto max-w-[1440px]">
        {/* Monumental Editorial Hero Number Band (Zero Admin Dashboard Boxes) */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-end pb-14 border-b border-[#E9F0F6]/12">
          <div className="lg:col-span-6">
            <p className="font-mono text-[11px] uppercase tracking-[0.26em] text-[#79CFE5] mb-3">
              05 / Built on Science
            </p>
            <h2 className="font-display text-3xl sm:text-5xl font-medium tracking-[-0.035em] leading-[1.02] text-[#E9F0F6] mb-4">
              Built on science.
            </h2>
            <div className="flex items-baseline gap-4 flex-wrap">
              <span className="font-display text-[68px] sm:text-[96px] lg:text-[112px] font-medium tracking-[-0.05em] leading-[0.88] text-[#E9F0F6]">
                {VERIFIED_MODEL_METRICS.fullValMiou}
              </span>
              <span className="font-mono text-xs uppercase tracking-[0.18em] text-[#79CFE5]">
                Verified Validation Score (mIoU)
              </span>
            </div>
          </div>

          <div className="lg:col-span-6 space-y-5">
            <p className="text-[15.5px] leading-[1.65] text-[#9EB0C2]">
              Validation mIoU measures how closely predicted land-type
              boundaries overlap real reference maps across all 8 classes —
              stricter than ordinary pixel accuracy. Evaluated on 986 validation
              patches; the 986-patch test split remains untouched.
            </p>
            <div className="flex flex-wrap items-center gap-x-8 gap-y-3 font-mono text-xs">
              <div>
                <span className="text-[#667A8E] block text-[10px] uppercase tracking-[0.14em]">
                  Macro F1
                </span>
                <span className="text-[#E9F0F6] text-base font-medium">
                  {VERIFIED_MODEL_METRICS.macroF1}
                </span>
              </div>
              <div>
                <span className="text-[#667A8E] block text-[10px] uppercase tracking-[0.14em]">
                  Overall Acc
                </span>
                <span className="text-[#E9F0F6] text-base font-medium">
                  {VERIFIED_MODEL_METRICS.overallAccuracy}
                </span>
              </div>
              <div>
                <span className="text-[#667A8E] block text-[10px] uppercase tracking-[0.14em]">
                  Parameters
                </span>
                <span className="text-[#E9F0F6] text-base font-medium">
                  {VERIFIED_MODEL_METRICS.parameters}
                </span>
              </div>
              <div>
                <span className="text-[#667A8E] block text-[10px] uppercase tracking-[0.14em]">
                  val_select (690)
                </span>
                <span className="text-[#38B89A] text-base font-medium">
                  {VERIFIED_MODEL_METRICS.valSelectMiou}
                </span>
              </div>
            </div>
          </div>
        </div>

        {/* Interactive Precision-Recall-IoU Scientific Chart (7 cols) + Cross-Sensor & Limitations (5 cols) */}
        <div className="pt-14 grid grid-cols-1 lg:grid-cols-12 gap-12 items-start">
          {/* Bespoke Scientific Precision vs Recall Scatter & Iso-F1 Plot */}
          <div className="lg:col-span-7 space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="font-display text-2xl font-medium tracking-[-0.02em] text-[#E9F0F6]">
                  Class Precision vs. Recall Spectrum (Bubble Size = IoU)
                </h3>
                <p className="font-mono text-[10.5px] text-[#667A8E] mt-1">
                  Hover or select any class dot · source:
                  experiments/unet_ms13_wce_dice_e10/summary.json
                </p>
              </div>
              <span className="inline-flex items-center gap-1.5 font-mono text-[10.5px] text-[#38B89A]">
                <ShieldCheck className="w-3.5 h-3.5" />
                SHA-256 Locked
              </span>
            </div>

            <div className="relative rounded-2xl border border-[#E9F0F6]/10 bg-[#050A11]/75 p-4 sm:p-5 overflow-hidden">
              <svg
                viewBox="0 0 580 375"
                className="w-full h-auto select-none"
                role="img"
                aria-label="Precision versus recall scatter chart with iso-F1 contours for all eight land-cover classes"
              >
                {/* Plot frame gridlines */}
                {[40, 60, 80, 100].map((v) => (
                  <g key={v}>
                    <line
                      x1={toPlotX(v)}
                      y1={34}
                      x2={toPlotX(v)}
                      y2={320}
                      stroke="rgba(233,240,246,0.07)"
                      strokeWidth="1"
                    />
                    <line
                      x1={64}
                      y1={toPlotY(v)}
                      x2={536}
                      y2={toPlotY(v)}
                      stroke="rgba(233,240,246,0.07)"
                      strokeWidth="1"
                    />
                    <text
                      x={toPlotX(v)}
                      y={340}
                      textAnchor="middle"
                      fill="#667A8E"
                      fontSize="10"
                      fontFamily="monospace"
                    >
                      {v}%
                    </text>
                    <text
                      x={52}
                      y={toPlotY(v) + 3}
                      textAnchor="end"
                      fill="#667A8E"
                      fontSize="10"
                      fontFamily="monospace"
                    >
                      {v}%
                    </text>
                  </g>
                ))}

                {/* Iso-F1 scientific contour arcs */}
                {[0.45, 0.65, 0.8, 0.92].map((f1) => (
                  <path
                    key={f1}
                    d={isoF1Path(f1)}
                    fill="none"
                    stroke="rgba(121, 207, 229, 0.2)"
                    strokeDasharray="3 4"
                    strokeWidth="1"
                  />
                ))}
                <text x={505} y={108} fill="#667A8E" fontSize="9" fontFamily="monospace">
                  F1=0.80
                </text>
                <text x={505} y={182} fill="#667A8E" fontSize="9" fontFamily="monospace">
                  F1=0.65
                </text>

                {/* Axis Titles */}
                <text
                  x={300}
                  y={364}
                  textAnchor="middle"
                  fill="#9EB0C2"
                  fontSize="10.5"
                  fontFamily="monospace"
                  letterSpacing="1.4"
                >
                  VALIDATION PRECISION (%)
                </text>
                <text
                  x={18}
                  y={178}
                  textAnchor="middle"
                  fill="#9EB0C2"
                  fontSize="10.5"
                  fontFamily="monospace"
                  letterSpacing="1.4"
                  transform="rotate(-90 18 178)"
                >
                  VALIDATION RECALL (%)
                </text>

                {/* Active class projection crosshairs */}
                <line
                  x1={activeX}
                  y1={activeY}
                  x2={activeX}
                  y2={320}
                  stroke="#79CFE5"
                  strokeOpacity="0.45"
                  strokeDasharray="3 3"
                />
                <line
                  x1={64}
                  y1={activeY}
                  x2={activeX}
                  y2={activeY}
                  stroke="#79CFE5"
                  strokeOpacity="0.45"
                  strokeDasharray="3 3"
                />

                {/* 8 Verified Land-Cover Class Bubbles with collision-free editorial labels */}
                {VERIFIED_MODEL_METRICS.perClassValidation.map((cls) => {
                  const cx = toPlotX(cls.precision);
                  const cy = toPlotY(cls.recall);
                  const r = 6 + (cls.iou / 100) * 14;
                  const isSelected = cls.name === activeClass.name;
                  const customOffsets: Record<
                    string,
                    { dx: number; dy: number; anchor: "start" | "end" | "middle" }
                  > = {
                    Water: { dx: -r - 9, dy: 4, anchor: "end" },
                    Forest: { dx: 0, dy: -r - 8, anchor: "middle" },
                    "Urban / Built-up": { dx: -r - 8, dy: 4, anchor: "end" },
                    Croplands: { dx: 0, dy: r + 14, anchor: "middle" },
                    Grassland: { dx: -r - 8, dy: 4, anchor: "end" },
                    Shrubland: { dx: r + 9, dy: 4, anchor: "start" },
                    Wetlands: { dx: r + 9, dy: 4, anchor: "start" },
                    Barren: { dx: r + 9, dy: 4, anchor: "start" },
                  };
                  const pos = customOffsets[cls.name] ?? {
                    dx: r + 8,
                    dy: 4,
                    anchor: "start",
                  };
                  return (
                    <g
                      key={cls.name}
                      onMouseEnter={() => setActiveClassName(cls.name)}
                      onClick={() => setActiveClassName(cls.name)}
                      className="cursor-pointer"
                    >
                      {isSelected && (
                        <circle
                          cx={cx}
                          cy={cy}
                          r={r + 6}
                          fill="none"
                          stroke="#79CFE5"
                          strokeWidth="1.2"
                          strokeOpacity="0.7"
                        />
                      )}
                      <circle
                        cx={cx}
                        cy={cy}
                        r={r}
                        fill={cls.color}
                        fillOpacity={isSelected ? 0.92 : 0.68}
                        stroke={isSelected ? "#E9F0F6" : "rgba(233,240,246,0.35)"}
                        strokeWidth={isSelected ? 1.8 : 1}
                      />
                      <text
                        x={cx + pos.dx}
                        y={cy + pos.dy}
                        textAnchor={pos.anchor}
                        fill={isSelected ? "#E9F0F6" : "#9EB0C2"}
                        fontSize={isSelected ? "11" : "9.8"}
                        fontWeight={isSelected ? "600" : "400"}
                        fontFamily="monospace"
                      >
                        {cls.name.replace(" / Built-up", "")}
                      </text>
                    </g>
                  );
                })}
              </svg>

              {/* Live Selected Class Readout Footer */}
              <div className="mt-3 pt-3 border-t border-[#E9F0F6]/10 flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <span
                    className="w-3 h-3 rounded-xs"
                    style={{ backgroundColor: activeClass.color }}
                  />
                  <span className="font-display text-base font-medium text-[#E9F0F6]">
                    {activeClass.name}
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-5 font-mono text-xs">
                  <span>
                    <span className="text-[#667A8E]">IoU </span>
                    <strong className="text-[#79CFE5]">
                      {activeClass.iou.toFixed(2)}%
                    </strong>
                  </span>
                  <span>
                    <span className="text-[#667A8E]">Precision </span>
                    <strong className="text-[#E9F0F6]">
                      {activeClass.precision.toFixed(2)}%
                    </strong>
                  </span>
                  <span>
                    <span className="text-[#667A8E]">Recall </span>
                    <strong className="text-[#38B89A]">
                      {activeClass.recall.toFixed(2)}%
                    </strong>
                  </span>
                </div>
              </div>
            </div>

            {/* Accessible Class Selector Chips */}
            <div className="flex flex-wrap gap-1.5">
              {VERIFIED_MODEL_METRICS.perClassValidation.map((cls) => {
                const selected = cls.name === activeClass.name;
                return (
                  <button
                    key={cls.name}
                    type="button"
                    onClick={() => setActiveClassName(cls.name)}
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full font-mono text-[10.5px] border transition-colors cursor-pointer ${
                      selected
                        ? "border-[#79CFE5] bg-[#79CFE5]/15 text-[#E9F0F6]"
                        : "border-[#E9F0F6]/10 text-[#9EB0C2] hover:border-[#79CFE5]/40"
                    }`}
                  >
                    <span
                      className="w-2 h-2 rounded-xs"
                      style={{ backgroundColor: cls.color }}
                    />
                    <span>{cls.name.replace(" / Built-up", "")}</span>
                    <span className="text-[#667A8E]">
                      {cls.iou.toFixed(1)}%
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Right Column: Cross-Sensor Agreement & Transparent Limitations Ledger */}
          <div className="lg:col-span-5 space-y-8">
            <div className="space-y-4">
              <div className="font-mono text-[10.5px] uppercase tracking-[0.2em] text-[#79CFE5]">
                Cross-Sensor Verification · Lake Constance
              </div>
              <div className="grid grid-cols-2 gap-3">
                <figure className="overflow-hidden rounded-xl border border-[#E9F0F6]/12 bg-[#04080E]">
                  <img
                    src="/showcase/lake_sar_20261015.png"
                    alt="Sentinel-1C SAR backscatter over Lake Constance"
                    className="w-full aspect-[604/347] object-cover"
                  />
                  <figcaption className="px-3 py-2 font-mono text-[10px] text-[#9EB0C2]">
                    S1C RTC Radar · 2026-10-15
                  </figcaption>
                </figure>
                <figure className="overflow-hidden rounded-xl border border-[#38B89A]/30 bg-[#04080E]">
                  <img
                    src="/showcase/lake_agreement.png"
                    alt="Optical and SAR water mask agreement over Lake Constance"
                    className="w-full aspect-[604/347] object-cover"
                  />
                  <figcaption className="px-3 py-2 font-mono text-[10px] text-[#38B89A]">
                    Joint Water IoU · {LAKE_CONSTANCE_OBSERVATION.jointIoU}
                  </figcaption>
                </figure>
              </div>
              <p className="text-xs leading-relaxed text-[#9EB0C2]">
                Production multimodal analysis performs{" "}
                <span className="text-[#E9F0F6]">evidence-level fusion</span>{" "}
                between independent optical U-Net predictions and Sentinel-1 RTC
                backscatter masks. Trained neural optical–SAR models remain
                deployment-locked in Phase V research evaluation.
              </p>
            </div>

            <div className="pt-7 border-t border-[#E9F0F6]/10 space-y-4">
              <div className="flex items-center gap-2 font-mono text-[10.5px] uppercase tracking-[0.18em] text-[#E9F0F6]">
                <AlertTriangle className="w-3.5 h-3.5 text-[#79CFE5]" />
                <span>Documented Limitations & Scope</span>
              </div>
              <dl className="space-y-3 text-xs leading-relaxed">
                <div>
                  <dt className="text-[#E9F0F6] font-medium">
                    Rare-class confusion
                  </dt>
                  <dd className="text-[#9EB0C2] mt-0.5">
                    Wetlands (28.22% IoU, 39.8% precision) and Barren (26.14%
                    IoU) remain sensitive to shadowed parkland and bright urban
                    surfaces.
                  </dd>
                </div>
                <div>
                  <dt className="text-[#E9F0F6] font-medium">
                    Benchmark split scope & sealed test set
                  </dt>
                  <dd className="text-[#9EB0C2] mt-0.5">
                    Reprocessed DFC2020 splits are patch-disjoint within the
                    original test scenes. All 986 held-out test patches remain
                    untouched; confidence scores are uncalibrated.
                  </dd>
                </div>
                <div>
                  <dt className="text-[#E9F0F6] font-medium">
                    Strict 13-band L1C domain lock
                  </dt>
                  <dd className="text-[#9EB0C2] mt-0.5">
                    Locked baseline requires all 13 Sentinel-2 L1C bands
                    including B10; 12-band L2A inputs are explicitly rejected
                    rather than fabricated.
                  </dd>
                </div>
              </dl>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
