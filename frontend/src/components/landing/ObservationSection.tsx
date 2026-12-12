"use client";

import { ArrowUpRight, Radio, Scan } from "lucide-react";
import Link from "next/link";
import { MUNICH_OBSERVATION } from "@/data/showcase";

export function ObservationSection() {
  return (
    <section
      id="observation"
      className="relative scroll-mt-16 py-24 sm:py-32 px-5 sm:px-8 lg:px-12 border-t border-[#79CFE5]/10 bg-[#050A10]"
    >
      <div className="mx-auto max-w-[1320px]">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-12 items-center">
          {/* Editorial narrative */}
          <div className="lg:col-span-5 space-y-5">
            <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-[#79CFE5]">
              01 / The Observation
            </p>
            <h2 className="font-display text-3xl sm:text-4xl lg:text-[42px] font-medium tracking-[-0.025em] leading-[1.08] text-[#E9F0F6]">
              From orbital altitude
              <br />
              to a 10-meter analysis grid.
            </h2>
            <p className="text-sm sm:text-[15px] leading-relaxed text-[#9EB0C2]">
              Select any corridor on Earth. SatQuery AI queries live public
              STAC catalogues for co-located{" "}
              <span className="text-[#E9F0F6]">
                Sentinel-2 Level-1C multispectral optical passes
              </span>{" "}
              and{" "}
              <span className="text-[#E9F0F6]">
                Sentinel-1 C-band radar acquisitions
              </span>
              , retrieving only the exact spectral windows intersecting your
              area of interest.
            </p>

            {/* Real Target Telemetry Readout */}
            <div className="rounded-xl border border-[#E9F0F6]/10 bg-[#0C1520]/70 p-4 font-mono text-[11px] space-y-2">
              <div className="flex items-center justify-between text-[#79CFE5]">
                <span>TARGET CORRIDOR</span>
                <span>{MUNICH_OBSERVATION.coordinates}</span>
              </div>
              <div className="h-px bg-[#E9F0F6]/8" />
              <div className="flex items-center justify-between text-[#9EB0C2]">
                <span>Region</span>
                <span className="text-[#E9F0F6]">Munich, Germany</span>
              </div>
              <div className="flex items-center justify-between text-[#9EB0C2]">
                <span>Spatial Grid</span>
                <span className="text-[#E9F0F6]">{MUNICH_OBSERVATION.crs} · 10 m</span>
              </div>
              <div className="flex items-center justify-between text-[#9EB0C2]">
                <span>AOI Extent</span>
                <span className="text-[#E9F0F6]">
                  {MUNICH_OBSERVATION.areaKm2} km² ({MUNICH_OBSERVATION.gridPixels})
                </span>
              </div>
            </div>

            <div className="pt-1">
              <Link
                href="/workspace"
                className="inline-flex items-center gap-2 text-sm font-medium text-[#79CFE5] hover:text-[#E9F0F6] transition-colors"
              >
                <span>Inspect live scenes in workspace</span>
                <ArrowUpRight className="w-4 h-4" />
              </Link>
            </div>
          </div>

          {/* Dual real satellite frames: Optical vs SAR */}
          <div className="lg:col-span-7 grid grid-cols-1 sm:grid-cols-2 gap-4">
            <figure className="group rounded-xl overflow-hidden border border-[#79CFE5]/22 bg-[#030609]">
              <div className="relative overflow-hidden">
                <img
                  src="/showcase/munich_rgb_20260929.png"
                  alt="Real Sentinel-2B Level-1C true-color optical image over Munich acquired 2026-09-29"
                  className="w-full aspect-[568/378] object-cover transition-transform duration-700 group-hover:scale-[1.03]"
                />
                <div className="absolute top-3 left-3 inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-[#030609]/82 backdrop-blur-sm border border-[#79CFE5]/35 font-mono text-[10px] uppercase tracking-[0.1em] text-[#79CFE5]">
                  <Scan className="w-3 h-3" />
                  Optical · 13 Bands
                </div>
              </div>
              <figcaption className="p-4 space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="font-display text-sm font-medium text-[#E9F0F6]">
                    Sentinel-2B MSI L1C
                  </span>
                  <span className="font-mono text-[10.5px] text-[#38B89A]">
                    {MUNICH_OBSERVATION.opticalDate}
                  </span>
                </div>
                <p className="font-mono text-[10.5px] text-[#667A8E] truncate">
                  {MUNICH_OBSERVATION.opticalScene}
                </p>
                <p className="text-xs text-[#9EB0C2] leading-relaxed pt-1">
                  True-color B04/B03/B02 composite paired with SWIR, Red-Edge,
                  NIR, and cirrus bands for multispectral classification.
                </p>
              </figcaption>
            </figure>

            <figure className="group rounded-xl overflow-hidden border border-[#38B89A]/25 bg-[#030609]">
              <div className="relative overflow-hidden">
                <img
                  src="/showcase/munich_sar_20261015.png"
                  alt="Real Sentinel-1C RTC C-band SAR radar backscatter over Munich acquired 2026-10-15"
                  className="w-full aspect-[568/378] object-cover transition-transform duration-700 group-hover:scale-[1.03]"
                />
                <div className="absolute top-3 left-3 inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-[#030609]/82 backdrop-blur-sm border border-[#38B89A]/40 font-mono text-[10px] uppercase tracking-[0.1em] text-[#38B89A]">
                  <Radio className="w-3 h-3" />
                  C-Band SAR · VV/VH
                </div>
              </div>
              <figcaption className="p-4 space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="font-display text-sm font-medium text-[#E9F0F6]">
                    Sentinel-1C RTC Radar
                  </span>
                  <span className="font-mono text-[10.5px] text-[#38B89A]">
                    {MUNICH_OBSERVATION.sarDate}
                  </span>
                </div>
                <p className="font-mono text-[10.5px] text-[#667A8E] truncate">
                  {MUNICH_OBSERVATION.sarScene}
                </p>
                <p className="text-xs text-[#9EB0C2] leading-relaxed pt-1">
                  All-weather active radar gamma-nought backscatter co-registered
                  onto the identical 10 m UTM grid for cross-sensor verification.
                </p>
              </figcaption>
            </figure>
          </div>
        </div>
      </div>
    </section>
  );
}
