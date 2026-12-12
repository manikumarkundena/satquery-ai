"use client";

interface SatQueryLogoProps {
  size?: number;
  showWordmark?: boolean;
  subtitle?: string;
  className?: string;
}

export function SatQueryLogo({
  size = 28,
  showWordmark = true,
  subtitle,
  className = "",
}: SatQueryLogoProps) {
  return (
    <span className={`inline-flex items-center gap-2.5 select-none ${className}`}>
      <svg
        width={size}
        height={size}
        viewBox="0 0 32 32"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
        className="shrink-0"
      >
        {/* Outer planetary limb */}
        <circle
          cx="16"
          cy="16"
          r="9.25"
          stroke="#E9F0F6"
          strokeOpacity="0.88"
          strokeWidth="1.25"
        />
        {/* Inclined sun-synchronous orbital ring */}
        <ellipse
          cx="16"
          cy="16"
          rx="14.2"
          ry="5.1"
          transform="rotate(-26 16 16)"
          stroke="#79CFE5"
          strokeOpacity="0.85"
          strokeWidth="1.15"
        />
        {/* Spectral swath arc across horizon */}
        <path
          d="M9.6 19.6C12.2 17.5 16.4 16.4 22.1 17.1"
          stroke="#38B89A"
          strokeWidth="1.2"
          strokeLinecap="round"
        />
        {/* Orbital sensing node */}
        <circle cx="27.3" cy="10.4" r="2.1" fill="#79CFE5" />
        {/* Nadir focal point */}
        <circle cx="16" cy="16" r="1.4" fill="#E9F0F6" fillOpacity="0.9" />
      </svg>

      {showWordmark && (
        <span className="flex flex-col leading-none">
          <span className="font-display text-[15px] font-semibold tracking-[-0.02em] text-[#E9F0F6]">
            SatQuery <span className="text-[#79CFE5] font-medium">AI</span>
          </span>
          {subtitle && (
            <span className="mt-0.5 font-mono text-[9.5px] uppercase tracking-[0.14em] text-[#9EB0C2]">
              {subtitle}
            </span>
          )}
        </span>
      )}
    </span>
  );
}
