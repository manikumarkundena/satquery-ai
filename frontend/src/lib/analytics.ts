/**
 * Privacy-conscious product funnel telemetry for Project ORBIT.
 * Never logs coordinates, user questions, email addresses, or credentials.
 */

export type OrbitFunnelEvent =
  | "workspace_launch"
  | "first_analysis_success"
  | "analysis_failure"
  | "saved_region"
  | "report_exported"
  | "monitor_used"
  | "landing_cta_click"
  | "explorer_objective_selected"
  | "explorer_area_selected"
  | "explorer_analysis_completed"
  | "studio_mode_opened";

const ALLOWED_META_KEYS = new Set([
  "objective",
  "mode",
  "format",
  "duration_ms",
]);

export function trackOrbitEvent(
  event: OrbitFunnelEvent,
  meta?: Record<string, string | number>
): void {
  if (typeof window === "undefined") return;
  const payload: Record<string, string | number> = { event };
  const safeMeta: Record<string, string> = {};
  if (meta) {
    for (const [k, v] of Object.entries(meta)) {
      if (!ALLOWED_META_KEYS.has(k)) continue;
      if (k === "duration_ms" && typeof v === "number" && Number.isFinite(v)) {
        payload.duration_ms = Math.max(0, Math.round(v));
      } else if (typeof v === "string") {
        const clean = v.slice(0, 64);
        payload[k] = clean;
        safeMeta[k] = clean;
      }
    }
  }
  try {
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

  try {
    void fetch("/api/v1/telemetry/events", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      keepalive: true,
    }).catch(() => {});
  } catch {
    // Non-blocking telemetry
  }
}
