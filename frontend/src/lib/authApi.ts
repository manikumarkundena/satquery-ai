/**
 * Client helpers for backend-managed HttpOnly session auth, CSRF protection,
 * and private saved geographical regions. Zero tokens stored in localStorage.
 */

import type { AOIGeometry } from "@/types/geospatial";

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") ||
  "http://127.0.0.1:8000";
const API_PREFIX = `${API_BASE}/api/v1`;

export interface AuthUser {
  authenticated: boolean;
  user_id?: string;
  email?: string;
  display_name?: string;
  preferences?: Record<string, unknown>;
  csrf_token?: string | null;
  created_at?: string | null;
}

export interface SavedRegion {
  region_id: string;
  name: string;
  objective: string;
  aoi: AOIGeometry;
  area_km2: number;
  centroid: [number, number];
  notes: string;
  monitoring_paused?: boolean;
  last_checked_at?: string | null;
  last_scene_id?: string | null;
  created_at: string | null;
  updated_at: string | null;
}

function readCsrfCookie(): string {
  if (typeof document === "undefined") return "";
  const match = document.cookie
    .split("; ")
    .find((row) => row.startsWith("satquery_csrf="));
  return match ? decodeURIComponent(match.split("=")[1] || "") : "";
}

async function authFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || "GET").toUpperCase();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init.headers as Record<string, string> | undefined),
  };
  if (method !== "GET" && method !== "HEAD") {
    const csrf = readCsrfCookie();
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }
  const res = await fetch(`${API_PREFIX}${path}`, {
    ...init,
    credentials: "include",
    headers,
  });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") msg = body.detail;
    } catch {
      // Ignore parse error
    }
    throw new Error(msg);
  }
  return res.json();
}

export function fetchCurrentUser(): Promise<AuthUser> {
  return authFetch<AuthUser>("/auth/me");
}

export function registerAccount(payload: {
  email: string;
  display_name: string;
  password: string;
}): Promise<AuthUser> {
  return authFetch<AuthUser>("/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function loginAccount(payload: {
  email: string;
  password: string;
}): Promise<AuthUser> {
  return authFetch<AuthUser>("/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function logoutAccount(): Promise<{ authenticated: boolean }> {
  return authFetch<{ authenticated: boolean }>("/auth/logout", {
    method: "POST",
  });
}

export function updateAccountPreferences(payload: {
  display_name?: string;
  preferences?: Record<string, unknown>;
}): Promise<AuthUser> {
  return authFetch<AuthUser>("/auth/preferences", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteMyAccount(password: string): Promise<{ deleted: boolean }> {
  return authFetch<{ deleted: boolean }>("/auth/account", {
    method: "DELETE",
    body: JSON.stringify({ password }),
  });
}

export function fetchSavedRegions(): Promise<{ regions: SavedRegion[] }> {
  return authFetch<{ regions: SavedRegion[] }>("/regions");
}

export function createSavedRegion(payload: {
  name: string;
  objective: string;
  aoi: AOIGeometry;
  notes?: string;
}): Promise<SavedRegion> {
  return authFetch<SavedRegion>("/regions", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deleteSavedRegion(
  regionId: string
): Promise<{ deleted: boolean; region_id: string }> {
  return authFetch<{ deleted: boolean; region_id: string }>(
    `/regions/${encodeURIComponent(regionId)}`,
    { method: "DELETE" }
  );
}

export function toggleRegionMonitoring(
  regionId: string
): Promise<SavedRegion> {
  return authFetch<SavedRegion>(
    `/regions/${encodeURIComponent(regionId)}/monitoring/toggle`,
    { method: "POST" }
  );
}

export function recordRegionMonitorCheck(
  regionId: string,
  latestSceneId: string | null
): Promise<SavedRegion & { is_new_observation?: boolean }> {
  return authFetch<SavedRegion & { is_new_observation?: boolean }>(
    `/regions/${encodeURIComponent(regionId)}/monitoring/record-check`,
    {
      method: "POST",
      body: JSON.stringify({ latest_scene_id: latestSceneId }),
    }
  );
}

export function createReportShareLink(
  analysisId: string
): Promise<{ share_token: string; share_url: string; expires_at: string }> {
  return authFetch<{ share_token: string; share_url: string; expires_at: string }>(
    `/reports/${encodeURIComponent(analysisId)}/share`,
    { method: "POST" }
  );
}

export function revokeReportShareLinks(
  analysisId: string
): Promise<{ revoked_count: number; analysis_id: string }> {
  return authFetch<{ revoked_count: number; analysis_id: string }>(
    `/reports/${encodeURIComponent(analysisId)}/share`,
    { method: "DELETE" }
  );
}
