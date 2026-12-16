"use client";

export type VisualQualityMode =
  | "cinematic"
  | "balanced"
  | "performance"
  | "reduced";

const STORAGE_KEY = "satquery_visual_quality";

export function detectDefaultVisualQuality(): VisualQualityMode {
  if (typeof window === "undefined") return "balanced";
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (
      saved === "cinematic" ||
      saved === "balanced" ||
      saved === "performance" ||
      saved === "reduced"
    ) {
      return saved;
    }
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) {
      return "reduced";
    }
    const cores = navigator.hardwareConcurrency ?? 4;
    if (cores <= 2) return "performance";
  } catch {
    // Ignore storage/media query errors
  }
  return "balanced";
}

export function saveVisualQuality(mode: VisualQualityMode): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(STORAGE_KEY, mode);
  } catch {
    // Ignore storage quota errors
  }
}

export function isTouchPrimary(): boolean {
  if (typeof window === "undefined") return false;
  return (
    window.matchMedia?.("(pointer: coarse)").matches ||
    "ontouchstart" in window
  );
}
