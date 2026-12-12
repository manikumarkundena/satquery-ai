"use client";

interface EarthStaticFallbackProps {
  reason?: "webgl-unavailable" | "reduced-motion";
}

export function EarthStaticFallback({
  reason = "webgl-unavailable",
}: EarthStaticFallbackProps) {
  return (
    <div
      className="relative w-full h-full overflow-hidden bg-[#030609] select-none"
      data-testid="earth-static-fallback"
      data-fallback-reason={reason}
      aria-label="Static orbital Earth view"
    >
      {/* Subtle procedural starfield SVG */}
      <svg
        className="absolute inset-0 w-full h-full opacity-55"
        viewBox="0 0 1440 900"
        preserveAspectRatio="xMidYMid slice"
        aria-hidden="true"
      >
        <defs>
          <radialGradient id="limbGlow" cx="68%" cy="52%" r="48%">
            <stop offset="56%" stopColor="#79CFE5" stopOpacity="0" />
            <stop offset="72%" stopColor="#79CFE5" stopOpacity="0.24" />
            <stop offset="84%" stopColor="#2B6DA8" stopOpacity="0.1" />
            <stop offset="100%" stopColor="#030609" stopOpacity="0" />
          </radialGradient>
          <radialGradient id="terminatorShade" cx="34%" cy="42%" r="65%">
            <stop offset="0%" stopColor="#000000" stopOpacity="0" />
            <stop offset="58%" stopColor="#030609" stopOpacity="0.18" />
            <stop offset="82%" stopColor="#030609" stopOpacity="0.88" />
            <stop offset="100%" stopColor="#030609" stopOpacity="0.98" />
          </radialGradient>
        </defs>
        <rect width="1440" height="900" fill="url(#limbGlow)" />
        {/* Fine orbital rings */}
        <ellipse
          cx="980"
          cy="470"
          rx="470"
          ry="165"
          transform="rotate(-24 980 470)"
          fill="none"
          stroke="#79CFE5"
          strokeOpacity="0.22"
          strokeWidth="1"
        />
        <ellipse
          cx="980"
          cy="470"
          rx="515"
          ry="210"
          transform="rotate(52 980 470)"
          fill="none"
          stroke="#38B89A"
          strokeOpacity="0.16"
          strokeWidth="0.9"
        />
      </svg>

      {/* High-craft Earth disc backed by NASA Blue Marble texture */}
      <div
        className="absolute right-[-16%] sm:right-[-8%] lg:right-[-4%] top-[44%] sm:top-[50%] -translate-y-1/2 w-[520px] h-[520px] sm:w-[680px] sm:h-[680px] lg:w-[860px] lg:h-[860px] rounded-full overflow-hidden"
        style={{
          boxShadow:
            "0 0 90px rgba(121, 207, 229, 0.22), inset -120px -40px 140px rgba(3, 6, 9, 0.94), inset 24px 12px 50px rgba(121, 207, 229, 0.28)",
          border: "1px solid rgba(121, 207, 229, 0.28)",
        }}
      >
        <img
          src="/textures/earth/earth_day_2048.jpg"
          alt="NASA Visible Earth Blue Marble surface projection"
          className="w-full h-full object-cover object-center scale-110 brightness-90 contrast-105"
        />
        {/* Subtle night-side terminator vignette */}
        <div
          className="absolute inset-0 rounded-full"
          style={{
            background:
              "radial-gradient(circle at 28% 36%, transparent 25%, rgba(3,6,9,0.22) 55%, rgba(3,6,9,0.92) 84%)",
          }}
        />
        {/* Atmospheric rim highlight */}
        <div
          className="absolute inset-0 rounded-full"
          style={{
            boxShadow:
              "inset 18px 8px 34px rgba(121, 207, 229, 0.45), inset -6px -4px 16px rgba(56, 184, 154, 0.14)",
          }}
        />
      </div>

      {/* Subtle status badge positioned cleanly below fixed navbar */}
      <div className="absolute top-20 right-6 z-10 px-2.5 py-1 rounded border border-[#79CFE5]/25 bg-[#0C1520]/85 backdrop-blur-sm font-mono text-[10px] tracking-[0.12em] uppercase text-[#9EB0C2]">
        {reason === "webgl-unavailable"
          ? "Static Orbital Fallback · WebGL Unavailable"
          : "Reduced Motion · Static Orbital Frame"}
      </div>
    </div>
  );
}
