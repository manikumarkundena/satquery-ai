"use client";

import { ArrowUpRight, CheckCircle2, Database } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { PERSISTED_EXAMPLE_QUERIES } from "@/data/showcase";

export function AskPlanetSessionV2() {
  const [selectedId, setSelectedId] = useState(PERSISTED_EXAMPLE_QUERIES[0].id);
  const [traceStep, setTraceStep] = useState(2);
  const [showEvidence, setShowEvidence] = useState(false);

  const current =
    PERSISTED_EXAMPLE_QUERIES.find((q) => q.id === selectedId) ??
    PERSISTED_EXAMPLE_QUERIES[0];

  useEffect(() => {
    if (
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    ) {
      setTraceStep(current.toolTrace.length);
      return;
    }
    setTraceStep(1);
    const timer = window.setTimeout(
      () => setTraceStep(current.toolTrace.length),
      240
    );
    return () => window.clearTimeout(timer);
  }, [selectedId, current.toolTrace.length]);

  return (
    <section
      id="capabilities"
      className="relative z-10 scroll-mt-16 py-20 sm:py-26 px-5 sm:px-8 lg:px-12 border-t border-[#E9F0F6]/8"
    >
      <div className="mx-auto max-w-[1440px]">
        {/* Reversed Asymmetric Observation Desk: Editorial Pull-Quote Left (5 cols) + Large Imagery Right (7 cols) */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-12 items-start">
          {/* Left Editorial Interrogation Column */}
          <div className="lg:col-span-5 space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-mono text-[11px] uppercase tracking-[0.26em] text-[#79CFE5]">
                04 / Ask a Question. Explore the Answer.
              </p>
              <span className="inline-flex items-center gap-1.5 font-mono text-[10px] text-[#38B89A]">
                <Database className="w-3 h-3" />
                Real Example · Grounded Data
              </span>
            </div>

            {/* Active Query rendered as monumental editorial pull-quote */}
            <h2 className="font-display text-3xl sm:text-4xl lg:text-[46px] font-medium tracking-[-0.035em] leading-[1.04] text-[#E9F0F6]">
              “{current.prompt}”
            </h2>

            {/* Compact Query Selector Pills */}
            <div
              className="flex flex-wrap gap-1.5"
              role="tablist"
              aria-label="Select persisted natural language satellite query"
            >
              {PERSISTED_EXAMPLE_QUERIES.map((item, idx) => {
                const active = item.id === current.id;
                const shortLabels = [
                  "Built-up %",
                  "Water Bodies",
                  "NDVI Vegetation",
                  "Temporal Change",
                  "Optical + SAR",
                ];
                return (
                  <button
                    key={item.id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    aria-label={`“${item.prompt}”`}
                    onClick={() => setSelectedId(item.id)}
                    className={`px-3 py-1.5 rounded-full text-xs transition-all cursor-pointer border ${
                      active
                        ? "bg-[#E9F0F6] text-[#030609] border-[#E9F0F6] font-semibold"
                        : "bg-transparent text-[#9EB0C2] border-[#E9F0F6]/14 hover:border-[#79CFE5]/55 hover:text-[#E9F0F6]"
                    }`}
                  >
                    <span className="font-mono text-[10px] mr-1.5 opacity-70">
                      0{idx + 1}
                    </span>
                    {shortLabels[idx]}
                  </button>
                );
              })}
            </div>

            {/* Typographic Quantitative Strip */}
            <div className="grid grid-cols-3 gap-4 py-5 border-y border-[#E9F0F6]/12">
              {current.metrics.map((m) => (
                <div key={m.label}>
                  <div className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-[#667A8E]">
                    {m.label}
                  </div>
                  <div className="mt-1 font-display text-2xl sm:text-[26px] font-medium tracking-[-0.02em] text-[#E9F0F6]">
                    {m.value}
                  </div>
                  {m.unit && (
                    <div className="font-mono text-[10px] text-[#79CFE5]">
                      {m.unit}
                    </div>
                  )}
                </div>
              ))}
            </div>

            {/* Grounded Narrative Answer */}
            <p className="text-[15px] leading-[1.68] text-[#E9F0F6]/90">
              {current.answer}
            </p>

            {/* Expandable Evidence & Tool Trace */}
            <div>
              <button
                type="button"
                onClick={() => setShowEvidence((v) => !v)}
                className="inline-flex items-center gap-2 font-mono text-[11px] text-[#79CFE5] hover:text-[#E9F0F6] transition-colors cursor-pointer"
                aria-expanded={showEvidence}
              >
                <span>
                  {showEvidence ? "Hide" : "Show"} evidence & tool trace
                </span>
                <span>{showEvidence ? "−" : "+"}</span>
              </button>

              {showEvidence && (
                <div className="mt-3 space-y-2.5 pl-3.5 border-l border-[#79CFE5]/35">
                  {current.toolTrace.map((t, idx) => {
                    const visible = idx < traceStep;
                    return (
                      <div
                        key={t.tool}
                        className={`transition-all duration-300 ${
                          visible
                            ? "opacity-100 translate-x-0"
                            : "opacity-30 translate-x-1"
                        }`}
                      >
                        <div className="flex items-center gap-2 font-mono text-xs">
                          <CheckCircle2 className="w-3.5 h-3.5 text-[#38B89A] shrink-0" />
                          <span className="text-[#E9F0F6]">{t.tool}</span>
                          <span className="text-[#38B89A]">[{t.status}]</span>
                        </div>
                        <p className="mt-0.5 pl-5.5 font-mono text-[10.5px] text-[#9EB0C2]">
                          {t.detail}
                        </p>
                      </div>
                    );
                  })}
                  <p className="pt-1 font-mono text-[10px] leading-relaxed text-[#667A8E]">
                    Provenance: {current.caveat}
                  </p>
                </div>
              )}
            </div>

            <div className="pt-2 flex flex-wrap items-center justify-between gap-4">
              <Link
                href="/workspace"
                className="inline-flex items-center gap-2 text-sm font-medium text-[#79CFE5] hover:text-[#E9F0F6] transition-colors"
              >
                <span>Run live queries in workspace</span>
                <ArrowUpRight className="w-4 h-4" />
              </Link>
            </div>
          </div>

          {/* Right Large Spatial Observation Canvas */}
          <div className="lg:col-span-7 space-y-3">
            <div className="relative rounded-2xl overflow-hidden border border-[#79CFE5]/24 bg-[#04080E] shadow-[0_32px_90px_rgba(0,0,0,0.68)]">
              <div className="relative">
                <img
                  key={current.id}
                  src={current.overlayImage}
                  alt={current.overlayCaption}
                  className="w-full aspect-[568/378] object-cover transition-opacity duration-500"
                />

                {/* Corner targeting reticles strictly over satellite imagery */}
                <div
                  className="absolute inset-4 pointer-events-none"
                  aria-hidden="true"
                >
                  <div className="absolute top-0 left-0 w-4 h-4 border-t border-l border-[#79CFE5]/80" />
                  <div className="absolute top-0 right-0 w-4 h-4 border-t border-r border-[#79CFE5]/80" />
                  <div className="absolute bottom-0 left-0 w-4 h-4 border-b border-l border-[#79CFE5]/80" />
                  <div className="absolute bottom-0 right-0 w-4 h-4 border-b border-r border-[#79CFE5]/80" />
                </div>

                <div className="absolute top-6 left-6 px-3 py-1 rounded-full bg-[#030609]/84 backdrop-blur-md border border-[#E9F0F6]/16 font-mono text-[10.5px] text-[#E9F0F6]">
                  {current.region}
                </div>
                <div className="absolute top-6 right-6 px-3 py-1 rounded-full bg-[#030609]/84 backdrop-blur-md border border-[#38B89A]/40 font-mono text-[10.5px] text-[#38B89A]">
                  {current.recordId}
                </div>
              </div>

              <div className="px-5 py-3.5 border-t border-[#E9F0F6]/10 bg-[#050A11]/95 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-[#9EB0C2]">
                <span>{current.overlayCaption}</span>
                <span className="text-[#79CFE5]">10 m UTM analysis grid</span>
              </div>
            </div>

            <p className="font-mono text-[10.5px] leading-relaxed text-[#667A8E]">
              Provenance: {current.caveat}
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}
