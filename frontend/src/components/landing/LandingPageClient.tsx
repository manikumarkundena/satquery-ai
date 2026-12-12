"use client";

import { ArrowDown, ArrowUpRight, Radio, Scan } from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { MUNICH_OBSERVATION } from "@/data/showcase";
import { AskPlanetSessionV2 } from "./AskPlanetSessionV2";
import { EarthStaticFallback } from "./EarthStaticFallback";
import { ImmersiveSpectralStage } from "./ImmersiveSpectralStage";
import { LandingNav } from "./LandingNav";
import type { SensorSwathMode } from "./LivingUniverseCanvas";
import { OrbitalSunriseCTA } from "./OrbitalSunriseCTA";
import { ScientificFoundationV2 } from "./ScientificFoundationV2";
import { TechnologyShowcaseV2 } from "./TechnologyShowcaseV2";

const LivingUniverseCanvas = dynamic(
  () =>
    import("./LivingUniverseCanvas").then((mod) => mod.LivingUniverseCanvas),
  {
    ssr: false,
    loading: () => (
      <div className="fixed inset-0 z-0">
        <EarthStaticFallback reason="reduced-motion" />
      </div>
    ),
  }
);

function clamp01(v: number): number {
  return Math.max(0, Math.min(1, v));
}

function bandOpacity(
  p: number,
  fadeInStart: number,
  fadeInEnd: number,
  fadeOutStart: number,
  fadeOutEnd: number
): number {
  const fin =
    fadeInEnd === fadeInStart
      ? p >= fadeInStart
        ? 1
        : 0
      : clamp01((p - fadeInStart) / (fadeInEnd - fadeInStart));
  const fout =
    fadeOutEnd === fadeOutStart
      ? p <= fadeOutStart
        ? 1
        : 0
      : 1 - clamp01((p - fadeOutStart) / (fadeOutEnd - fadeOutStart));
  return Math.round(fin * fout * 1000) / 1000;
}

export function LandingPageClient() {
  const router = useRouter();
  const missionTrackRef = useRef<HTMLDivElement>(null);
  const [missionProgress, setMissionProgress] = useState(0);
  const [pageProgress, setPageProgress] = useState(0);
  const [sensorMode, setSensorMode] = useState<SensorSwathMode>("optical");
  const [divingToEarth, setDivingToEarth] = useState(false);

  // Seamless orbital camera dive transition into /workspace (fast & non-blocking)
  const handleExploreEarth = useCallback(() => {
    const prefersReduced =
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (prefersReduced) {
      router.push("/workspace");
      return;
    }
    setDivingToEarth(true);
    window.setTimeout(() => {
      router.push("/workspace");
    }, 320);
  }, [router]);

  useEffect(() => {
    let rafId = 0;
    const updateScroll = () => {
      rafId = 0;
      const scrollY = window.scrollY;
      const maxScroll = Math.max(
        1,
        document.documentElement.scrollHeight - window.innerHeight
      );
      setPageProgress(clamp01(scrollY / maxScroll));

      const track = missionTrackRef.current;
      if (track) {
        const rect = track.getBoundingClientRect();
        const scrollable = Math.max(1, track.offsetHeight - window.innerHeight);
        setMissionProgress(clamp01(-rect.top / scrollable));
      }
    };

    const onScroll = () => {
      if (!rafId) rafId = window.requestAnimationFrame(updateScroll);
    };

    updateScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll, { passive: true });
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
      if (rafId) window.cancelAnimationFrame(rafId);
    };
  }, []);

  const act1Opacity = bandOpacity(missionProgress, 0, 0, 0.24, 0.36);
  const act2Opacity = bandOpacity(missionProgress, 0.34, 0.44, 0.68, 0.78);
  const act3Opacity = bandOpacity(missionProgress, 0.76, 0.86, 1.0, 1.0);

  return (
    <div
      id="top"
      className={`relative min-h-screen bg-[#04070D] text-[#EAF2F8] transition-opacity duration-300 ${
        divingToEarth ? "opacity-0" : "opacity-100"
      }`}
    >
      {/* ONE Persistent Living Universe WebGL Stage spanning 0% -> 100% scroll */}
      <LivingUniverseCanvas
        missionProgress={missionProgress}
        pageProgress={pageProgress}
        sensorMode={sensorMode}
        divingToEarth={divingToEarth}
      />

      <LandingNav onExploreEarth={handleExploreEarth} />

      <main className="relative z-10">
        {/* ================================================================
            CONTINUOUS 3-ACT ORBITAL JOURNEY (NO SCROLL HIJACKING)
            Act I:   Monumental Hero — "See Earth. Beyond the visible."
            Act II:  Signature 3D Satellite — "How satellites read our planet"
            Act III: Honest Orbital-to-Ground Reveal — Munich 10 m grid
           ================================================================ */}
        <section
          ref={missionTrackRef}
          id="how-it-works"
          className="relative h-[285vh] w-full"
          aria-label="Orbital Earth exploration sequence"
        >
          <div className="sticky top-0 h-[100svh] w-full overflow-hidden">
            {/* Restrained legibility gradient */}
            <div
              className="absolute inset-0 z-[1] pointer-events-none hidden md:block"
              style={{
                background:
                  "linear-gradient(90deg, rgba(4,7,13,0.88) 0%, rgba(4,7,13,0.48) 36%, rgba(4,7,13,0.06) 66%, rgba(4,7,13,0.0) 100%), linear-gradient(180deg, rgba(4,7,13,0.42) 0%, rgba(4,7,13,0) 22%, rgba(4,7,13,0) 78%, rgba(4,7,13,0.86) 100%)",
              }}
            />
            <div
              className="absolute inset-0 z-[1] pointer-events-none md:hidden"
              style={{
                background:
                  "linear-gradient(180deg, rgba(4,7,13,0.68) 0%, rgba(4,7,13,0.54) 46%, rgba(4,7,13,0.28) 74%, rgba(4,7,13,0.92) 100%)",
              }}
            />

            {/* ---------------- ACT I: MONUMENTAL HERO ---------------- */}
            <div
              className="absolute inset-0 z-10 flex flex-col justify-between transition-opacity duration-200"
              style={{
                opacity: act1Opacity,
                pointerEvents: act1Opacity > 0.25 ? "auto" : "none",
                transform: `translate3d(0, ${(-missionProgress * 42).toFixed(1)}px, 0)`,
              }}
            >
              <div className="h-16 shrink-0" />

              <div className="mx-auto w-full max-w-[1440px] px-5 sm:px-8 lg:px-12 py-10 sm:py-14">
                <div className="max-w-[680px]">
                  <p className="animate-reveal-1 inline-flex items-center gap-2.5 font-mono text-[11px] uppercase tracking-[0.24em] text-[#8BD8F7] mb-6">
                    <span className="w-1.5 h-1.5 rounded-full bg-[#69D6A4]" />
                    <span>Earth Observation · Satellite Intelligence</span>
                  </p>

                  <h1 className="animate-reveal-2 font-display text-[52px] sm:text-[76px] lg:text-[98px] xl:text-[112px] font-medium tracking-[-0.044em] leading-[0.92] text-[#EAF2F8]">
                    See Earth.
                    <br />
                    Beyond the visible.
                  </h1>

                  <p className="animate-reveal-3 mt-7 text-[16px] sm:text-[18.5px] leading-[1.6] text-[#A1B3C5] max-w-[530px]">
                    Explore our planet through real satellite imagery, discover
                    how places change, and uncover insights hidden beyond human
                    vision.
                  </p>

                  <div className="animate-reveal-4 mt-10 flex flex-wrap items-center gap-4">
                    <Link
                      href="/workspace"
                      onClick={(e) => {
                        e.preventDefault();
                        handleExploreEarth();
                      }}
                      className="inline-flex items-center gap-2.5 px-7 py-3.5 rounded-full bg-[#EAF2F8] hover:bg-white text-[#04070D] text-sm font-semibold tracking-[-0.01em] transition-colors shadow-[0_10px_32px_rgba(139,216,247,0.22)]"
                    >
                      <span>Explore Earth</span>
                      <ArrowUpRight className="w-4 h-4" />
                    </Link>
                    <a
                      href="#layers"
                      className="inline-flex items-center gap-2 px-7 py-3.5 rounded-full border border-[#263543] bg-[#0B1420]/65 hover:bg-[#142331]/85 hover:border-[#8BD8F7]/65 backdrop-blur-sm text-sm font-medium text-[#EAF2F8] transition-colors"
                    >
                      <span>See how it works</span>
                    </a>
                  </div>
                </div>
              </div>

              <div className="animate-fade-telemetry mx-auto w-full max-w-[1440px] px-5 sm:px-8 lg:px-12 pb-6 sm:pb-8 flex flex-col sm:flex-row sm:items-end justify-between gap-4">
                <div className="flex flex-wrap items-center gap-x-6 gap-y-2 font-mono text-[10.5px] tracking-[0.11em] uppercase text-[#A1B3C5]">
                  <span className="inline-flex items-center gap-2">
                    <span className="w-1.5 h-1.5 rounded-full bg-[#8BD8F7]" />
                    Real Sentinel-2 Optical Imagery
                  </span>
                  <span className="inline-flex items-center gap-2">
                    <span className="w-1.5 h-1.5 rounded-full bg-[#69D6A4]" />
                    Cloud-Piercing Sentinel-1 Radar
                  </span>
                  <span className="text-[#6F8398]">
                    Open Research · Verified AI
                  </span>
                </div>

                <div className="flex items-center justify-between sm:justify-end gap-6">
                  <span className="font-mono text-[10px] tracking-[0.08em] text-[#6F8398]">
                    Illustrative cosmos · NASA Visible Earth textures
                  </span>
                  <a
                    href="#layers"
                    className="hidden sm:inline-flex items-center gap-1.5 font-mono text-[10.5px] uppercase tracking-[0.18em] text-[#A1B3C5] hover:text-[#8BD8F7] transition-colors"
                    aria-label="Scroll to satellite observation story"
                  >
                    <span>Scroll</span>
                    <ArrowDown className="w-3.5 h-3.5" />
                  </a>
                </div>
              </div>
            </div>

            {/* -------- ACT II: SIGNATURE 3D SATELLITE STORY -------- */}
            <div
              className="absolute inset-0 z-10 flex items-center transition-opacity duration-300"
              style={{
                opacity: act2Opacity,
                pointerEvents: act2Opacity > 0.25 ? "auto" : "none",
              }}
              data-testid="satellite-sequence-overlay"
            >
              <div className="mx-auto w-full max-w-[1440px] px-5 sm:px-8 lg:px-12 grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
                <div className="lg:col-span-6 hidden lg:block" />
                <div className="lg:col-span-6 lg:pl-8 max-w-xl bg-[#04070D]/72 lg:bg-transparent backdrop-blur-sm lg:backdrop-blur-none p-5 sm:p-6 lg:p-0 rounded-2xl border border-[#263543] lg:border-0">
                  <p className="font-mono text-[11px] uppercase tracking-[0.24em] text-[#8BD8F7] mb-4">
                    01 / How Satellites Observe
                  </p>
                  <h2 className="font-display text-3xl sm:text-5xl lg:text-[54px] font-medium tracking-[-0.035em] leading-[1.02] text-[#EAF2F8]">
                    One place.
                    <br />
                    Many perspectives.
                  </h2>
                  <p className="mt-5 text-[15.5px] leading-relaxed text-[#A1B3C5]">
                    {sensorMode === "optical"
                      ? "Sunlight cameras capture visible colors alongside infrared light, revealing healthy parks, crops, and waterways that look ordinary to the naked eye."
                      : "Radar pulses pass cleanly through clouds and darkness, mapping buildings and calm water surfaces even on overcast days."}
                  </p>

                  <div className="mt-6 flex flex-wrap items-center gap-2.5">
                    <button
                      type="button"
                      onClick={() => setSensorMode("optical")}
                      aria-pressed={sensorMode === "optical"}
                      className={`inline-flex items-center gap-2 px-4 py-2 rounded-full text-xs font-medium border transition-all cursor-pointer ${
                        sensorMode === "optical"
                          ? "bg-[#8BD8F7] border-[#8BD8F7] text-[#04070D] font-semibold"
                          : "bg-[#0B1420]/75 border-[#263543] text-[#A1B3C5] hover:text-[#EAF2F8]"
                      }`}
                    >
                      <Scan className="w-3.5 h-3.5" />
                      <span>Sunlight Camera (Sentinel-2)</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setSensorMode("sar")}
                      aria-pressed={sensorMode === "sar"}
                      className={`inline-flex items-center gap-2 px-4 py-2 rounded-full text-xs font-medium border transition-all cursor-pointer ${
                        sensorMode === "sar"
                          ? "bg-[#69D6A4] border-[#69D6A4] text-[#04070D] font-semibold"
                          : "bg-[#0B1420]/75 border-[#263543] text-[#A1B3C5] hover:text-[#EAF2F8]"
                      }`}
                    >
                      <Radio className="w-3.5 h-3.5" />
                      <span>All-Weather Radar (Sentinel-1)</span>
                    </button>
                  </div>

                  <div className="mt-6 pt-4 border-t border-[#263543] flex flex-wrap items-center justify-between gap-2 font-mono text-[10.5px] text-[#6F8398]">
                    <span>Illustrative spacecraft & footprint</span>
                    <span>Not live satellite tracking</span>
                  </div>
                </div>
              </div>
            </div>

            {/* ---- ACT III: HONEST TRANSITION INTO REAL MUNICH OBSERVATION ---- */}
            <div
              className="absolute inset-0 z-10 flex items-center transition-opacity duration-300"
              style={{
                opacity: act3Opacity,
                pointerEvents: act3Opacity > 0.25 ? "auto" : "none",
              }}
              data-testid="orbital-ground-transition"
            >
              <div
                className="absolute inset-0 pointer-events-none"
                style={{
                  background:
                    "radial-gradient(80% 72% at 50% 50%, rgba(4,7,13,0.68) 0%, rgba(4,7,13,0.88) 78%)",
                }}
              />

              <div className="relative z-10 mx-auto w-full max-w-[1440px] px-5 sm:px-8 lg:px-12 grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-12 items-center">
                <div className="lg:col-span-5 space-y-5">
                  <p className="font-mono text-[11px] uppercase tracking-[0.24em] text-[#69D6A4]">
                    Real Observation · Munich, Germany
                  </p>
                  <h2 className="font-display text-3xl sm:text-5xl lg:text-[52px] font-medium tracking-[-0.035em] leading-[1.02] text-[#EAF2F8]">
                    A closer look
                    <br />
                    at our planet.
                  </h2>
                  <p className="text-[15px] leading-relaxed text-[#A1B3C5]">
                    Explore real satellite observations of{" "}
                    <span className="text-[#EAF2F8]">Munich, Germany</span> —
                    comparing clear-sky sunlight imagery with all-weather radar
                    over the same neighborhood.
                  </p>
                  <div className="pt-2 flex flex-wrap items-center gap-4">
                    <a
                      href="#layers"
                      className="inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-[#EAF2F8] text-[#04070D] text-xs font-semibold"
                    >
                      <span>Compare Satellite Views</span>
                      <ArrowDown className="w-3.5 h-3.5" />
                    </a>
                    <Link
                      href="/workspace"
                      onClick={(e) => {
                        e.preventDefault();
                        handleExploreEarth();
                      }}
                      className="inline-flex items-center gap-1.5 text-xs font-medium text-[#8BD8F7] hover:text-[#EAF2F8]"
                    >
                      <span>Try your own city</span>
                      <ArrowUpRight className="w-3.5 h-3.5" />
                    </Link>
                  </div>
                </div>

                <div className="lg:col-span-7">
                  <div className="relative rounded-2xl overflow-hidden border border-[#263543] bg-[#04070D] shadow-[0_32px_90px_rgba(0,0,0,0.75)]">
                    <div className="grid grid-cols-2 divide-x divide-[#263543]">
                      <figure className="relative">
                        <img
                          src="/showcase/munich_rgb_20260929.png"
                          alt="Genuine Sentinel-2 optical view over Munich on 2026-09-29"
                          className="w-full aspect-[4/3] sm:aspect-[568/378] object-cover"
                        />
                        <div className="absolute top-3 left-3 px-2.5 py-1 rounded-full bg-[#04070D]/84 backdrop-blur-sm border border-[#8BD8F7]/45 font-mono text-[9.5px] sm:text-[10px] uppercase tracking-[0.1em] text-[#8BD8F7]">
                          Natural View · {MUNICH_OBSERVATION.opticalDate}
                        </div>
                      </figure>
                      <figure className="relative">
                        <img
                          src="/showcase/munich_sar_20261015.png"
                          alt="Genuine Sentinel-1 radar view over Munich on 2026-10-15"
                          className="w-full aspect-[4/3] sm:aspect-[568/378] object-cover"
                        />
                        <div className="absolute top-3 right-3 px-2.5 py-1 rounded-full bg-[#04070D]/84 backdrop-blur-sm border border-[#69D6A4]/45 font-mono text-[9.5px] sm:text-[10px] uppercase tracking-[0.1em] text-[#69D6A4]">
                          Radar View · {MUNICH_OBSERVATION.sarDate}
                        </div>
                      </figure>
                    </div>
                    <div className="px-4 py-3 border-t border-[#263543] bg-[#0B1420]/95 flex flex-wrap items-center justify-between gap-2 font-mono text-[10.5px] text-[#A1B3C5]">
                      <span>{MUNICH_OBSERVATION.opticalScene} × Sentinel-1C RTC</span>
                      <span className="text-[#EAF2F8]">19.86 km² · 10 m analysis grid</span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Translucent backdrop scrim for readable editorial sections floating inside the living cosmos */}
        <div className="relative bg-gradient-to-b from-[#04070D]/55 via-[#04070D]/68 to-transparent">
          {/* SEQUENCE C — WHAT CAN SATELLITES SEE THAT WE CANNOT? */}
          <ImmersiveSpectralStage />

          {/* SEQUENCE D — HOW ARTIFICIAL INTELLIGENCE INTERPRETS EARTH */}
          <TechnologyShowcaseV2 />

          {/* SEQUENCE E — ASK EARTH A PLAIN QUESTION */}
          <AskPlanetSessionV2 />

          {/* SEQUENCE F — DEDICATED SCIENTIFIC RESEARCH & VALIDATION */}
          <ScientificFoundationV2 />
        </div>

        {/* SEQUENCE G — RETURN TO ORBIT FINALE (LIVE 3D EARTH HORIZON) */}
        <OrbitalSunriseCTA onExploreEarth={handleExploreEarth} />
      </main>
    </div>
  );
}
