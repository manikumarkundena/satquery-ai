"use client";

import { ArrowUpRight } from "lucide-react";
import Link from "next/link";
import { SatQueryLogo } from "@/components/SatQueryLogo";

export function HorizonCTA() {
  return (
    <section className="relative overflow-hidden border-t border-[#79CFE5]/14 bg-[#030609]">
      {/* Subtle orbital planetary horizon arc */}
      <div
        className="relative py-28 sm:py-36 px-5 sm:px-8 lg:px-12 flex flex-col items-center text-center"
        style={{
          background:
            "radial-gradient(110% 80% at 50% 112%, rgba(121, 207, 229, 0.24) 0%, rgba(18, 56, 94, 0.22) 34%, rgba(3, 6, 9, 0.98) 68%)",
        }}
      >
        {/* Crisp horizon curvature SVG */}
        <svg
          className="absolute bottom-0 inset-x-0 w-full h-44 pointer-events-none"
          viewBox="0 0 1440 200"
          preserveAspectRatio="none"
          aria-hidden="true"
        >
          <defs>
            <linearGradient id="horizonRim" x1="0%" y1="0%" x2="100%" y2="0%">
              <stop offset="0%" stopColor="#79CFE5" stopOpacity="0" />
              <stop offset="28%" stopColor="#79CFE5" stopOpacity="0.45" />
              <stop offset="50%" stopColor="#E9F0F6" stopOpacity="0.82" />
              <stop offset="72%" stopColor="#79CFE5" stopOpacity="0.45" />
              <stop offset="100%" stopColor="#79CFE5" stopOpacity="0" />
            </linearGradient>
          </defs>
          <path
            d="M 0 198 Q 720 42 1440 198"
            fill="none"
            stroke="url(#horizonRim)"
            strokeWidth="1.5"
          />
          <path
            d="M 0 200 Q 720 48 1440 200 L 1440 200 L 0 200 Z"
            fill="#030609"
          />
        </svg>

        <div className="relative z-10 max-w-2xl mx-auto">
          <p className="font-mono text-[11px] uppercase tracking-[0.24em] text-[#79CFE5] mb-4">
            06 / Mission Workspace
          </p>
          <h2 className="font-display text-4xl sm:text-5xl lg:text-[56px] font-medium tracking-[-0.03em] leading-[1.04] text-[#E9F0F6]">
            The planet has more to tell.
          </h2>
          <p className="mt-5 text-sm sm:text-base leading-relaxed text-[#9EB0C2] max-w-xl mx-auto">
            Draw an area of interest anywhere on Earth, query live Sentinel-2
            optical and Sentinel-1 radar catalogues, run 13-band land-cover
            inference, and export georeferenced GeoTIFF intelligence.
          </p>

          <div className="mt-9 flex flex-wrap items-center justify-center gap-4">
            <Link
              href="/workspace"
              className="inline-flex items-center gap-2.5 px-7 py-3.5 rounded-full bg-[#E9F0F6] hover:bg-white text-[#030609] font-medium text-sm tracking-[-0.01em] transition-colors"
            >
              <span>Launch SatQuery AI</span>
              <ArrowUpRight className="w-4 h-4" />
            </Link>
            <a
              href="#top"
              className="inline-flex items-center gap-2 px-6 py-3.5 rounded-full border border-[#E9F0F6]/20 hover:border-[#79CFE5]/60 text-sm text-[#E9F0F6] transition-colors"
            >
              Return to Orbit
            </a>
          </div>
        </div>
      </div>

      {/* Minimal Technical Footer */}
      <footer className="relative z-10 border-t border-[#E9F0F6]/8 bg-[#030609] px-5 sm:px-8 lg:px-12 py-8">
        <div className="mx-auto max-w-[1320px] flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <SatQueryLogo size={24} subtitle="Earth Observation Intelligence" />
          <div className="flex flex-wrap items-center gap-x-6 gap-y-2 font-mono text-[11px] text-[#667A8E]">
            <span>Earth Textures: NASA Visible Earth (Public Domain)</span>
            <span>Optical STAC: Element84 Earth Search</span>
            <span>SAR STAC: Microsoft Planetary Computer</span>
          </div>
        </div>
      </footer>
    </section>
  );
}
