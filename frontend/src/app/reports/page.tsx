"use client";

import { Compass, Download, FileText, Link2, Printer, ShieldAlert, XCircle } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { SatQueryLogo } from "@/components/SatQueryLogo";
import { fetchAnalysisById } from "@/lib/api";
import { createReportShareLink, revokeReportShareLinks } from "@/lib/authApi";
import type { AnalysisHistoryItem, AnalysisRunResponse } from "@/types/geospatial";

export default function ReportsPage() {
  const [reports, setReports] = useState<AnalysisHistoryItem[]>([]);
  const [selected, setSelected] = useState<AnalysisRunResponse | null>(null);
  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [shareUrl, setShareUrl] = useState<string | null>(null);
  const [shareNote, setShareNote] = useState<string | null>(null);

  const loadDetail = async (analysisId: string) => {
    setLoadingDetail(true);
    try {
      const detail = await fetchAnalysisById(analysisId);
      setSelected(detail);
    } catch {
      setSelected(null);
    } finally {
      setLoadingDetail(false);
    }
  };

  useEffect(() => {
    let cancelled = false;
    const params = new URLSearchParams(window.location.search);
    const initialId = params.get("analysis");

    fetch("/api/v1/reports?limit=25", { credentials: "include" })
      .then((r) => (r.ok ? r.json() : { reports: [] }))
      .then((data) => {
        if (cancelled) return;
        const list: AnalysisHistoryItem[] = data.reports || [];
        setReports(list);
        const targetId = initialId || list[0]?.analysis_id;
        if (targetId) {
          void loadDetail(targetId);
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingList(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="min-h-screen bg-[#05080E] text-[#EAF2F8] font-sans print:bg-white print:text-black">
      <header className="h-14 border-b border-[#263543] bg-[#0B1420]/95 backdrop-blur-md px-5 sm:px-8 flex items-center justify-between sticky top-0 z-30 print:hidden">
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
            <Link href="/reports" className="px-3 py-1.5 rounded-lg bg-[#192B3B] text-[#EAF2F8] font-medium">
              Reports
            </Link>
            <Link href="/research" className="px-3 py-1.5 rounded-lg text-[#A1B3C5] hover:text-[#EAF2F8] hover:bg-[#192B3B]/60">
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

      <main className="mx-auto max-w-6xl px-5 sm:px-8 py-8 space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 border-b border-[#263543] pb-5 print:hidden">
          <div>
            <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-[#8BD8F7] mb-2">
              Reproducible Scientific Reports
            </p>
            <h1 className="font-display text-3xl sm:text-4xl font-medium tracking-[-0.03em]">
              Analytical Reports & Exports
            </h1>
            <p className="mt-1.5 text-sm text-[#A1B3C5]">
              Export persisted segmentation runs as CSV, GeoJSON, JSON, GeoTIFF, or print-ready PDF.
            </p>
          </div>
          {selected && (
            <button
              type="button"
              onClick={() => window.print()}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#EAF2F8] hover:bg-white text-[#05080E] text-xs font-semibold cursor-pointer shrink-0"
            >
              <Printer className="w-4 h-4" />
              <span>Print / Save PDF</span>
            </button>
          )}
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Left: Report selector list */}
          <aside className="lg:col-span-4 space-y-2.5 print:hidden">
            <h2 className="font-mono text-[11px] uppercase tracking-[0.14em] text-[#A1B3C5]">
              Completed Analyses ({reports.length})
            </h2>
            {loadingList ? (
              <div className="rounded-xl border border-[#263543] bg-[#0B1420] p-4 text-xs text-[#A1B3C5]">
                Loading reports…
              </div>
            ) : reports.length === 0 ? (
              <div className="rounded-xl border border-[#263543] bg-[#0B1420] p-4 text-xs text-[#A1B3C5]">
                No completed analyses yet.
              </div>
            ) : (
              <div className="space-y-2 max-h-[600px] overflow-y-auto pr-1">
                {reports.map((rep) => {
                  const active = selected?.analysis_id === rep.analysis_id;
                  return (
                    <button
                      key={rep.analysis_id}
                      type="button"
                      onClick={() => void loadDetail(rep.analysis_id)}
                      className={`w-full text-left rounded-xl border p-3 transition-colors cursor-pointer ${
                        active
                          ? "border-[#8BD8F7] bg-[#142331]"
                          : "border-[#263543] bg-[#0B1420] hover:border-[#8BD8F7]/40"
                      }`}
                    >
                      <div className="flex items-center justify-between font-mono text-[10.5px] text-[#8BD8F7]">
                        <span>{rep.acquisition_date.slice(0, 10)}</span>
                        <span>{rep.valid_area_km2.toFixed(2)} km²</span>
                      </div>
                      <div className="mt-1 text-xs font-medium text-[#EAF2F8] truncate">
                        {rep.dominant_class ?? "Land Cover"} (
                        {rep.dominant_class_pct !== null
                          ? `${rep.dominant_class_pct.toFixed(1)}%`
                          : "—"}
                        )
                      </div>
                      <div className="mt-0.5 font-mono text-[10px] text-[#6F8398] truncate">
                        {rep.scene_id}
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </aside>

          {/* Right: Printable report view */}
          <section className="lg:col-span-8 print:col-span-12">
            {loadingDetail ? (
              <div className="rounded-2xl border border-[#263543] bg-[#0B1420] p-8 text-xs text-[#A1B3C5]">
                Loading report details…
              </div>
            ) : !selected ? (
              <div className="rounded-2xl border border-[#263543] bg-[#0B1420] p-8 text-xs text-[#A1B3C5]">
                Select a completed analysis on the left to inspect and export its report.
              </div>
            ) : (
              <article className="rounded-2xl border border-[#263543] bg-[#0B1420] p-6 space-y-6 print:border-0 print:bg-white print:p-0">
                <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[#263543] pb-4 print:border-gray-300">
                  <div>
                    <div className="flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.14em] text-[#8BD8F7] print:text-sky-700">
                      <FileText className="w-3.5 h-3.5" />
                      <span>SatQuery AI Analytical Report</span>
                    </div>
                    <h2 className="mt-1 font-display text-lg sm:text-2xl font-medium break-all">
                      {selected.scene_id}
                    </h2>
                    <p className="mt-1 font-mono text-xs text-[#A1B3C5] print:text-gray-600">
                      ID: {selected.analysis_id} · Acquired {selected.acquisition_date} · CRS {selected.crs}
                    </p>
                  </div>

                  <div className="flex flex-wrap gap-2 print:hidden">
                    <a
                      href={`/api/v1/reports/${selected.analysis_id}/export?format=html`}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#263543] bg-[#05080E] hover:border-[#8BD8F7]/60 text-xs"
                    >
                      <Download className="w-3.5 h-3.5 text-[#8BD8F7]" />
                      <span>HTML</span>
                    </a>
                    <a
                      href={`/api/v1/reports/${selected.analysis_id}/export?format=csv`}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#263543] bg-[#05080E] hover:border-[#8BD8F7]/60 text-xs"
                    >
                      <Download className="w-3.5 h-3.5 text-[#69D6A4]" />
                      <span>CSV</span>
                    </a>
                    <a
                      href={`/api/v1/reports/${selected.analysis_id}/export?format=geojson`}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#263543] bg-[#05080E] hover:border-[#8BD8F7]/60 text-xs"
                    >
                      <Download className="w-3.5 h-3.5 text-[#8BD8F7]" />
                      <span>GeoJSON</span>
                    </a>
                    <a
                      href={`/api/v1/reports/${selected.analysis_id}/export?format=json`}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#263543] bg-[#05080E] hover:border-[#8BD8F7]/60 text-xs"
                    >
                      <Download className="w-3.5 h-3.5 text-[#A1B3C5]" />
                      <span>JSON</span>
                    </a>
                    <a
                      href={selected.geotiff_download_url}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#192B3B] hover:bg-[#22394e] text-xs font-medium"
                    >
                      <Download className="w-3.5 h-3.5 text-[#8BD8F7]" />
                      <span>GeoTIFF</span>
                    </a>
                    <button
                      type="button"
                      onClick={async () => {
                        setShareNote(null);
                        try {
                          const res = await createReportShareLink(selected.analysis_id);
                          setShareUrl(res.share_url);
                          setShareNote(`Share link created (expires ${res.expires_at.slice(0, 10)})`);
                        } catch (e) {
                          setShareNote(e instanceof Error ? e.message : "Sign in to create share links.");
                        }
                      }}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#263543] bg-[#05080E] hover:border-[#8BD8F7]/60 text-xs cursor-pointer"
                    >
                      <Link2 className="w-3.5 h-3.5 text-[#69D6A4]" />
                      <span>Share</span>
                    </button>
                    {shareUrl && (
                      <button
                        type="button"
                        onClick={async () => {
                          try {
                            await revokeReportShareLinks(selected.analysis_id);
                            setShareUrl(null);
                            setShareNote("All active share links revoked.");
                          } catch (e) {
                            setShareNote(e instanceof Error ? e.message : "Failed to revoke links.");
                          }
                        }}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#E6B86A]/40 bg-[#05080E] text-xs text-[#E6B86A] cursor-pointer"
                      >
                        <XCircle className="w-3.5 h-3.5" />
                        <span>Revoke</span>
                      </button>
                    )}
                  </div>
                </div>

                {(shareUrl || shareNote) && (
                  <div className="rounded-xl border border-[#263543] bg-[#05080E]/80 px-3.5 py-2.5 text-xs flex flex-wrap items-center justify-between gap-2 print:hidden">
                    <span className="text-[#A1B3C5]">{shareNote}</span>
                    {shareUrl && (
                      <a
                        href={shareUrl}
                        target="_blank"
                        rel="noreferrer"
                        className="font-mono text-[11px] text-[#8BD8F7] hover:underline break-all"
                      >
                        {shareUrl}
                      </a>
                    )}
                  </div>
                )}

                {/* Provenance Metadata Grid */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                  <div className="rounded-xl bg-[#05080E]/80 border border-[#263543] p-3 print:bg-gray-50 print:border-gray-300">
                    <div className="font-mono text-[10px] text-[#6F8398] uppercase">Valid Area</div>
                    <div className="mt-1 font-mono text-sm font-semibold">
                      {selected.valid_area_km2.toFixed(2)} km²
                    </div>
                  </div>
                  <div className="rounded-xl bg-[#05080E]/80 border border-[#263543] p-3 print:bg-gray-50 print:border-gray-300">
                    <div className="font-mono text-[10px] text-[#6F8398] uppercase">Resolution</div>
                    <div className="mt-1 font-mono text-sm font-semibold">
                      {selected.pixel_resolution_m} m
                    </div>
                  </div>
                  <div className="rounded-xl bg-[#05080E]/80 border border-[#263543] p-3 print:bg-gray-50 print:border-gray-300">
                    <div className="font-mono text-[10px] text-[#6F8398] uppercase">Model</div>
                    <div className="mt-1 font-mono text-xs font-semibold truncate">
                      {selected.model_run_name}
                    </div>
                  </div>
                  <div className="rounded-xl bg-[#05080E]/80 border border-[#263543] p-3 print:bg-gray-50 print:border-gray-300">
                    <div className="font-mono text-[10px] text-[#6F8398] uppercase">Checkpoint SHA</div>
                    <div className="mt-1 font-mono text-xs font-semibold">
                      {selected.checkpoint_sha256?.slice(0, 12) ?? "locked"}…
                    </div>
                  </div>
                </div>

                {/* Class Statistics Table */}
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs border-collapse">
                    <thead>
                      <tr className="border-b border-[#263543] text-[#A1B3C5] font-mono text-[10.5px] uppercase print:border-gray-300 print:text-gray-700">
                        <th className="py-2 pr-4">Land-Cover Class</th>
                        <th className="py-2 px-4 text-right">Area (km²)</th>
                        <th className="py-2 pl-4 text-right">Valid Share (%)</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#263543]/60 print:divide-gray-200">
                      {selected.class_statistics.map((cls) => (
                        <tr key={cls.class_id}>
                          <td className="py-2 pr-4 flex items-center gap-2 font-medium">
                            <span
                              className="w-2.5 h-2.5 rounded-sm shrink-0"
                              style={{ backgroundColor: cls.color_hex }}
                            />
                            <span>{cls.class_name}</span>
                          </td>
                          <td className="py-2 px-4 text-right font-mono">
                            {cls.area_km2.toFixed(4)}
                          </td>
                          <td className="py-2 pl-4 text-right font-mono">
                            {cls.percentage_valid.toFixed(2)}%
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {/* Scientific Limitations */}
                <div className="rounded-xl border border-[#E6B86A]/35 bg-[#E6B86A]/8 p-4 text-xs text-[#EAF2F8] space-y-1 print:border-amber-400 print:bg-amber-50 print:text-black">
                  <div className="flex items-center gap-2 font-semibold text-[#E6B86A] print:text-amber-800">
                    <ShieldAlert className="w-4 h-4" />
                    <span>Scientific Provenance & Limitations</span>
                  </div>
                  <p className="text-[#A1B3C5] leading-relaxed print:text-gray-700">
                    {selected.prediction_disclaimer}
                  </p>
                  <p className="text-[11px] text-[#6F8398] pt-1 print:text-gray-600">
                    Access control: Reports created under an authenticated account are restricted to
                    that account; public/anonymous demonstrations remain accessible without sign-in.
                    Public share links are not enabled.
                  </p>
                </div>
              </article>
            )}
          </section>
        </div>
      </main>
    </div>
  );
}
