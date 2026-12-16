"use client";

import {
  Compass,
  Cpu,
  Globe2,
  Layers,
  PanelLeft,
  PanelLeftClose,
  SlidersHorizontal,
  Sparkles,
} from "lucide-react";
import Link from "next/link";
import { SatQueryLogo } from "@/components/SatQueryLogo";
import type { VisualQualityMode } from "@/lib/visualQuality";
import type {
  BasemapId,
  HealthResponse,
  LockedModelBaseline,
} from "@/types/geospatial";

export type WorkspaceMode = "explore" | "advanced";
export type MapProjectionMode = "globe" | "mercator";

interface TopBarProps {
  workspaceMode: WorkspaceMode;
  onWorkspaceModeChange: (mode: WorkspaceMode) => void;
  mapProjection: MapProjectionMode;
  onMapProjectionChange: (proj: MapProjectionMode) => void;
  visualQuality?: VisualQualityMode;
  onVisualQualityChange?: (q: VisualQualityMode) => void;
  health: HealthResponse | null;
  baseline: LockedModelBaseline | null;
  basemap: BasemapId;
  onBasemapChange: (basemap: BasemapId) => void;
  onOpenIntelligence: () => void;
  onOpenBaselineModal: () => void;
  onOpenGuide?: () => void;
  onToggleMobileSidebar?: () => void;
  desktopSidebarOpen?: boolean;
  onToggleDesktopSidebar?: () => void;
}

const BASEMAP_OPTIONS: { id: BasemapId; label: string }[] = [
  { id: "satellite", label: "Satellite" },
  { id: "dark", label: "Dark" },
  { id: "light", label: "Light" },
];

export function TopBar({
  workspaceMode,
  onWorkspaceModeChange,
  mapProjection,
  onMapProjectionChange,
  health,
  baseline,
  basemap,
  onBasemapChange,
  visualQuality = "balanced",
  onVisualQualityChange,
  onOpenIntelligence,
  onOpenBaselineModal,
  onOpenGuide,
  onToggleMobileSidebar,
  desktopSidebarOpen = true,
  onToggleDesktopSidebar,
}: TopBarProps) {
  const apiReady = health?.status === "ok";
  const miouLabel =
    baseline?.validation_miou != null
      ? `${(baseline.validation_miou * 100).toFixed(2)}%`
      : "58.01%";

  return (
    <header className="h-12 w-full bg-[#04070D] border-b border-[#263543] px-3 sm:px-4 flex items-center justify-between gap-2 sm:gap-3 z-30 shrink-0 select-none">
      {/* Left: Sidebar Toggle + Brand Link + Explore/Advanced Switch */}
      <div className="flex items-center gap-2 sm:gap-3 min-w-0">
        {onToggleMobileSidebar && (
          <button
            type="button"
            onClick={onToggleMobileSidebar}
            className="md:hidden p-1.5 rounded-lg bg-[#0B1420] border border-[#263543] text-[#EAF2F8] hover:border-[#8BD8F7] transition-colors cursor-pointer"
            aria-label="Toggle exploration sidebar"
          >
            <PanelLeft className="w-4 h-4" />
          </button>
        )}

        {onToggleDesktopSidebar && (
          <button
            type="button"
            onClick={onToggleDesktopSidebar}
            className="hidden md:inline-flex p-1.5 rounded-lg bg-[#0B1420] border border-[#263543] hover:border-[#8BD8F7]/60 text-[#A1B3C5] hover:text-[#EAF2F8] transition-colors cursor-pointer"
            title={
              desktopSidebarOpen ? "Collapse left panel" : "Expand left panel"
            }
            aria-label={
              desktopSidebarOpen ? "Collapse left panel" : "Expand left panel"
            }
          >
            {desktopSidebarOpen ? (
              <PanelLeftClose className="w-4 h-4" />
            ) : (
              <PanelLeft className="w-4 h-4" />
            )}
          </button>
        )}

        <Link
          href="/"
          className="group inline-flex items-center gap-2 min-w-0 rounded-lg px-1 py-0.5 hover:bg-[#0B1420] transition-colors"
          title="Return to SatQuery AI homepage"
          aria-label="Return to SatQuery AI homepage"
        >
          <SatQueryLogo size={24} showWordmark />
        </Link>

        {/* Primary Unified Mode Toggle: Explore (Beginner Default) | Advanced (Researcher) */}
        <div
          className="flex items-center bg-[#0B1420] border border-[#263543] rounded-full p-0.5 ml-1"
          role="group"
          aria-label="Workspace mode"
        >
          <button
            type="button"
            onClick={() => onWorkspaceModeChange("explore")}
            aria-pressed={workspaceMode === "explore"}
            className={`px-2.5 sm:px-3 py-1 rounded-full text-[11px] font-medium transition-colors cursor-pointer flex items-center gap-1 ${
              workspaceMode === "explore"
                ? "bg-[#EAF2F8] text-[#04070D] font-semibold"
                : "text-[#A1B3C5] hover:text-[#EAF2F8]"
            }`}
          >
            <Compass className="w-3 h-3 hidden sm:block" />
            <span>Explorer</span>
          </button>
          <button
            type="button"
            onClick={() => onWorkspaceModeChange("advanced")}
            aria-pressed={workspaceMode === "advanced"}
            className={`px-2.5 sm:px-3 py-1 rounded-full text-[11px] font-medium transition-colors cursor-pointer flex items-center gap-1 ${
              workspaceMode === "advanced"
                ? "bg-[#8BD8F7] text-[#04070D] font-semibold"
                : "text-[#A1B3C5] hover:text-[#EAF2F8]"
            }`}
          >
            <SlidersHorizontal className="w-3 h-3 hidden sm:block" />
            <span>Studio</span>
          </button>
        </div>

        {/* Data Provider Connectivity Indicator */}
        <div className="hidden xl:flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-[#0B1420] border border-[#263543] text-[10.5px] font-mono text-[#A1B3C5]">
          <span
            className={`w-1.5 h-1.5 rounded-full ${
              apiReady ? "bg-[#69D6A4]" : "bg-[#E6B86A]"
            }`}
          />
          <span>{apiReady ? "Data Providers Ready" : "Connecting…"}</span>
        </div>
      </div>

      {/* Right Controls */}
      <div className="flex items-center gap-1.5 sm:gap-2">
        {/* Globe / 2D Map Projection Switcher */}
        <div
          className="hidden md:flex items-center bg-[#0B1420] border border-[#263543] rounded-lg p-0.5"
          role="group"
          aria-label="Map projection"
        >
          <button
            type="button"
            onClick={() => onMapProjectionChange("globe")}
            aria-pressed={mapProjection === "globe"}
            className={`inline-flex items-center gap-1 px-2 py-1 text-[11px] font-medium rounded-md transition-colors cursor-pointer ${
              mapProjection === "globe"
                ? "bg-[#142331] text-[#8BD8F7] border border-[#8BD8F7]/35"
                : "text-[#A1B3C5] hover:text-[#EAF2F8] border border-transparent"
            }`}
            title="Interactive 3D Earth globe"
          >
            <Globe2 className="w-3 h-3" />
            <span>Globe</span>
          </button>
          <button
            type="button"
            onClick={() => onMapProjectionChange("mercator")}
            aria-pressed={mapProjection === "mercator"}
            className={`px-2 py-1 text-[11px] font-medium rounded-md transition-colors cursor-pointer ${
              mapProjection === "mercator"
                ? "bg-[#142331] text-[#EAF2F8] border border-[#8BD8F7]/35"
                : "text-[#A1B3C5] hover:text-[#EAF2F8] border border-transparent"
            }`}
            title="Flat 2D map"
          >
            Map
          </button>
        </div>

        {/* Basemap Switcher */}
        <div
          className="hidden sm:flex items-center bg-[#0B1420] border border-[#263543] rounded-lg p-0.5"
          role="group"
          aria-label="Map style"
        >
          <Layers className="w-3.5 h-3.5 text-[#6F8398] mx-1.5 hidden lg:block" />
          {BASEMAP_OPTIONS.map((opt) => {
            const active = basemap === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                onClick={() => onBasemapChange(opt.id)}
                className={`px-2 py-1 text-[11px] font-medium rounded-md transition-colors cursor-pointer ${
                  active
                    ? "bg-[#142331] text-[#EAF2F8] border border-[#8BD8F7]/35"
                    : "text-[#A1B3C5] hover:text-[#EAF2F8] border border-transparent"
                }`}
              >
                {opt.label}
              </button>
            );
          })}
        </div>

        {/* Dashboard, Monitor, Reports & Research Links */}
        <Link
          href="/dashboard"
          className="hidden lg:inline-flex items-center px-2.5 py-1.5 rounded-lg text-[11.5px] text-[#A1B3C5] hover:text-[#EAF2F8] hover:bg-[#0B1420] transition-colors"
        >
          Dashboard
        </Link>
        <Link
          href="/monitor"
          className="hidden lg:inline-flex items-center px-2.5 py-1.5 rounded-lg text-[11.5px] text-[#A1B3C5] hover:text-[#EAF2F8] hover:bg-[#0B1420] transition-colors"
        >
          Monitor
        </Link>
        <Link
          href="/reports"
          className="hidden lg:inline-flex items-center px-2.5 py-1.5 rounded-lg text-[11.5px] text-[#A1B3C5] hover:text-[#EAF2F8] hover:bg-[#0B1420] transition-colors"
        >
          Reports
        </Link>
        <Link
          href="/research"
          className="hidden lg:inline-flex items-center px-2.5 py-1.5 rounded-lg text-[11.5px] text-[#A1B3C5] hover:text-[#EAF2F8] hover:bg-[#0B1420] transition-colors"
        >
          Research
        </Link>

        {/* Optional Adaptive Visual Quality Selector */}
        {onVisualQualityChange && (
          <select
            aria-label="Visual quality and motion"
            value={visualQuality}
            onChange={(e) =>
              onVisualQualityChange(e.target.value as VisualQualityMode)
            }
            className="hidden xl:block rounded-lg border border-[#263543] bg-[#0B1420] hover:border-[#8BD8F7]/60 px-2 py-1 text-[11px] font-mono text-[#A1B3C5] hover:text-[#EAF2F8] focus:outline-none focus:border-[#8BD8F7] cursor-pointer"
            title="Adaptive visual quality & motion"
          >
            <option value="cinematic">FX: Cinematic</option>
            <option value="balanced">FX: Balanced</option>
            <option value="performance">FX: Perf</option>
            <option value="reduced">FX: Reduced</option>
          </select>
        )}

        {/* Optional Replayable First-Time Guide */}
        {onOpenGuide && (
          <button
            type="button"
            onClick={onOpenGuide}
            className="hidden md:inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-[#263543] bg-[#0B1420] hover:border-[#8BD8F7]/60 text-[11.5px] text-[#A1B3C5] hover:text-[#EAF2F8] transition-colors cursor-pointer"
            title="Show quick start guide"
          >
            <Compass className="w-3.5 h-3.5 text-[#8BD8F7]" />
            <span>Guide</span>
          </button>
        )}

        {/* Intelligence / Ask Panel Button */}
        <button
          type="button"
          onClick={onOpenIntelligence}
          className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#8BD8F7]/14 hover:bg-[#8BD8F7]/24 border border-[#8BD8F7]/45 text-xs font-medium text-[#EAF2F8] transition-colors cursor-pointer"
          title="Open Geospatial Intelligence Panel"
        >
          <Sparkles className="w-3.5 h-3.5 text-[#8BD8F7]" />
          <span className="hidden sm:inline">
            {workspaceMode === "explore" ? "Results" : "Intelligence"}
          </span>
        </button>

        {/* Locked ML Baseline Button (visible in Advanced mode only) */}
        {workspaceMode === "advanced" && (
          <button
            type="button"
            onClick={onOpenBaselineModal}
            className="hidden sm:flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#0B1420] hover:bg-[#142331] border border-[#263543] hover:border-[#8BD8F7]/40 text-xs text-[#EAF2F8] transition-colors cursor-pointer"
            title="Inspect locked ML baseline & scientific compatibility"
          >
            <Cpu className="w-3.5 h-3.5 text-[#69D6A4]" />
            <span className="hidden lg:inline font-medium">MS13 U-Net</span>
            <span className="font-mono text-[11px] text-[#8BD8F7]">
              {miouLabel}
            </span>
          </button>
        )}

        {workspaceMode === "advanced" && (
          <div className="hidden 2xl:flex items-center gap-1 text-[11px] font-mono text-[#6F8398] pl-1">
            <Globe2 className="w-3.5 h-3.5" />
            <span>WGS84</span>
          </div>
        )}
      </div>
    </header>
  );
}
