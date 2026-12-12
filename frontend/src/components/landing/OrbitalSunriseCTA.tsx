"use client";

import { ArrowUpRight } from "lucide-react";
import Link from "next/link";
import { SatQueryLogo } from "@/components/SatQueryLogo";

interface OrbitalSunriseCTAProps {
  onExploreEarth?: () => void;
}

/**
 * Finale section synchronized with the persistent LivingUniverseCanvas:
 * at scroll 84% -> 100%, the live 3D Earth rises smoothly into low-orbit
 * horizon framing directly behind this editorial conclusion, enhanced by a
 * delicate atmospheric sunrise veil and crisp colophon.
 */
export function OrbitalSunriseCTA({ onExploreEarth }: OrbitalSunriseCTAProps) {
  const handleClick = (e: React.MouseEvent<HTMLAnchorElement>) => {
    if (onExploreEarth) {
      e.preventDefault();
      onExploreEarth();
    }
  };

  return (
    <section className="relative z-10 overflow-hidden border-t border-[#263543]/60">
      <div className="relative min-h-[82vh] flex flex-col items-center justify-center text-center px-5 sm:px-8 lg:px-12 pt-24 pb-44 sm:pt-32 sm:pb-56">
        {/* Subtle directional sunrise atmospheric bloom harmonizing with the live 3D Earth horizon below */}
        <div
          className="absolute inset-0 pointer-events-none"
          aria-hidden="true"
          style={{
            background:
              "radial-gradient(52% 38% at 50% 82%, rgba(255, 240, 214, 0.24) 0%, rgba(139, 216, 247, 0.22) 28%, rgba(4, 7, 13, 0.35) 68%, rgba(4, 7, 13, 0.72) 100%)",
          }}
        />

        <div className="relative z-20 max-w-3xl mx-auto">
          <p className="font-mono text-[11px] uppercase tracking-[0.28em] text-[#8BD8F7] mb-6">
            Return to Orbit
          </p>
          <h2 className="font-display text-5xl sm:text-7xl lg:text-[86px] font-medium tracking-[-0.042em] leading-[0.94] text-[#EAF2F8]">
            The planet has
            <br />
            more to tell.
          </h2>
          <p className="mt-7 text-[15.5px] sm:text-[17.5px] leading-[1.65] text-[#C8D8E6] max-w-xl mx-auto">
            Pick any city, coastline, or forest on Earth to explore real
            satellite imagery, measure greenery and water, and ask questions
            backed by transparent data.
          </p>

          <div className="mt-10 flex flex-wrap items-center justify-center gap-4">
            <Link
              href="/workspace"
              onClick={handleClick}
              className="inline-flex items-center gap-2.5 px-8 py-4 rounded-full bg-[#EAF2F8] hover:bg-white text-[#04070D] font-semibold text-sm tracking-[-0.01em] transition-colors shadow-[0_14px_44px_rgba(139,216,247,0.28)]"
            >
              <span>Explore Earth</span>
              <ArrowUpRight className="w-4 h-4" />
            </Link>
            <a
              href="#top"
              className="inline-flex items-center gap-2 px-7 py-4 rounded-full border border-[#263543] bg-[#0B1420]/70 hover:border-[#8BD8F7]/70 backdrop-blur-md text-sm font-medium text-[#EAF2F8] transition-colors"
            >
              Back to Top
            </a>
          </div>
        </div>
      </div>

      {/* Unified Colophon */}
      <footer className="relative z-20 border-t border-[#263543] bg-[#04070D]/92 backdrop-blur-md px-5 sm:px-8 lg:px-12 py-7">
        <div className="mx-auto max-w-[1440px] flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <SatQueryLogo size={24} subtitle="Earth Observation Intelligence" />
          <div className="flex flex-wrap items-center gap-x-6 gap-y-2 font-mono text-[10.5px] text-[#6F8398]">
            <span>Earth Textures: NASA Visible Earth (Public Domain)</span>
            <span>Optical STAC: Element84 Earth Search</span>
            <span>Radar STAC: Microsoft Planetary Computer</span>
            <span>Celestial background: Illustrative</span>
          </div>
        </div>
      </footer>
    </section>
  );
}
