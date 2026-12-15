"use client";

import {
  Activity,
  ArrowUpRight,
  Bookmark,
  Compass,
  LogOut,
  MapPin,
  Settings,
  Trash2,
  User,
} from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { SatQueryLogo } from "@/components/SatQueryLogo";
import { formatArea } from "@/lib/aoi";
import { fetchAnalysisHistory } from "@/lib/api";
import {
  deleteMyAccount,
  deleteSavedRegion,
  fetchCurrentUser,
  fetchSavedRegions,
  logoutAccount,
  updateAccountPreferences,
  type AuthUser,
  type SavedRegion,
} from "@/lib/authApi";
import type { AnalysisHistoryItem } from "@/types/geospatial";

export default function DashboardPage() {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [regions, setRegions] = useState<SavedRegion[]>([]);
  const [history, setHistory] = useState<AnalysisHistoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [displayName, setDisplayName] = useState("");
  const [deletePw, setDeletePw] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  async function loadAll() {
    setLoading(true);
    try {
      const [me, hist] = await Promise.all([
        fetchCurrentUser().catch((): AuthUser => ({ authenticated: false })),
        fetchAnalysisHistory(12).catch(() => []),
      ]);
      setUser(me);
      setHistory(hist);
      if (me.authenticated) {
        setDisplayName(me.display_name || "");
        const regResp = await fetchSavedRegions().catch(() => ({ regions: [] }));
        setRegions(regResp.regions);
      } else {
        setRegions([]);
      }
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadAll();
  }, []);

  async function handleSaveProfile() {
    setStatusMsg(null);
    try {
      const updated = await updateAccountPreferences({ display_name: displayName });
      setUser(updated);
      setStatusMsg("Profile updated.");
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Update failed.");
    }
  }

  async function handleDeleteRegion(id: string) {
    try {
      await deleteSavedRegion(id);
      setRegions((prev) => prev.filter((r) => r.region_id !== id));
    } catch {
      // Ignore
    }
  }

  async function handleDeleteAccount() {
    if (!deletePw) return;
    try {
      await deleteMyAccount(deletePw);
      setUser({ authenticated: false });
      setRegions([]);
      setDeletePw("");
      setStatusMsg("Account permanently deleted.");
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Deletion failed.");
    }
  }

  return (
    <div className="min-h-screen bg-[#05080E] text-[#EAF2F8]">
      <header className="h-14 border-b border-[#263543] bg-[#0B1420]/90 backdrop-blur-md px-5 sm:px-8 flex items-center justify-between">
        <div className="flex items-center gap-4">
          <Link href="/" className="inline-flex items-center gap-2">
            <SatQueryLogo size={24} showWordmark />
          </Link>
          <nav className="hidden sm:flex items-center gap-1 text-xs">
            <Link
              href="/workspace"
              className="px-3 py-1.5 rounded-lg text-[#A1B3C5] hover:text-[#EAF2F8] hover:bg-[#192B3B]/60"
            >
              Explorer
            </Link>
            <Link
              href="/workspace?mode=studio"
              className="px-3 py-1.5 rounded-lg text-[#A1B3C5] hover:text-[#EAF2F8] hover:bg-[#192B3B]/60"
            >
              Studio
            </Link>
            <Link
              href="/dashboard"
              className="px-3 py-1.5 rounded-lg bg-[#192B3B] text-[#EAF2F8] font-medium"
            >
              Dashboard
            </Link>
            <Link
              href="/monitor"
              className="px-3 py-1.5 rounded-lg text-[#A1B3C5] hover:text-[#EAF2F8] hover:bg-[#192B3B]/60"
            >
              Monitor
            </Link>
            <Link
              href="/reports"
              className="px-3 py-1.5 rounded-lg text-[#A1B3C5] hover:text-[#EAF2F8] hover:bg-[#192B3B]/60"
            >
              Reports
            </Link>
          </nav>
        </div>

        <div className="flex items-center gap-2">
          {user?.authenticated ? (
            <button
              type="button"
              onClick={async () => {
                await logoutAccount();
                setUser({ authenticated: false });
                setRegions([]);
              }}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#263543] bg-[#05080E] hover:border-[#8BD8F7]/60 text-xs text-[#A1B3C5] hover:text-[#EAF2F8] cursor-pointer"
            >
              <LogOut className="w-3.5 h-3.5" />
              <span>Sign out</span>
            </button>
          ) : (
            <Link
              href="/auth"
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-[#EAF2F8] hover:bg-white text-[#05080E] text-xs font-semibold"
            >
              <User className="w-3.5 h-3.5" />
              <span>Sign in</span>
            </Link>
          )}
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-5 sm:px-8 py-8 space-y-8">
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 border-b border-[#263543] pb-6">
          <div>
            <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-[#8BD8F7] mb-2">
              Personal Workspace
            </p>
            <h1 className="font-display text-3xl sm:text-4xl font-medium tracking-[-0.03em]">
              {user?.authenticated
                ? `Welcome back, ${user.display_name || user.email}`
                : "Your Earth Intelligence Hub"}
            </h1>
            <p className="mt-1.5 text-sm text-[#A1B3C5]">
              Resume saved geographical regions, inspect recent satellite analyses,
              or launch a new exploration.
            </p>
          </div>
          <Link
            href="/workspace"
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-[#EAF2F8] hover:bg-white text-[#05080E] text-xs font-semibold shrink-0"
          >
            <Compass className="w-4 h-4" />
            <span>New Exploration</span>
          </Link>
        </div>

        {/* Saved Geographical Regions */}
        <section className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="font-display text-lg font-medium flex items-center gap-2">
              <Bookmark className="w-4 h-4 text-[#8BD8F7]" />
              <span>Saved Geographical Regions</span>
            </h2>
            {!user?.authenticated && (
              <Link href="/auth" className="text-xs text-[#8BD8F7] hover:underline">
                Sign in to save private regions →
              </Link>
            )}
          </div>

          {loading ? (
            <div className="rounded-2xl border border-[#263543] bg-[#0B1420] p-6 text-xs text-[#A1B3C5]">
              Loading workspace…
            </div>
          ) : !user?.authenticated ? (
            <div className="rounded-2xl border border-[#263543] bg-[#0B1420] p-6 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
              <div className="space-y-1">
                <div className="text-sm font-medium">
                  Anonymous exploration is active
                </div>
                <p className="text-xs text-[#A1B3C5]">
                  Create a free local account to bookmark custom geographical
                  boundaries and monitor them over time.
                </p>
              </div>
              <Link
                href="/auth"
                className="px-4 py-2 rounded-xl border border-[#8BD8F7]/45 bg-[#8BD8F7]/12 text-xs font-medium text-[#8BD8F7] hover:bg-[#8BD8F7]/20 shrink-0"
              >
                Sign in or Register
              </Link>
            </div>
          ) : regions.length === 0 ? (
            <div className="rounded-2xl border border-[#263543] bg-[#0B1420] p-6 text-xs text-[#A1B3C5]">
              No saved regions yet. Open <Link href="/workspace" className="text-[#8BD8F7] underline">Explorer</Link>, select an area on the globe, and save it to your dashboard.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {regions.map((r) => (
                <div
                  key={r.region_id}
                  className="rounded-2xl border border-[#263543] bg-[#0B1420] p-4 space-y-3 flex flex-col justify-between"
                >
                  <div className="space-y-1.5">
                    <div className="flex items-start justify-between gap-2">
                      <div className="font-medium text-sm text-[#EAF2F8] flex items-center gap-1.5">
                        <MapPin className="w-3.5 h-3.5 text-[#8BD8F7] shrink-0" />
                        <span>{r.name}</span>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleDeleteRegion(r.region_id)}
                        className="text-[#6F8398] hover:text-[#E87979] cursor-pointer"
                        aria-label={`Delete ${r.name}`}
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                    <div className="font-mono text-[11px] text-[#69D6A4]">
                      {formatArea(r.area_km2)} · {r.objective}
                    </div>
                    {r.notes && (
                      <p className="text-xs text-[#A1B3C5] line-clamp-2">
                        {r.notes}
                      </p>
                    )}
                  </div>
                  <div className="pt-2 border-t border-[#263543] flex items-center justify-between text-xs">
                    <Link
                      href={`/workspace?region=${encodeURIComponent(r.region_id)}`}
                      className="inline-flex items-center gap-1 text-[#8BD8F7] hover:text-white font-medium"
                    >
                      <span>Open in Explorer</span>
                      <ArrowUpRight className="w-3.5 h-3.5" />
                    </Link>
                    <Link
                      href={`/workspace?mode=studio&region=${encodeURIComponent(r.region_id)}`}
                      className="text-[#A1B3C5] hover:text-[#EAF2F8]"
                    >
                      Studio
                    </Link>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Recent Persisted Satellite Analyses */}
        <section className="space-y-4">
          <h2 className="font-display text-lg font-medium flex items-center gap-2">
            <Activity className="w-4 h-4 text-[#69D6A4]" />
            <span>Recent Completed Satellite Analyses</span>
          </h2>
          {history.length === 0 ? (
            <div className="rounded-2xl border border-[#263543] bg-[#0B1420] p-6 text-xs text-[#A1B3C5]">
              No completed analyses recorded yet.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {history.slice(0, 6).map((item) => (
                <Link
                  key={item.analysis_id}
                  href={`/workspace?analysis=${encodeURIComponent(item.analysis_id)}`}
                  className="rounded-2xl border border-[#263543] bg-[#0B1420] hover:border-[#8BD8F7]/50 p-4 space-y-2 transition-colors"
                >
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-mono text-[#8BD8F7]">
                      {item.acquisition_date}
                    </span>
                    <span className="font-mono text-[#A1B3C5]">
                      {formatArea(item.valid_area_km2)}
                    </span>
                  </div>
                  <div className="text-sm font-medium text-[#EAF2F8]">
                    {item.dominant_class
                      ? `${item.dominant_class} (${item.dominant_class_pct?.toFixed(1) ?? "—"}%)`
                      : "Land-Cover Analysis"}
                  </div>
                  <div className="font-mono text-[10.5px] text-[#6F8398] truncate">
                    {item.scene_id}
                  </div>
                </Link>
              ))}
            </div>
          )}
        </section>

        {/* Account Settings & Deletion */}
        {user?.authenticated && (
          <section className="rounded-2xl border border-[#263543] bg-[#0B1420] p-5 space-y-4">
            <h2 className="font-display text-base font-medium flex items-center gap-2">
              <Settings className="w-4 h-4 text-[#8BD8F7]" />
              <span>Account Settings</span>
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 items-end">
              <div>
                <label className="block text-xs text-[#A1B3C5] mb-1">
                  Display Name
                </label>
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    className="flex-1 px-3 py-2 rounded-xl bg-[#05080E] border border-[#263543] text-xs text-[#EAF2F8]"
                  />
                  <button
                    type="button"
                    onClick={handleSaveProfile}
                    className="px-4 py-2 rounded-xl bg-[#192B3B] hover:bg-[#243c52] text-xs font-medium cursor-pointer"
                  >
                    Save
                  </button>
                </div>
              </div>

              <div>
                <label className="block text-xs text-[#E87979] mb-1">
                  Delete Account (enter password to confirm)
                </label>
                <div className="flex gap-2">
                  <input
                    type="password"
                    value={deletePw}
                    onChange={(e) => setDeletePw(e.target.value)}
                    placeholder="Current password"
                    className="flex-1 px-3 py-2 rounded-xl bg-[#05080E] border border-[#263543] text-xs text-[#EAF2F8]"
                  />
                  <button
                    type="button"
                    onClick={handleDeleteAccount}
                    className="px-4 py-2 rounded-xl border border-[#E87979]/50 text-[#E87979] hover:bg-[#E87979]/15 text-xs font-medium cursor-pointer"
                  >
                    Delete
                  </button>
                </div>
              </div>
            </div>
            {statusMsg && (
              <p className="text-xs text-[#69D6A4]">{statusMsg}</p>
            )}
          </section>
        )}
      </main>
    </div>
  );
}
