"use client";

import { ArrowUpRight, CheckCircle2, Database, Terminal } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { PERSISTED_EXAMPLE_QUERIES } from "@/data/showcase";

export function AskPlanetDemo() {
  const [selectedId, setSelectedId] = useState(PERSISTED_EXAMPLE_QUERIES[0].id);
  const current =
    PERSISTED_EXAMPLE_QUERIES.find((q) => q.id === selectedId) ??
    PERSISTED_EXAMPLE_QUERIES[0];

  return (
    <section
      id="capabilities"
      className="relative scroll-mt-16 py-24 sm:py-32 px-5 sm:px-8 lg:px-12 border-t border-[#79CFE5]/10 bg-[#030609]"
    >
      <div className="mx-auto max-w-[1320px]">
        <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-6 mb-12">
          <div className="max-w-2xl">
            <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-[#79CFE5] mb-3">
              04 / Ask the Planet
            </p>
            <h2 className="font-display text-3xl sm:text-4xl lg:text-[44px] font-medium tracking-[-0.025em] leading-[1.08] text-[#E9F0F6]">
              Natural language, grounded in
              <br />
              deterministic remote sensing.
            </h2>
          </div>

          <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full border border-[#79CFE5]/25 bg-[#0C1520]/80 font-mono text-[11px] text-[#9EB0C2] self-start lg:self-end">
            <Database className="w-3.5 h-3.5 text-[#38B89A]" />
            <span>Persisted Example Analyses · Real DB Records</span>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-stretch">
          {/* Left: Selectable example queries */}
          <div className="lg:col-span-4 flex flex-col gap-2.5">
            <div className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-[#667A8E] mb-1">
              Select a Persisted Query
            </div>
            {PERSISTED_EXAMPLE_QUERIES.map((item) => {
              const active = item.id === current.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setSelectedId(item.id)}
                  className={`text-left p-4 rounded-xl border transition-all cursor-pointer ${
                    active
                      ? "bg-[#0C1520] border-[#79CFE5]/70 text-[#E9F0F6]"
                      : "bg-[#070E16]/75 border-[#E9F0F6]/8 text-[#9EB0C2] hover:border-[#79CFE5]/30 hover:text-[#E9F0F6]"
                  }`}
                >
                  <div className="text-[14px] font-medium leading-snug">
                    “{item.prompt}”
                  </div>
                  <div className="mt-2 flex items-center justify-between font-mono text-[10px] text-[#667A8E]">
                    <span>{item.region}</span>
                    <span className={active ? "text-[#79CFE5]" : ""}>
                      {item.recordId}
                    </span>
                  </div>
                </button>
              );
            })}

            <div className="mt-auto pt-4">
              <Link
                href="/workspace"
                className="w-full inline-flex items-center justify-center gap-2 px-4 py-3 rounded-xl border border-[#79CFE5]/45 bg-[#0C1520] hover:bg-[#79CFE5]/15 text-sm font-medium text-[#E9F0F6] transition-colors"
              >
                <span>Run Live Queries in Workspace</span>
                <ArrowUpRight className="w-4 h-4 text-[#79CFE5]" />
              </Link>
            </div>
          </div>

          {/* Right: Structured evidence-grounded intelligence output */}
          <div className="lg:col-span-8 rounded-xl border border-[#79CFE5]/18 bg-[#0C1520]/75 overflow-hidden flex flex-col">
            {/* Terminal / Provenance header */}
            <div className="px-5 py-3.5 border-b border-[#E9F0F6]/10 bg-[#070E16]/90 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-mono text-[11px] text-[#79CFE5]">
                <Terminal className="w-3.5 h-3.5" />
                <span>{current.mode}</span>
              </div>
              <span className="font-mono text-[11px] text-[#667A8E]">
                record: {current.recordId}
              </span>
            </div>

            <div className="p-5 sm:p-6 grid grid-cols-1 md:grid-cols-12 gap-6 flex-1">
              {/* Analytical text + tool trace */}
              <div className="md:col-span-7 flex flex-col justify-between space-y-5">
                <div className="space-y-3">
                  <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#667A8E]">
                    Grounded Response
                  </div>
                  <p className="text-[14.5px] leading-relaxed text-[#E9F0F6]">
                    {current.answer}
                  </p>
                </div>

                {/* Metrics row */}
                <div className="grid grid-cols-3 gap-2.5">
                  {current.metrics.map((m) => (
                    <div
                      key={m.label}
                      className="rounded-lg border border-[#E9F0F6]/10 bg-[#030609]/70 p-3"
                    >
                      <div className="font-mono text-[9.5px] uppercase tracking-[0.08em] text-[#667A8E]">
                        {m.label}
                      </div>
                      <div className="mt-1 font-display text-lg font-medium text-[#E9F0F6]">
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

                {/* Deterministic Tool Execution Trace */}
                <div className="space-y-2">
                  <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#667A8E]">
                    Tool Execution Trace
                  </div>
                  <div className="space-y-1.5">
                    {current.toolTrace.map((t) => (
                      <div
                        key={t.tool}
                        className="flex items-start gap-2.5 px-3 py-2 rounded-lg bg-[#030609]/75 border border-[#E9F0F6]/8 font-mono text-[11px]"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5 text-[#38B89A] shrink-0 mt-0.5" />
                        <div className="min-w-0">
                          <span className="text-[#E9F0F6]">{t.tool}</span>
                          <span className="text-[#38B89A] ml-2">
                            [{t.status}]
                          </span>
                          <div className="text-[#9EB0C2] text-[10.5px] mt-0.5">
                            {t.detail}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>

              {/* Visual raster artifact */}
              <div className="md:col-span-5 flex flex-col justify-between gap-4">
                <div className="rounded-lg overflow-hidden border border-[#E9F0F6]/12 bg-[#030609]">
                  <img
                    src={current.overlayImage}
                    alt={current.overlayCaption}
                    className="w-full aspect-[568/378] object-cover"
                  />
                  <div className="px-3 py-2 border-t border-[#E9F0F6]/10 font-mono text-[10px] text-[#9EB0C2]">
                    {current.overlayCaption}
                  </div>
                </div>

                <div className="rounded-lg border border-[#E9F0F6]/10 bg-[#030609]/65 p-3.5 text-xs leading-relaxed text-[#9EB0C2]">
                  <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-[#79CFE5] block mb-1">
                    Scientific Disclosure
                  </span>
                  {current.caveat}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
