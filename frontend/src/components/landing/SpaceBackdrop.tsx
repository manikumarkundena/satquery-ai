"use client";

import { useMemo } from "react";

interface SpaceBackdropProps {
  pageProgress: number;
}

interface StarPoint {
  cx: number;
  cy: number;
  r: number;
  opacity: number;
  fill: string;
}

/**
 * Persistent deep-space environment layer spanning the full landing narrative.
 * Uses deterministic lightweight SVG star strata + faint orbital trajectory arcs
 * + subtle atmospheric gradients derived from the Earth scene so space continuity
 * never breaks across sections while incurring near-zero GPU overhead.
 */
export function SpaceBackdrop({ pageProgress }: SpaceBackdropProps) {
  const { farStars, nearStars } = useMemo(() => {
    let seed = 88421;
    const rand = () => {
      seed = (seed * 1664525 + 1013904223) >>> 0;
      return seed / 4294967296;
    };

    const makeStars = (count: number, minR: number, maxR: number): StarPoint[] => {
      const list: StarPoint[] = [];
      for (let i = 0; i < count; i++) {
        const temp = rand();
        const fill =
          temp < 0.28 ? "#B9E3F5" : temp < 0.86 ? "#E9F0F6" : "#F6DFC2";
        list.push({
          cx: Math.round(rand() * 14400) / 10,
          cy: Math.round(rand() * 9000) / 10,
          r: Math.round((minR + rand() * (maxR - minR)) * 100) / 100,
          opacity: Math.round((0.16 + rand() * 0.56) * 100) / 100,
          fill,
        });
      }
      return list;
    };

    return {
      farStars: makeStars(150, 0.45, 0.95),
      nearStars: makeStars(65, 0.85, 1.45),
    };
  }, []);

  const driftFarY = -pageProgress * 42;
  const driftNearY = -pageProgress * 92;
  const glowShiftX = 20 + pageProgress * 58;
  const glowShiftY = 26 + Math.sin(pageProgress * Math.PI) * 32;

  return (
    <div
      className="fixed inset-0 z-0 pointer-events-none overflow-hidden bg-[#030609]"
      aria-hidden="true"
    >
      {/* Subtle atmospheric luminance drifting softly with scroll */}
      <div
        className="absolute inset-0 transition-opacity duration-500"
        style={{
          background: `radial-gradient(56% 48% at ${glowShiftX.toFixed(1)}% ${glowShiftY.toFixed(
            1
          )}%, rgba(28, 72, 114, 0.16) 0%, rgba(12, 26, 44, 0.08) 44%, rgba(3, 6, 9, 0) 76%), radial-gradient(45% 40% at ${(
            100 - glowShiftX
          ).toFixed(1)}% 78%, rgba(56, 184, 154, 0.055) 0%, rgba(3, 6, 9, 0) 70%)`,
        }}
      />

      {/* Far star stratum */}
      <svg
        className="absolute inset-0 w-full h-[115%] opacity-70"
        viewBox="0 0 1440 900"
        preserveAspectRatio="xMidYMid slice"
        style={{ transform: `translate3d(0, ${driftFarY.toFixed(1)}px, 0)` }}
      >
        {farStars.map((s, idx) => (
          <circle
            key={idx}
            cx={s.cx}
            cy={s.cy}
            r={s.r}
            fill={s.fill}
            fillOpacity={s.opacity}
          />
        ))}
      </svg>

      {/* Near star stratum + ultra-delicate orbital trajectory arcs */}
      <svg
        className="absolute inset-0 w-full h-[122%] opacity-85"
        viewBox="0 0 1440 900"
        preserveAspectRatio="xMidYMid slice"
        style={{ transform: `translate3d(0, ${driftNearY.toFixed(1)}px, 0)` }}
      >
        <ellipse
          cx="1160"
          cy="460"
          rx="860"
          ry="310"
          transform="rotate(-22 1160 460)"
          fill="none"
          stroke="#79CFE5"
          strokeOpacity="0.065"
          strokeWidth="0.9"
        />
        <ellipse
          cx="260"
          cy="520"
          rx="940"
          ry="290"
          transform="rotate(18 260 520)"
          fill="none"
          stroke="#38B89A"
          strokeOpacity="0.045"
          strokeWidth="0.85"
        />
        {nearStars.map((s, idx) => (
          <circle
            key={idx}
            cx={s.cx}
            cy={s.cy}
            r={s.r}
            fill={s.fill}
            fillOpacity={s.opacity}
          />
        ))}
      </svg>
    </div>
  );
}
