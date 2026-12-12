"use client";

import { AlertTriangle, ShieldCheck } from "lucide-react";
import {
  LAKE_CONSTANCE_OBSERVATION,
  VERIFIED_MODEL_METRICS,
} from "@/data/showcase";

export function ScientificFoundation() {
  return (
    <section
      id="research"
      className="relative scroll-mt-16 py-24 sm:py-32 px-5 sm:px-8 lg:px-12 border-t border-[#79CFE5]/10 bg-[#050A10]"
    >
      <div className="mx-auto max-w-[1320px]">
        <div className="max-w-2xl mb-14">
          <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-[#79CFE5] mb-3">
            05 / Scientific Foundation
          </p>
          <h2 className="font-display text-3xl sm:text-4xl lg:text-[44px] font-medium tracking-[-0.025em] leading-[1.08] text-[#E9F0F6]">
            Reproducible validation.
            <br />
            Transparent limitations.
          </h2>
          <p className="mt-4 text-sm sm:text-[15px] leading-relaxed text-[#9EB0C2]">
            SatQuery AI reports independently recomputed validation metrics on
            the DFC2020 Sentinel-2 benchmark, separates model predictions from
            real-world ground truth, and keeps the 986-patch held-out test
            partition untouched.
          </p>
        </div>

        {/* Top key benchmark strip */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-10">
          {[
            {
              label: "Validation mIoU",
              value: VERIFIED_MODEL_METRICS.fullValMiou,
              sub: "986-patch DFC2020 val (57.72% val_select)",
            },
            {
              label: "Macro F1 Score",
              value: VERIFIED_MODEL_METRICS.macroF1,
              sub: "Weighted CE + Multiclass Soft Dice",
            },
            {
              label: "Overall Accuracy",
              value: VERIFIED_MODEL_METRICS.overallAccuracy,
              sub: "Across 8 land-cover classes (13 bands)",
            },
            {
              label: "Model Capacity",
              value: VERIFIED_MODEL_METRICS.parameters,
              sub: "Locked MS13 U-Net · base_channels=32",
            },
          ].map((stat) => (
            <div
              key={stat.label}
              className="rounded-xl border border-[#E9F0F6]/10 bg-[#0C1520]/70 p-5"
            >
              <div className="font-mono text-[10.5px] uppercase tracking-[0.14em] text-[#667A8E]">
                {stat.label}
              </div>
              <div className="mt-2 font-display text-3xl sm:text-4xl font-medium tracking-[-0.02em] text-[#E9F0F6]">
                {stat.value}
              </div>
              <div className="mt-1.5 font-mono text-[11px] text-[#9EB0C2]">
                {stat.sub}
              </div>
            </div>
          ))}
        </div>

        {/* Two-column detailed scientific panel */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Per-class validation IoU breakdown */}
          <div className="lg:col-span-7 rounded-xl border border-[#E9F0F6]/10 bg-[#0C1520]/65 p-6">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-5">
              <div>
                <h3 className="font-display text-lg font-medium text-[#E9F0F6]">
                  Per-Class Validation IoU (Locked MS13 U-Net)
                </h3>
                <p className="font-mono text-[11px] text-[#667A8E] mt-0.5">
                  Source: experiments/unet_ms13_wce_dice_e10/summary.json · 986
                  validation patches
                </p>
              </div>
              <span className="inline-flex items-center gap-1.5 font-mono text-[10.5px] text-[#38B89A]">
                <ShieldCheck className="w-3.5 h-3.5" />
                SHA-256 Locked
              </span>
            </div>

            <div className="space-y-3.5">
              {VERIFIED_MODEL_METRICS.perClassValidation.map((cls) => (
                <div key={cls.name} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <span className="flex items-center gap-2 text-[#E9F0F6] font-medium">
                      <span
                        className="w-2.5 h-2.5 rounded-xs"
                        style={{ backgroundColor: cls.color }}
                      />
                      {cls.name}
                    </span>
                    <span className="font-mono text-[11px] text-[#9EB0C2]">
                      IoU{" "}
                      <strong className="text-[#E9F0F6] font-medium">
                        {cls.iou.toFixed(2)}%
                      </strong>{" "}
                      · P {cls.precision.toFixed(1)}% · R{" "}
                      {cls.recall.toFixed(1)}%
                    </span>
                  </div>
                  <div className="h-1.5 w-full rounded-full bg-[#030609] overflow-hidden">
                    <div
                      className="h-full rounded-full transition-all duration-500"
                      style={{
                        width: `${cls.iou}%`,
                        backgroundColor:
                          cls.iou >= 55 ? "#79CFE5" : "#38B89A",
                        opacity: cls.iou >= 40 ? 0.92 : 0.65,
                      }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Right: Cross-sensor verification + Transparent Limitations */}
          <div className="lg:col-span-5 flex flex-col gap-6">
            {/* Evidence-Level Optical + SAR benchmark card */}
            <div className="rounded-xl border border-[#E9F0F6]/10 bg-[#0C1520]/65 p-6 space-y-4">
              <div className="font-mono text-[10.5px] uppercase tracking-[0.14em] text-[#79CFE5]">
                Cross-Sensor Optical + SAR Evidence
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="rounded-lg overflow-hidden border border-[#E9F0F6]/10 bg-[#030609]">
                  <img
                    src="/showcase/lake_sar_20261015.png"
                    alt="Sentinel-1 SAR over Lake Constance"
                    className="w-full aspect-[604/347] object-cover"
                  />
                  <div className="px-2.5 py-1.5 font-mono text-[9.5px] text-[#9EB0C2]">
                    Lake Constance · S1C SAR
                  </div>
                </div>
                <div className="rounded-lg overflow-hidden border border-[#E9F0F6]/10 bg-[#030609]">
                  <img
                    src="/showcase/lake_agreement.png"
                    alt="Optical and SAR water agreement over Lake Constance"
                    className="w-full aspect-[604/347] object-cover"
                  />
                  <div className="px-2.5 py-1.5 font-mono text-[9.5px] text-[#38B89A]">
                    Water IoU: {LAKE_CONSTANCE_OBSERVATION.jointIoU}
                  </div>
                </div>
              </div>
              <p className="text-xs leading-relaxed text-[#9EB0C2]">
                Production multimodal analysis uses{" "}
                <span className="text-[#E9F0F6]">evidence-level fusion</span>{" "}
                between independent optical U-Net outputs and Sentinel-1 RTC
                backscatter masks. Trained neural optical–SAR models are in
                controlled Phase V research evaluation and remain locked out of
                live inference.
              </p>
            </div>

            {/* Known Model & Dataset Limitations */}
            <div className="rounded-xl border border-[#E9F0F6]/10 bg-[#0C1520]/65 p-6 space-y-3 flex-1">
              <div className="flex items-center gap-2 font-mono text-[10.5px] uppercase tracking-[0.14em] text-[#E9F0F6]">
                <AlertTriangle className="w-3.5 h-3.5 text-[#79CFE5]" />
                <span>Documented Scientific Limitations</span>
              </div>
              <ul className="space-y-2.5 text-xs leading-relaxed text-[#9EB0C2]">
                <li>
                  <strong className="text-[#E9F0F6] font-medium">
                    Rare-class uncertainty:
                  </strong>{" "}
                  Wetlands (28.22% IoU, 39.8% precision) and Barren (26.14% IoU)
                  exhibit elevated confusion with shadowed parkland and
                  impervious surfaces.
                </li>
                <li>
                  <strong className="text-[#E9F0F6] font-medium">
                    Benchmark split scope:
                  </strong>{" "}
                  Reprocessed DFC2020 splits are patch-disjoint within the
                  original test scenes, not geographically independent across
                  unseen continents.
                </li>
                <li>
                  <strong className="text-[#E9F0F6] font-medium">
                    Spectral domain lock:
                  </strong>{" "}
                  The locked optical baseline requires all 13 Sentinel-2 L1C
                  bands including B10; 12-band L2A products are explicitly
                  rejected rather than fabricated.
                </li>
                <li>
                  <strong className="text-[#E9F0F6] font-medium">
                    Held-out integrity:
                  </strong>{" "}
                  All 986 test patches remain sealed and untouched; confidence
                  scores are explicitly labeled uncalibrated.
                </li>
              </ul>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
