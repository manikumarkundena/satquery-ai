"use client";

import { Beaker, CheckCircle2, Compass, Lock, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { SatQueryLogo } from "@/components/SatQueryLogo";
import { VERIFIED_MODEL_METRICS } from "@/data/showcase";

const PHASE5_BENCHMARKS = [
  {
    id: "E0",
    name: "Locked 13-Band Optical U-Net",
    modalities: "Sentinel-2 L1C (13 bands)",
    clearMiou: "57.72%",
    macroF1: "69.88%",
    oa: "82.58%",
    cloud60: "32.02%",
    sarOnly: "—",
    status: "Active Production",
    active: true,
  },
  {
    id: "E1",
    name: "SAR-Only U-Net",
    modalities: "Sentinel-1 (VV, VH, VV/VH)",
    clearMiou: "—",
    macroF1: "—",
    oa: "—",
    cloud60: "—",
    sarOnly: "43.85%",
    status: "Research / Locked",
    active: false,
  },
  {
    id: "E2",
    name: "Early-Fusion U-Net",
    modalities: "Optical (13) + SAR (3)",
    clearMiou: "61.48%",
    macroF1: "73.23%",
    oa: "85.22%",
    cloud60: "33.08%",
    sarOnly: "5.28%",
    status: "Research / Locked",
    active: false,
  },
  {
    id: "E3",
    name: "Dual-Encoder Fusion U-Net",
    modalities: "Dual Encoders + Multi-Scale Fusion",
    clearMiou: "62.79%",
    macroF1: "74.61%",
    oa: "85.56%",
    cloud60: "35.75%",
    sarOnly: "7.60%",
    status: "Research / Locked",
    active: false,
  },
  {
    id: "E4",
    name: "Gated Dual-Encoder + Modality Dropout",
    modalities: "Gated Fusion + Validity Masks",
    clearMiou: "60.75%",
    macroF1: "72.69%",
    oa: "84.40%",
    cloud60: "50.90%",
    sarOnly: "37.65%",
    status: "Research / Locked",
    active: false,
  },
];

const E5_CALIBRATION = [
  { method: "Uncalibrated E4", nll: "0.42524", oa: "84.53%" },
  { method: "Scalar Temperature Scaling (5-fold OOF)", nll: "0.42074", oa: "84.53%" },
  { method: "Vector Scaling — No Bias (5-fold OOF)", nll: "0.40947", oa: "85.56%" },
  { method: "Vector Scaling — With Bias (5-fold OOF)", nll: "0.40335", oa: "85.64%" },
];

export default function ResearchPage() {
  return (
    <div className="min-h-screen bg-[#05080E] text-[#EAF2F8] font-sans">
      <header className="h-14 border-b border-[#263543] bg-[#0B1420]/95 backdrop-blur-md px-5 sm:px-8 flex items-center justify-between sticky top-0 z-30">
        <div className="flex items-center gap-6">
          <Link href="/" className="inline-flex items-center">
            <SatQueryLogo size={24} showWordmark />
          </Link>
          <nav className="hidden md:flex items-center gap-1 text-xs">
            <Link href="/workspace" className="px-3 py-1.5 rounded-lg text-[#A1B3C5] hover:text-[#EAF2F8] hover:bg-[#192B3B]/60">
              Explorer
            </Link>
            <Link href="/workspace?mode=studio" className="px-3 py-1.5 rounded-lg text-[#A1B3C5] hover:text-[#EAF2F8] hover:bg-[#192B3B]/60">
              Studio
            </Link>
            <Link href="/dashboard" className="px-3 py-1.5 rounded-lg text-[#A1B3C5] hover:text-[#EAF2F8] hover:bg-[#192B3B]/60">
              Dashboard
            </Link>
            <Link href="/monitor" className="px-3 py-1.5 rounded-lg text-[#A1B3C5] hover:text-[#EAF2F8] hover:bg-[#192B3B]/60">
              Monitor
            </Link>
            <Link href="/reports" className="px-3 py-1.5 rounded-lg text-[#A1B3C5] hover:text-[#EAF2F8] hover:bg-[#192B3B]/60">
              Reports
            </Link>
            <Link href="/research" className="px-3 py-1.5 rounded-lg bg-[#192B3B] text-[#EAF2F8] font-medium">
              Research
            </Link>
          </nav>
        </div>

        <Link
          href="/workspace"
          className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-[#EAF2F8] hover:bg-white text-[#05080E] text-xs font-semibold"
        >
          <Compass className="w-3.5 h-3.5" />
          <span>Open Explorer</span>
        </Link>
      </header>

      <main className="mx-auto max-w-6xl px-5 sm:px-8 py-8 space-y-8">
        <div className="border-b border-[#263543] pb-6">
          <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-[#8BD8F7] mb-2">
            AI & Scientific Research
          </p>
          <h1 className="font-display text-3xl sm:text-4xl font-medium tracking-[-0.03em]">
            Model Benchmarks, Robustness & Calibration (E0–E5)
          </h1>
          <p className="mt-2 text-sm text-[#A1B3C5] max-w-3xl">
            Verified validation metrics on the DFC2020 reprocessed benchmark. Production
            inference uses the locked 13-band optical U-Net ({VERIFIED_MODEL_METRICS.parameters} parameters,{" "}
            {VERIFIED_MODEL_METRICS.fullValMiou} full-validation mIoU); multimodal checkpoints E1–E4
            remain deployment-locked under controlled Phase V research evaluation.
          </p>
        </div>

        {/* Locked Production Model Summary */}
        <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="rounded-2xl border border-[#263543] bg-[#0B1420] p-4">
            <div className="font-mono text-[10px] uppercase text-[#8BD8F7]">Production Model (E0)</div>
            <div className="mt-1 font-display text-xl font-medium">{VERIFIED_MODEL_METRICS.fullValMiou} mIoU</div>
            <div className="mt-1 text-xs text-[#A1B3C5]">986 validation patches · {VERIFIED_MODEL_METRICS.overallAccuracy} OA</div>
          </div>
          <div className="rounded-2xl border border-[#263543] bg-[#0B1420] p-4">
            <div className="font-mono text-[10px] uppercase text-[#8BD8F7]">Verified Capacity</div>
            <div className="mt-1 font-display text-xl font-medium">{VERIFIED_MODEL_METRICS.parameters} params</div>
            <div className="mt-1 text-xs text-[#A1B3C5]">base_channels=32, bilinear U-Net</div>
          </div>
          <div className="rounded-2xl border border-[#263543] bg-[#0B1420] p-4">
            <div className="font-mono text-[10px] uppercase text-[#69D6A4]">Best Clear-Sky (E3)</div>
            <div className="mt-1 font-display text-xl font-medium">62.79% mIoU</div>
            <div className="mt-1 text-xs text-[#A1B3C5]">Dual-encoder on val_select (690 patches)</div>
          </div>
          <div className="rounded-2xl border border-[#263543] bg-[#0B1420] p-4">
            <div className="font-mono text-[10px] uppercase text-[#69D6A4]">60% Sim Cloud (E4)</div>
            <div className="mt-1 font-display text-xl font-medium">50.90% mIoU</div>
            <div className="mt-1 text-xs text-[#A1B3C5]">vs 32.02% for optical-only E0</div>
          </div>
        </section>

        {/* E0–E4 Comparative Table */}
        <section className="rounded-2xl border border-[#263543] bg-[#0B1420] p-6 space-y-4">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <h2 className="font-display text-lg font-medium flex items-center gap-2">
              <Beaker className="w-4 h-4 text-[#8BD8F7]" />
              <span>
                Phase V Controlled Benchmark (<code className="font-mono text-[#8BD8F7]">val_select</code>, 690 patches)
              </span>
            </h2>
            <span className="font-mono text-[11px] text-[#6F8398]">
              Source: experiments/phase5/robustness_matrix.json
            </span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-[#263543] text-[#A1B3C5] font-mono text-[10.5px] uppercase">
                  <th className="py-2.5 pr-4">Exp</th>
                  <th className="py-2.5 px-3">Architecture & Modalities</th>
                  <th className="py-2.5 px-3 text-right">Clear mIoU</th>
                  <th className="py-2.5 px-3 text-right">Macro F1</th>
                  <th className="py-2.5 px-3 text-right">OA</th>
                  <th className="py-2.5 px-3 text-right">60% Sim Cloud</th>
                  <th className="py-2.5 px-3 text-right">SAR-Only</th>
                  <th className="py-2.5 pl-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#263543]/60">
                {PHASE5_BENCHMARKS.map((row) => (
                  <tr key={row.id}>
                    <td className="py-3 pr-4 font-mono font-semibold text-[#8BD8F7]">{row.id}</td>
                    <td className="py-3 px-3">
                      <div className="font-medium text-[#EAF2F8]">{row.name}</div>
                      <div className="text-[11px] text-[#6F8398]">{row.modalities}</div>
                    </td>
                    <td className="py-3 px-3 text-right font-mono">{row.clearMiou}</td>
                    <td className="py-3 px-3 text-right font-mono">{row.macroF1}</td>
                    <td className="py-3 px-3 text-right font-mono">{row.oa}</td>
                    <td className="py-3 px-3 text-right font-mono">{row.cloud60}</td>
                    <td className="py-3 px-3 text-right font-mono">{row.sarOnly}</td>
                    <td className="py-3 pl-3">
                      {row.active ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-[#69D6A4]/15 text-[#69D6A4] font-mono text-[10px]">
                          <CheckCircle2 className="w-3 h-3" />
                          {row.status}
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-[#142331] text-[#A1B3C5] font-mono text-[10px]">
                          <Lock className="w-3 h-3" />
                          {row.status}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        {/* E5 Out-of-Fold Calibration */}
        <section className="rounded-2xl border border-[#263543] bg-[#0B1420] p-6 space-y-4">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <h2 className="font-display text-lg font-medium">
              E5 Post-Hoc Confidence Calibration (<code className="font-mono text-[#8BD8F7]">val_cal</code>, 296 patches, 5-fold OOF)
            </h2>
            <span className="font-mono text-[11px] text-[#6F8398]">
              Source: experiments/phase5/E5_calibration_e4.json
            </span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {E5_CALIBRATION.map((c) => (
              <div key={c.method} className="rounded-xl border border-[#263543] bg-[#05080E]/80 p-3.5">
                <div className="text-xs font-medium text-[#EAF2F8]">{c.method}</div>
                <div className="mt-2 font-mono text-sm text-[#8BD8F7]">NLL {c.nll}</div>
                <div className="font-mono text-[11px] text-[#A1B3C5]">OOF OA {c.oa}</div>
              </div>
            ))}
          </div>
        </section>

        {/* Scientific Limitations */}
        <section className="rounded-2xl border border-[#E6B86A]/35 bg-[#E6B86A]/8 p-5 space-y-2 text-xs">
          <div className="flex items-center gap-2 font-semibold text-[#E6B86A]">
            <ShieldAlert className="w-4 h-4" />
            <span>Dataset Split, Domain & Generalization Limitations</span>
          </div>
          <ul className="list-disc pl-5 space-y-1 text-[#A1B3C5] leading-relaxed">
            <li>
              <strong>Patch-disjoint, not geographically independent:</strong> All 3,156 train,
              986 validation, and 986 untouched test patches originate from the original DFC2020
              test partition.
            </li>
            <li>
              <strong>Simulated vs real clouds:</strong> The 60% cloud robustness row reflects
              reproducible synthetic cloud corruption, not independently verified real-cloud ground truth.
            </li>
            <li>
              <strong>SAR domain shift:</strong> DFC2020 Sentinel-1 imagery uses sigma-nought
              representation whereas live Planetary Computer SAR uses RTC gamma-nought; therefore E1–E4
              remain deployment-locked.
            </li>
            <li>
              <strong>Held-out test partition:</strong> The 986-patch test split remains sealed and untouched.
            </li>
          </ul>
        </section>
      </main>
    </div>
  );
}
