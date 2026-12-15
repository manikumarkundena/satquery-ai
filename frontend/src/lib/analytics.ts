/**
 * Privacy-conscious product funnel telemetry for Project ORBIT.
 * Never logs coordinates, user questions, email addresses, or credentials.
 */

export type OrbitFunnelEvent =
  | "landing_cta_click"
  | "explorer_objective_selected"
  | "explorer_area_selected"
  | "explorer_analysis_completed"
  | "studio_mode_opened"
  | "report_exported";

const ALLOWED_META_KEYS = new Set([
  "objective",
  "mode",
  "format",
  "sensor",
]);

export function trackOrbitEvent(
  event: OrbitFunnelEvent,
  meta?: Record<string, string>
): void {
  if (typeof window === "undefined") return;
  const safeMeta: Record<string, string> = {};
  if (meta) {
    for (const [k, v] of Object.entries(meta)) {
      if (ALLOWED_META_KEYS.has(k) && typeof v === "string") {
        safeMeta[k] = v.slice(0, 64);
      }
    }
  }
  try {
    // Store local session funnel count without PII or coordinates
    const key = "satquery_orbit_funnel";
    const prev = JSON.parse(window.sessionStorage.getItem(key) || "[]") as Array<{
      event: string;
      meta: Record<string, string>;
      ts: number;
    }>;
    prev.push({ event, meta: safeMeta, ts: Date.now() });
    window.sessionStorage.setItem(key, JSON.stringify(prev.slice(-50)));
  } catch {
    // Ignore storage quota or private-browsing errors
  }
}
