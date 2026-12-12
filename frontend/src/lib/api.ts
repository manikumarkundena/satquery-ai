import type {
  AnalysisHistoryItem,
  AnalysisRunRequest,
  AnalysisRunResponse,
  AOIGeometry,
  CollectionInfo,
  GeocodeResult,
  HealthResponse,
  LockedModelBaseline,
  MultimodalFusionResponse,
  MultimodalHistoryItem,
  NLQueryRequest,
  NLQueryResponse,
  SARAnalysisResponse,
  SARHistoryItem,
  SARSearchResponse,
  SceneSearchRequest,
  SceneSearchResponse,
  SpectralIndexResponse,
  SpectralIndexType,
  TemporalCompareResponse,
} from "@/types/geospatial";

const API_PREFIX = "/api/v1";

export class APIError extends Error {
  status: number;
  code?: string;

  constructor(message: string, status: number, code?: string) {
    super(message);
    this.name = "APIError";
    this.status = status;
    this.code = code;
  }
}

async function parseError(response: Response): Promise<APIError> {
  try {
    const body = await response.json();
    if (body?.detail) {
      if (typeof body.detail === "string") {
        return new APIError(body.detail, response.status);
      }
      if (Array.isArray(body.detail) && body.detail.length > 0) {
        const first = body.detail[0];
        const msg = first?.msg || "Invalid request payload.";
        return new APIError(msg, response.status, "VALIDATION_ERROR");
      }
      if (typeof body.detail === "object") {
        return new APIError(
          body.detail.message || "API request failed.",
          response.status,
          body.detail.code
        );
      }
    }
  } catch {
    // Fallback below
  }
  return new APIError(`Request failed with HTTP ${response.status}.`, response.status);
}

export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch(`${API_PREFIX}/health`, { cache: "no-store" });
  if (!res.ok) throw await parseError(res);
  return res.json();
}

export async function fetchCollections(): Promise<CollectionInfo[]> {
  const res = await fetch(`${API_PREFIX}/scenes/collections`, { cache: "no-store" });
  if (!res.ok) throw await parseError(res);
  return res.json();
}

export async function fetchModelBaseline(): Promise<LockedModelBaseline> {
  const res = await fetch(`${API_PREFIX}/model/baseline`, { cache: "no-store" });
  if (!res.ok) throw await parseError(res);
  return res.json();
}

export async function searchScenes(
  payload: SceneSearchRequest
): Promise<SceneSearchResponse> {
  const res = await fetch(`${API_PREFIX}/scenes/search`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw await parseError(res);
  return res.json();
}

export async function geocodeLocation(query: string): Promise<GeocodeResult[]> {
  const params = new URLSearchParams({ q: query, limit: "5" });
  const res = await fetch(`${API_PREFIX}/geocode?${params.toString()}`);
  if (!res.ok) throw await parseError(res);
  return res.json();
}

export async function runSegmentationAnalysis(
  payload: AnalysisRunRequest
): Promise<AnalysisRunResponse> {
  const res = await fetch(`${API_PREFIX}/analysis/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw await parseError(res);
  return res.json();
}

export async function fetchAnalysisHistory(
  limit = 25
): Promise<AnalysisHistoryItem[]> {
  const res = await fetch(`${API_PREFIX}/analysis/history?limit=${limit}`, {
    cache: "no-store",
  });
  if (!res.ok) throw await parseError(res);
  return res.json();
}

export async function fetchAnalysisById(
  analysisId: string
): Promise<AnalysisRunResponse> {
  const res = await fetch(`${API_PREFIX}/analysis/${analysisId}`, {
    cache: "no-store",
  });
  if (!res.ok) throw await parseError(res);
  return res.json();
}

export async function computeSpectralIndex(payload: {
  index_type: SpectralIndexType;
  scene_id: string;
  collection: string;
  aoi: AOIGeometry;
}): Promise<SpectralIndexResponse> {
  const res = await fetch(`${API_PREFIX}/intelligence/spectral-index`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw await parseError(res);
  return res.json();
}

export async function compareTemporalObservations(payload: {
  before_scene_id: string;
  after_scene_id: string;
  collection: string;
  aoi: AOIGeometry;
}): Promise<TemporalCompareResponse> {
  const res = await fetch(`${API_PREFIX}/intelligence/temporal-compare`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw await parseError(res);
  return res.json();
}

export async function executeNLQuery(
  payload: NLQueryRequest
): Promise<NLQueryResponse> {
  const res = await fetch(`${API_PREFIX}/intelligence/query`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw await parseError(res);
  return res.json();
}

export async function searchSARScenes(payload: {
  aoi: AOIGeometry;
  start_date: string;
  end_date: string;
  orbit_direction?: "any" | "ascending" | "descending";
  limit?: number;
}): Promise<SARSearchResponse> {
  const res = await fetch(`${API_PREFIX}/multimodal/sar/search`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      collection: "sentinel-1-rtc",
      orbit_direction: "any",
      limit: 15,
      ...payload,
    }),
  });
  if (!res.ok) throw await parseError(res);
  return res.json();
}

export async function runSARAnalysis(payload: {
  scene_id: string;
  aoi: AOIGeometry;
  collection?: string;
  visualization_mode?: "dual_pol_rgb" | "vv_db" | "vh_db" | "vv_vh_ratio";
}): Promise<SARAnalysisResponse> {
  const res = await fetch(`${API_PREFIX}/multimodal/sar/analyze`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      collection: "sentinel-1-rtc",
      visualization_mode: "dual_pol_rgb",
      ...payload,
    }),
  });
  if (!res.ok) throw await parseError(res);
  return res.json();
}

export async function fetchSARHistory(limit = 15): Promise<SARHistoryItem[]> {
  const res = await fetch(`${API_PREFIX}/multimodal/sar/history?limit=${limit}`, {
    cache: "no-store",
  });
  if (!res.ok) throw await parseError(res);
  return res.json();
}

export async function fetchSARById(sarId: string): Promise<SARAnalysisResponse> {
  const res = await fetch(`${API_PREFIX}/multimodal/sar/${sarId}`, {
    cache: "no-store",
  });
  if (!res.ok) throw await parseError(res);
  return res.json();
}

export async function runOpticalSARFusion(payload: {
  optical_scene_id: string;
  sar_scene_id: string;
  aoi: AOIGeometry;
}): Promise<MultimodalFusionResponse> {
  const res = await fetch(`${API_PREFIX}/multimodal/fusion/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      optical_collection: "sentinel-2-l1c",
      sar_collection: "sentinel-1-rtc",
      ...payload,
    }),
  });
  if (!res.ok) throw await parseError(res);
  return res.json();
}

export async function fetchFusionHistory(
  limit = 15
): Promise<MultimodalHistoryItem[]> {
  const res = await fetch(`${API_PREFIX}/multimodal/fusion/history?limit=${limit}`, {
    cache: "no-store",
  });
  if (!res.ok) throw await parseError(res);
  return res.json();
}

export async function fetchFusionById(
  fusionId: string
): Promise<MultimodalFusionResponse> {
  const res = await fetch(`${API_PREFIX}/multimodal/fusion/${fusionId}`, {
    cache: "no-store",
  });
  if (!res.ok) throw await parseError(res);
  return res.json();
}
