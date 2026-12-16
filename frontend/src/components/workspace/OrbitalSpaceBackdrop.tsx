"use client";

import { useEffect, useRef } from "react";
import { isTouchPrimary, type VisualQualityMode } from "@/lib/visualQuality";

interface OrbitalSpaceBackdropProps {
  quality: VisualQualityMode;
  active?: boolean;
}

interface Star {
  x: number;
  y: number;
  z: number; // depth layer 0.25..1.0
  r: number;
  alpha: number;
  twinkleSpeed: number;
  phase: number;
  tint: string;
}

const STAR_TINTS = [
  "234, 242, 248", // Starlight #EAF2F8
  "139, 216, 247", // Atmospheric Cyan #8BD8F7
  "198, 226, 255", // Cool Blue-White
  "255, 244, 228", // Warm Star
];

/**
 * Lightweight, compositor-friendly deep-space starfield & atmospheric glow
 * rendered behind the authoritative MapLibre 3D globe.
 * Pauses automatically on hidden tabs or reduced-motion mode, and never intercepts pointer events.
 */
export function OrbitalSpaceBackdrop({
  quality,
  active = true,
}: OrbitalSpaceBackdropProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !active) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const starCount =
      quality === "cinematic"
        ? 240
        : quality === "balanced"
        ? 140
        : quality === "performance"
        ? 60
        : 45;

    const allowAnimation = quality !== "reduced";
    const allowParallax =
      (quality === "cinematic" || quality === "balanced") && !isTouchPrimary();

    let width = 0;
    let height = 0;
    let dpr = 1;
    let rafId = 0;
    let stars: Star[] = [];

    // Damped pointer parallax state (no React rerenders)
    const targetPtr = { x: 0, y: 0 };
    const currentPtr = { x: 0, y: 0 };

    const seedStars = () => {
      stars = Array.from({ length: starCount }, (_, idx) => {
        const z = 0.25 + ((idx * 37) % 75) / 100;
        const r = z > 0.8 ? 1.55 : z > 0.5 ? 1.05 : 0.65;
        return {
          x: Math.random() * width,
          y: Math.random() * height,
          z,
          r,
          alpha: 0.28 + z * 0.58,
          twinkleSpeed: 0.4 + (idx % 5) * 0.22,
          phase: idx * 0.7,
          tint: STAR_TINTS[idx % STAR_TINTS.length],
        };
      });
    };

    const resize = () => {
      dpr = Math.min(window.devicePixelRatio || 1, quality === "cinematic" ? 2 : 1.5);
      width = canvas.clientWidth || window.innerWidth;
      height = canvas.clientHeight || window.innerHeight;
      canvas.width = Math.max(1, Math.floor(width * dpr));
      canvas.height = Math.max(1, Math.floor(height * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      seedStars();
    };

    const drawFrame = (nowMs: number) => {
      ctx.clearRect(0, 0, width, height);

      // Subtle atmospheric cyan & deep-space nebula depth gradient
      const bgGrad = ctx.createRadialGradient(
        width * 0.52 + currentPtr.x * 14,
        height * 0.48 + currentPtr.y * 14,
        width * 0.08,
        width * 0.5,
        height * 0.5,
        Math.max(width, height) * 0.78
      );
      bgGrad.addColorStop(0, "rgba(19, 44, 72, 0.28)");
      bgGrad.addColorStop(0.45, "rgba(11, 20, 32, 0.22)");
      bgGrad.addColorStop(1, "rgba(5, 8, 14, 0)");
      ctx.fillStyle = bgGrad;
      ctx.fillRect(0, 0, width, height);

      // Restrained cursor ambient glow in Cinematic mode
      if (quality === "cinematic" && allowParallax) {
        const cx = width * (0.5 + currentPtr.x * 0.22);
        const cy = height * (0.5 + currentPtr.y * 0.22);
        const cursorGrad = ctx.createRadialGradient(cx, cy, 0, cx, cy, 240);
        cursorGrad.addColorStop(0, "rgba(139, 216, 247, 0.055)");
        cursorGrad.addColorStop(1, "rgba(139, 216, 247, 0)");
        ctx.fillStyle = cursorGrad;
        ctx.fillRect(0, 0, width, height);
      }

      const tSec = nowMs * 0.001;
      for (let i = 0; i < stars.length; i++) {
        const s = stars[i];
        const driftX = allowAnimation ? (tSec * 2.2 * s.z) % width : 0;
        const px = (s.x + driftX + currentPtr.x * 26 * s.z + width) % width;
        const py = (s.y + currentPtr.y * 26 * s.z + height) % height;
        const twinkle = allowAnimation
          ? 0.8 + 0.2 * Math.sin(tSec * s.twinkleSpeed + s.phase)
          : 1;
        ctx.fillStyle = `rgba(${s.tint}, ${(s.alpha * twinkle).toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(px, py, s.r, 0, Math.PI * 2);
        ctx.fill();
      }
    };

    const tick = (nowMs: number) => {
      if (document.hidden) {
        rafId = 0;
        return;
      }
      currentPtr.x += (targetPtr.x - currentPtr.x) * 0.06;
      currentPtr.y += (targetPtr.y - currentPtr.y) * 0.06;
      drawFrame(nowMs);
      if (allowAnimation) {
        rafId = window.requestAnimationFrame(tick);
      }
    };

    const onPointerMove = (e: PointerEvent) => {
      if (!allowParallax) return;
      targetPtr.x = (e.clientX / Math.max(1, window.innerWidth) - 0.5) * 2;
      targetPtr.y = (e.clientY / Math.max(1, window.innerHeight) - 0.5) * 2;
    };

    const onVisibilityChange = () => {
      if (!document.hidden && allowAnimation && rafId === 0) {
        rafId = window.requestAnimationFrame(tick);
      }
    };

    resize();
    drawFrame(performance.now());
    if (allowAnimation) {
      rafId = window.requestAnimationFrame(tick);
    }

    window.addEventListener("resize", resize);
    if (allowParallax) {
      window.addEventListener("pointermove", onPointerMove, { passive: true });
    }
    document.addEventListener("visibilitychange", onVisibilityChange);

    return () => {
      if (rafId) window.cancelAnimationFrame(rafId);
      window.removeEventListener("resize", resize);
      window.removeEventListener("pointermove", onPointerMove);
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, [quality, active]);

  return (
    <canvas
      ref={canvasRef}
      aria-hidden="true"
      className="pointer-events-none absolute inset-0 z-0 h-full w-full"
    />
  );
}
