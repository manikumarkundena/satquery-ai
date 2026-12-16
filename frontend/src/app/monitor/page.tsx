"use client";

import { Activity, Bookmark, CalendarClock, Compass, Layers, Radio, RefreshCw, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { SatQueryLogo } from "@/components/SatQueryLogo";
import { searchScenes } from "@/lib/api";
import { trackOrbitEvent } from "@/lib/analytics";
import { fetchSavedRegions, recordRegionMonitorCheck, toggleRegionMonitoring, type SavedRegion } from "@/lib/authApi";

interface TimelineEvent {
  id: string;
  kind: string;
  sensor: string;
  scene_id: string;
  acquisition_date: string;
  valid_area_km2: number;
  summary: string;
}

export default function MonitorPage() {
  const [timeline, setTimeline] = useState<TimelineEvent[]>([]);
  const [note, setNote] = useState<string>("");
  const [regions, setRegions] = useState<SavedRegion[]>([]);
  const [loading, setLoading] = useState(true);
  const [regionChecks, setRegionChecks] = useState<Record<string, string>>({});
  const [checkingId, setCheckingId] = useState<string | null>(null);

  const handleManualCheck = async (reg: SavedRegion) => {
    setCheckingId(reg.region_id);
    trackOrbitEvent("monitor_used", { mode: "manual_check" });
    try {
      const end = new Date().toISOString().slice(0, 10);
      const startDate = new Date();
      startDate.setUTCDate(startDate.getUTCDate() - 45);
      const res = await searchScenes({
        aoi: reg.aoi,
        start_date: startDate.toISOString().slice(0, 10),
        end_date: end,
        max_cloud_cover: 35,
        collection: "sentinel-2-l1c",
        limit: 5,
      });
      if (res.scenes.length === 0) {
        setRegionChecks((p) => ({
          ...p,
          [reg.region_id]: "No Sentinel-2 L1C scenes ≤35% cloud in last 45 days.",
        }));
      } else {
        const latest = res.scenes[0];
        const cloudTxt = latest.cloud_cover !== null ? `${latest.cloud_cover.toFixed(1)}%` : "n/a";
        let dedupTxt = "";
        try {
          const rec = await recordRegionMonitorCheck(reg.region_id, latest.scene_id);
          setRegions((prev) =>
            prev.map((r) => (r.region_id === reg.region_id ? rec : r))
          );
          dedupTxt = rec.is_new_observation ? " · NEW" : " · unchanged";
        } catch {
          // Ignore if anonymous
        }
        setRegionChecks((p) => ({
          ...p,
          [reg.region_id]: `Latest: ${latest.acquisition_date.slice(0, 10)} (${cloudTxt} cloud${dedupTxt})`,
        }));
      }
    } catch {
      setRegionChecks((p) => ({
        ...p,
        [reg.region_id]: "STAC availability check failed — retry in Explorer.",
      }));
    } finally {
      setCheckingId(null);
    }
  };

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      fetch("/api/v1/monitor/timeline", { credentials: "include" }).then((r) =>
        r.ok ? r.json() : { timeline: [], note: "" }
      ),
      fetchSavedRegions().catch(() => ({ regions: [] })),
    ])
      .then(([tl, reg]) => {
        if (cancelled) return;
        setTimeline(tl.timeline || []);
        setNote(tl.note || "");
        setRegions(reg.regions || []);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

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
            <Link href="/monitor" className="px-3 py-1.5 rounded-lg bg-[#192B3B] text-[#EAF2F8] font-medium">
              Monitor
            </Link>
            <Link href="/reports" className="px-3 py-1.5 rounded-lg text-[#A1B3C5] hover:text-[#EAF2F8] hover:bg-[#192B3B]/60">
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

      <main className="mx-auto max-w-6xl px-5 sm:px-8 py-8 space-y-8">
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 border-b border-[#263543] pb-6">
          <div>
            <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-[#8BD8F7] mb-2">
              Observation Monitor
            </p>
            <h1 className="font-display text-3xl sm:text-4xl font-medium tracking-[-0.03em]">
              Multi-Date Satellite Timelines
            </h1>
            <p className="mt-1.5 text-sm text-[#A1B3C5] max-w-2xl">
              Track real completed Sentinel-1 and Sentinel-2 analyses across saved
              geographical regions and jump directly into temporal comparison.
            </p>
          </div>
          <Link
            href="/reports"
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg border border-[#263543] bg-[#0B1420] hover:border-[#8BD8F7]/60 text-xs font-medium shrink-0"
          >
            <Layers className="w-3.5 h-3.5 text-[#8BD8F7]" />
            <span>View Printable Reports</span>
          </Link>
        </div>

        {note && (
          <div className="rounded-xl border border-[#263543] bg-[#0B1420]/80 px-4 py-3 text-xs text-[#A1B3C5] flex items-center gap-2.5">
            <Activity className="w-4 h-4 text-[#8BD8F7] shrink-0" />
            <span>{note}</span>
          </div>
        )}

        {/* Monitoring Capability Matrix */}
        <section className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          <div className="rounded-xl border border-[#263543] bg-[#0B1420] p-3.5">
            <div className="font-mono text-[10px] uppercase text-[#69D6A4]">Available Now</div>
            <div className="mt-1 font-medium text-[#EAF2F8]">Saved Regions &amp; Historical Browsing</div>
            <p className="mt-1 text-[#A1B3C5]">Inspect persisted analyses and reopen saved areas.</p>
          </div>
          <div className="rounded-xl border border-[#263543] bg-[#0B1420] p-3.5">
            <div className="font-mono text-[10px] uppercase text-[#8BD8F7]">Manual Monitoring</div>
            <div className="mt-1 font-medium text-[#EAF2F8]">On-Demand STAC Availability Check</div>
            <p className="mt-1 text-[#A1B3C5]">Query live Sentinel-2 L1C availability for any saved region.</p>
          </div>
          <div className="rounded-xl border border-[#E6B86A]/35 bg-[#E6B86A]/8 p-3.5">
            <div className="font-mono text-[10px] uppercase text-[#E6B86A] flex items-center gap-1">
              <ShieldAlert className="w-3 h-3" />
              <span>Not Enabled</span>
            </div>
            <div className="mt-1 font-medium text-[#EAF2F8]">Scheduled / Automated Alerts</div>
            <p className="mt-1 text-[#A1B3C5]">Background cron monitoring &amp; push alerts are not enabled in this release.</p>
          </div>
        </section>

        {/* Saved Regions Quick Monitor */}
        {regions.length > 0 && (
          <section className="space-y-3">
            <h2 className="font-display text-lg font-medium flex items-center gap-2">
              <Bookmark className="w-4 h-4 text-[#8BD8F7]" />
              <span>Monitored Saved Regions</span>
            </h2>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {regions.map((reg) => (
                <div
                  key={reg.region_id}
                  className="rounded-2xl border border-[#263543] bg-[#0B1420] p-4 flex flex-col justify-between gap-3"
                >
                  <div>
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#8BD8F7]">
                        {reg.objective}
                      </span>
                      <span className="font-mono text-[11px] text-[#A1B3C5]">
                        {reg.area_km2.toFixed(2)} km²
                      </span>
                    </div>
                    <h3 className="mt-1 font-display text-base font-medium">
                      {reg.name}
                    </h3>
                  </div>
                  {regionChecks[reg.region_id] && (
                    <div className="text-[11px] font-mono text-[#69D6A4] bg-[#05080E]/80 rounded-lg px-2.5 py-1.5 border border-[#263543]">
                      {regionChecks[reg.region_id]}
                    </div>
                  )}
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={async () => {
                        try {
                          const updated = await toggleRegionMonitoring(reg.region_id);
                          setRegions((prev) =>
                            prev.map((r) => (r.region_id === reg.region_id ? updated : r))
                          );
                        } catch {
                          // Ignore
                        }
                      }}
                      className="inline-flex items-center justify-center py-2 px-2.5 rounded-lg border border-[#263543] hover:border-[#8BD8F7]/60 text-[11px] text-[#A1B3C5] hover:text-[#EAF2F8] cursor-pointer"
                    >
                      {reg.monitoring_paused ? "Resume" : "Pause"}
                    </button>
                    <button
                      type="button"
                      disabled={checkingId === reg.region_id || Boolean(reg.monitoring_paused)}
                      onClick={() => void handleManualCheck(reg)}
                      className="inline-flex items-center justify-center gap-1.5 py-2 px-3 rounded-lg border border-[#263543] hover:border-[#8BD8F7]/60 text-xs text-[#A1B3C5] hover:text-[#EAF2F8] cursor-pointer disabled:opacity-50"
                    >
                      <RefreshCw className={`w-3.5 h-3.5 ${checkingId === reg.region_id ? "animate-spin" : ""}`} />
                      <span>Check</span>
                    </button>
                    <Link
                      href={`/workspace?region=${reg.region_id}`}
                      className="flex-1 inline-flex items-center justify-center gap-1.5 py-2 px-3 rounded-lg bg-[#192B3B] hover:bg-[#22394e] text-xs font-medium text-[#EAF2F8]"
                    >
                      <span>Open / Compare</span>
                    </Link>
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}

        {/* Chronological Real Observation Timeline */}
        <section className="space-y-4">
          <h2 className="font-display text-lg font-medium flex items-center gap-2">
            <CalendarClock className="w-4 h-4 text-[#69D6A4]" />
            <span>Persisted Observation Timeline ({timeline.length})</span>
          </h2>

          {loading ? (
            <div className="rounded-2xl border border-[#263543] bg-[#0B1420] p-6 text-xs text-[#A1B3C5]">
              Loading observation timeline…
            </div>
          ) : timeline.length === 0 ? (
            <div className="rounded-2xl border border-[#263543] bg-[#0B1420] p-6 text-xs text-[#A1B3C5]">
              No persisted observations recorded yet. Run an analysis in Explorer to begin tracking.
            </div>
          ) : (
            <div className="space-y-2.5">
              {timeline.map((ev) => (
                <div
                  key={`${ev.kind}-${ev.id}`}
                  className="rounded-xl border border-[#263543] bg-[#0B1420] px-4 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                >
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-[#142331] text-[#8BD8F7] font-mono text-[10px]">
                        {ev.sensor.includes("Sentinel-1") ? (
                          <Radio className="w-3 h-3 text-[#69D6A4]" />
                        ) : (
                          <Layers className="w-3 h-3 text-[#8BD8F7]" />
                        )}
                        {ev.sensor}
                      </span>
                      <span className="font-mono text-[11px] text-[#EAF2F8]">
                        {ev.acquisition_date.slice(0, 10)}
                      </span>
                      <span className="font-mono text-[10.5px] text-[#6F8398]">
                        {ev.kind}
                      </span>
                    </div>
                    <div className="text-sm font-medium text-[#EAF2F8] truncate">
                      {ev.summary}
                    </div>
                    <div className="font-mono text-[10.5px] text-[#6F8398] truncate">
                      {ev.scene_id} · {ev.valid_area_km2.toFixed(2)} km² valid
                    </div>
                  </div>
                  {ev.kind === "segmentation" && (
                    <div className="flex items-center gap-2 shrink-0">
                      <Link
                        href={`/reports?analysis=${ev.id}`}
                        className="px-3 py-1.5 rounded-lg border border-[#263543] hover:border-[#8BD8F7]/60 text-xs text-[#A1B3C5] hover:text-[#EAF2F8]"
                      >
                        Report
                      </Link>
                      <Link
                        href={`/workspace?analysis=${ev.id}`}
                        className="px-3 py-1.5 rounded-lg bg-[#192B3B] hover:bg-[#22394e] text-xs font-medium text-[#EAF2F8]"
                      >
                        Open in Explorer
                      </Link>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
