import type { MultiPolygon, Polygon } from "geojson";

export type AOIGeometry = Polygon | MultiPolygon;

export interface AOIMetrics {
  geometry_type: "Polygon" | "MultiPolygon";
  area_km2: number;
  area_hectares: number;
  bbox: [number, number, number, number];
  centroid: [number, number];
  vertex_count: number;
  crs: string;
}

export type SortOption = "balanced" | "cloud_asc" | "date_desc" | "date_asc";

export interface SceneSearchRequest {
  aoi: AOIGeometry;
  start_date: string;
  end_date: string;
  max_cloud_cover: number;
  collection: string;
  limit?: number;
  sort_by?: SortOption;
}

export interface SceneAssetInfo {
  key: string;
  band_name: string | null;
  title: string | null;
  href: string;
  media_type: string | null;
  gsd_meters: number | null;
  protocol: string;
  public_https: boolean;
  roles: string[];
  scale: number | null;
  offset: number | null;
  nodata: number | null;
}

export interface ScenePreviewInfo {
  thumbnail_url: string | null;
  visual_url: string | null;
  preview_available: boolean;
  media_type: string | null;
}

export interface BandCompatibility {
  compatible: boolean;
  ready_for_real_inference: boolean;
  processing_level: string;
  processing_baseline: string | null;
  expected_bands: string[];
  available_bands: string[];
  missing_bands: string[];
  has_radiometric_offset: boolean;
  blockers: string[];
  warnings: string[];
  recommended_action: string;
}

export interface SceneResult {
  scene_id: string;
  collection: string;
  provider: string;
  acquisition_datetime: string;
  acquisition_date: string;
  cloud_cover: number | null;
  platform: string | null;
  constellation: string | null;
  mgrs_tile: string | null;
  epsg: number | null;
  processing_level: string;
  processing_baseline: string | null;
  product_uri: string | null;
  bbox: [number, number, number, number] | null;
  geometry: Record<string, unknown> | null;
  preview: ScenePreviewInfo;
  available_spectral_bands: string[];
  missing_model_bands: string[];
  has_scl_mask: boolean;
  asset_count: number;
  assets: Record<string, SceneAssetInfo>;
  compatibility: BandCompatibility;
  stac_item_url: string | null;
}

export interface CollectionInfo {
  id: string;
  title: string;
  processing_level: string;
  band_count: number;
  has_b10_cirrus: boolean;
  public_https_cogs: boolean;
  has_scl_mask: boolean;
  notes: string;
}

export interface SceneSearchResponse {
  provider: string;
  stac_api_url: string;
  collection: string;
  aoi_metrics: AOIMetrics;
  query: {
    start_date: string;
    end_date: string;
    max_cloud_cover: number;
    limit: number;
    sort_by: SortOption;
  };
  total_matched: number | null;
  returned_count: number;
  scenes: SceneResult[];
  warnings: string[];
}

export interface ClassDefinition {
  id: number;
  name: string;
  color_hex: string;
}

export interface LockedModelBaseline {
  run_name: string;
  checkpoint_path: string;
  checkpoint_exists: boolean;
  architecture: string;
  in_channels: number;
  num_classes: number;
  expected_bands: string[];
  classes: ClassDefinition[];
  expected_patch_size: number;
  normalization_mode: string;
  training_domain: string;
  validation_miou: number | null;
  validation_macro_f1: number | null;
  validation_overall_accuracy: number | null;
  best_epoch: number | null;
  stats_path: string;
  stats_loaded: boolean;
  test_split_untouched: boolean;
  real_scene_inference_enabled: boolean;
  inference_gate_reason: string;
}

export interface GeocodeResult {
  display_name: string;
  lat: number;
  lon: number;
  bbox: [number, number, number, number] | null;
  place_type: string | null;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  stac_provider: string;
  locked_checkpoint_present: boolean;
  locked_run_name: string;
  real_scene_inference_enabled: boolean;
}

export type BasemapId = "dark" | "satellite" | "light";
export type DrawMode = "static" | "polygon" | "select";

export interface AnalysisRunRequest {
  scene_id: string;
  collection: string;
  aoi: AOIGeometry;
}

export interface ClassAreaStat {
  class_id: number;
  class_name: string;
  color_hex: string;
  pixels: number;
  area_m2: number;
  area_hectares: number;
  area_km2: number;
  percentage_valid: number;
}

export interface TensorDiagnostics {
  band_order: string[];
  tensor_shape: number[];
  harmonized_dn_range: number[];
  normalized_z_range: number[];
  per_band_harmonized_mean: Record<string, number>;
  pb04_offset_applied: boolean;
  radiometric_offset_source?: string;
  cloud_mask_source: string;
  asset_source_mirror: string;
  device: string;
  tile_size: number;
  tile_stride: number;
  num_tiles: number;
  acquisition_time_sec: number;
  inference_time_ms: number;
  total_time_sec: number;
  mean_confidence?: number | null;
  low_confidence_pct?: number | null;
  confidence_calibrated?: boolean;
  cache_band_hits?: number;
  cache_band_fetches?: number;
}

export interface AnalysisRunResponse {
  analysis_id: string;
  status?: string;
  reused_from_cache?: boolean;
  created_at?: string | null;
  scene_id: string;
  collection: string;
  acquisition_date: string;
  processing_level: string;
  processing_baseline: string | null;
  model_run_name: string;
  checkpoint_path?: string;
  checkpoint_sha256?: string;
  prediction_disclaimer?: string;
  preprocessing_config?: Record<string, unknown>;
  aoi_geojson?: AOIGeometry | null;
  crs: string;
  pixel_resolution_m: number;
  raster_shape: number[];
  aoi_metrics: AOIMetrics;
  valid_pixels: number;
  ignored_pixels: number;
  cloud_masked_pixels: number;
  valid_area_km2: number;
  ignored_area_km2: number;
  overlay_url: string;
  overlay_coordinates_wgs84: [
    [number, number],
    [number, number],
    [number, number],
    [number, number]
  ];
  geotiff_download_url: string;
  class_statistics: ClassAreaStat[];
  quality_warnings?: string[];
  tensor_diagnostics: TensorDiagnostics;
}

export interface AnalysisHistoryItem {
  analysis_id: string;
  status: string;
  scene_id: string;
  collection: string;
  acquisition_date: string;
  processing_baseline: string | null;
  crs: string;
  valid_area_km2: number;
  cloud_masked_pixels: number;
  dominant_class: string | null;
  dominant_class_pct: number | null;
  created_at: string;
  quality_warning_count: number;
}

export type SpectralIndexType = "NDVI" | "NDWI" | "NDBI";

export interface SpectralIndexCategory {
  label: string;
  range_label: string;
  color_hex: string;
  pixels: number;
  area_km2: number;
  percentage_valid: number;
}

export interface SpectralIndexResponse {
  index_id: string;
  index_type: SpectralIndexType;
  reused_from_cache: boolean;
  created_at: string | null;
  scene_id: string;
  collection: string;
  acquisition_date: string;
  crs: string;
  pixel_resolution_m: number;
  valid_pixels: number;
  cloud_masked_pixels: number;
  valid_area_km2: number;
  formula: string;
  bands_used: string[];
  units: string;
  mean: number;
  median: number;
  std: number;
  p10: number;
  p90: number;
  min_value: number;
  max_value: number;
  category_breakdown: SpectralIndexCategory[];
  overlay_url: string;
  overlay_coordinates_wgs84: [
    [number, number],
    [number, number],
    [number, number],
    [number, number]
  ];
  interpretation_disclaimer: string;
  warnings: string[];
}

export interface ClassDeltaStat {
  class_id: number;
  class_name: string;
  color_hex: string;
  before_area_km2: number;
  after_area_km2: number;
  delta_area_km2: number;
  before_pct: number;
  after_pct: number;
  delta_pct: number;
}

export interface TransitionEntry {
  from_class_id: number;
  from_class: string;
  to_class_id: number;
  to_class: string;
  pixels: number;
  area_km2: number;
  percentage_of_valid: number;
}

export interface TemporalCompareResponse {
  comparison_id: string;
  reused_from_cache: boolean;
  created_at: string | null;
  before_analysis_id: string;
  after_analysis_id: string;
  before_scene_id: string;
  after_scene_id: string;
  before_date: string;
  after_date: string;
  days_apart: number;
  common_crs: string;
  common_grid_shape: number[];
  intersection_valid_pixels: number;
  intersection_valid_area_km2: number;
  excluded_pixels: number;
  changed_pixels: number;
  changed_area_km2: number;
  changed_percentage: number;
  vegetation_to_builtup_area_km2: number;
  vegetation_to_builtup_pct: number;
  class_deltas: ClassDeltaStat[];
  transition_matrix: number[][];
  class_names: string[];
  top_transitions: TransitionEntry[];
  before_overlay_url: string;
  after_overlay_url: string;
  change_overlay_url: string;
  veg_to_urban_overlay_url: string;
  corroborated_overlay_url?: string | null;
  overlay_coordinates_wgs84: [
    [number, number],
    [number, number],
    [number, number],
    [number, number]
  ];
  confidence_threshold?: number;
  confidence_calibrated?: boolean;
  high_confidence_changed_area_km2?: number | null;
  high_confidence_changed_pct?: number | null;
  low_confidence_changed_area_km2?: number | null;
  low_confidence_changed_pct?: number | null;
  corroborated_change_area_km2?: number | null;
  corroborated_change_pct?: number | null;
  corroborated_veg_to_urban_area_km2?: number | null;
  corroborated_veg_to_urban_pct?: number | null;
  mean_delta_ndvi_changed?: number | null;
  mean_delta_ndwi_changed?: number | null;
  mean_delta_ndbi_changed?: number | null;
  seasonal_compatibility?: string | null;
  verified_real_world_change_status?: string;
  scientific_disclaimer: string;
  warnings: string[];
}

export type ObservationMode = "optical" | "sar" | "combined";

export interface SARSceneResult {
  scene_id: string;
  collection: string;
  sensor: "sentinel-1";
  platform: string | null;
  acquisition_datetime: string;
  acquisition_date: string;
  orbit_direction: string | null;
  relative_orbit: number | null;
  instrument_mode: string | null;
  product_type: string | null;
  calibration_type: string;
  polarizations: string[];
  crs: string | null;
  pixel_spacing_m: number | null;
  bbox: number[];
  compatible_for_rtc_analysis: boolean;
  compatibility_notes: string[];
  provider: string;
}

export interface SARSearchResponse {
  provider: string;
  stac_api_url: string;
  collection: string;
  query_datetime: string;
  aoi_area_km2: number;
  aoi_bbox: number[];
  matched_count: number;
  returned_count: number;
  scenes: SARSceneResult[];
  warnings: string[];
}

export interface SARPolarizationStats {
  name: string;
  units: string;
  mean_db: number;
  median_db: number;
  std_db: number;
  min_db: number;
  max_db: number;
  p10_db: number;
  p90_db: number;
}

export interface SARAnalysisResponse {
  sar_analysis_id: string;
  scene_id: string;
  collection: string;
  platform: string | null;
  acquisition_date: string;
  orbit_direction: string | null;
  relative_orbit: number | null;
  instrument_mode: string | null;
  polarizations_used: string[];
  calibration_formula: string;
  crs: string;
  pixel_size_m: number;
  raster_width: number;
  raster_height: number;
  valid_pixels: number;
  excluded_pixels: number;
  valid_area_km2: number;
  vv_stats: SARPolarizationStats | null;
  vh_stats: SARPolarizationStats | null;
  vv_vh_ratio_stats: SARPolarizationStats | null;
  low_backscatter_water_like_pct: number | null;
  low_backscatter_water_like_area_km2: number | null;
  high_backscatter_urban_like_pct: number | null;
  high_backscatter_urban_like_area_km2: number | null;
  overlay_url: string;
  vv_overlay_url: string | null;
  vh_overlay_url: string | null;
  geotiff_url: string;
  overlay_corners: [
    [number, number],
    [number, number],
    [number, number],
    [number, number]
  ];
  acquisition_time_sec: number;
  total_time_sec: number;
  cache_band_hits: number;
  cache_band_fetches: number;
  quality_warnings: string[];
  scientific_disclaimer: string;
}

export interface SARHistoryItem {
  sar_analysis_id: string;
  scene_id: string;
  collection: string;
  acquisition_date: string;
  orbit_direction: string | null;
  crs: string;
  valid_area_km2: number;
  vv_mean_db: number | null;
  vh_mean_db: number | null;
  created_at: string;
}

export interface CrossSensorDomainComparison {
  domain: "water" | "vegetation" | "built_up";
  optical_criterion: string;
  sar_criterion: string;
  optical_area_km2: number;
  optical_pct: number;
  sar_area_km2: number;
  sar_pct: number;
  joint_agreement_area_km2: number;
  joint_agreement_pct: number;
  optical_only_area_km2: number;
  sar_only_area_km2: number;
  agreement_iou: number;
  interpretation: string;
}

export interface MultimodalFusionResponse {
  fusion_id: string;
  fusion_level: string;
  optical_analysis_id: string;
  sar_analysis_id: string;
  optical_scene_id: string;
  optical_acquisition_date: string;
  sar_scene_id: string;
  sar_acquisition_date: string;
  sar_orbit_direction: string | null;
  temporal_gap_days: number;
  temporal_compatibility: string;
  crs: string;
  pixel_size_m: number;
  raster_width: number;
  raster_height: number;
  joint_valid_pixels: number;
  joint_valid_area_km2: number;
  optical_cloud_masked_sar_valid_pixels: number;
  optical_cloud_masked_sar_valid_area_km2: number;
  optical_overlay_url: string;
  sar_overlay_url: string;
  agreement_overlay_url: string;
  overlay_corners: [
    [number, number],
    [number, number],
    [number, number],
    [number, number]
  ];
  domain_comparisons: CrossSensorDomainComparison[];
  optical_ndvi_mean: number | null;
  optical_ndwi_mean: number | null;
  optical_ndbi_mean: number | null;
  sar_vv_mean_db: number | null;
  sar_vh_mean_db: number | null;
  sar_vv_vh_ratio_mean_db: number | null;
  warnings: string[];
  total_time_sec: number;
}

export interface MultimodalHistoryItem {
  fusion_id: string;
  optical_scene_id: string;
  sar_scene_id: string;
  optical_date: string;
  sar_date: string;
  temporal_gap_days: number;
  crs: string;
  joint_valid_area_km2: number;
  created_at: string;
}

export interface ConversationTurn {
  role: "user" | "assistant";
  content: string;
  intent?: string | null;
  scene_id?: string | null;
  sar_scene_id?: string | null;
  analysis_id?: string | null;
  comparison_id?: string | null;
  fusion_id?: string | null;
}

export interface ToolTraceStep {
  step: number;
  tool_name: string;
  status: "completed" | "reused" | "rejected" | "failed" | "skipped";
  duration_ms: number;
  summary: string;
  inputs: Record<string, unknown>;
}

export interface EvidenceCard {
  title: string;
  kind:
    | "metric"
    | "scene"
    | "spectral_index"
    | "temporal_change"
    | "sar"
    | "multimodal_fusion"
    | "vqa"
    | "quality"
    | "limitation";
  primary_value: string;
  subtitle: string;
  provenance: string;
  source_type?:
    | "satellite_metadata"
    | "segmentation_prediction"
    | "spectral_measurement"
    | "sar_measurement"
    | "visual_model_interpretation";
  details: Record<string, unknown>;
}

export interface MapActionDirective {
  action:
    | "none"
    | "show_segmentation"
    | "highlight_class"
    | "show_spectral_index"
    | "show_temporal_change"
    | "show_corroborated_change"
    | "show_veg_to_builtup"
    | "show_sar_overlay"
    | "show_multimodal_agreement";
  highlight_class_id: number | null;
  highlight_class_name: string | null;
  overlay_url: string | null;
  overlay_coordinates_wgs84:
    | [
        [number, number],
        [number, number],
        [number, number],
        [number, number]
      ]
    | null;
  legend_title: string | null;
}

export interface NLQueryRequest {
  query: string;
  conversation_id?: string | null;
  conversation_history?: ConversationTurn[];
  observation_mode?: ObservationMode;
  aoi?: AOIGeometry | null;
  selected_scene_id?: string | null;
  selected_collection?: string | null;
  selected_sar_scene_id?: string | null;
  selected_sar_collection?: string | null;
  active_analysis_id?: string | null;
  active_sar_analysis_id?: string | null;
  active_fusion_id?: string | null;
  active_comparison_id?: string | null;
  compare_scene_id?: string | null;
  available_scene_ids?: string[];
  available_sar_scene_ids?: string[];
  start_date?: string | null;
  end_date?: string | null;
  max_cloud_cover?: number;
  require_llm?: boolean;
  require_vlm?: boolean;
}

export interface NLQueryResponse {
  query: string;
  conversation_id?: string | null;
  intent: string;
  status:
    | "answered"
    | "needs_clarification"
    | "rejected"
    | "llm_unavailable"
    | "vlm_unavailable"
    | "error";
  answer: string;
  clarification_prompt: string | null;
  llm_provider_status: string;
  orchestration_mode?:
    | "llm_tool_calling"
    | "vlm_visual_grounded"
    | "deterministic_fallback";
  vqa_status?: string | null;
  grounded_in_evidence: boolean;
  evidence_sources?: string[];
  tool_trace: ToolTraceStep[];
  evidence_cards: EvidenceCard[];
  map_action: MapActionDirective;
  analysis_result: AnalysisRunResponse | null;
  spectral_index_result: SpectralIndexResponse | null;
  temporal_comparison_result: TemporalCompareResponse | null;
  sar_analysis_result?: SARAnalysisResponse | null;
  multimodal_fusion_result?: MultimodalFusionResponse | null;
  limitations: string[];
  suggested_followups: string[];
}

export interface ActiveMapOverlay {
  url: string;
  coordinates: [
    [number, number],
    [number, number],
    [number, number],
    [number, number]
  ];
  label: string;
  kind:
    | "segmentation"
    | "highlight"
    | "spectral_index"
    | "temporal_change"
    | "sar"
    | "multimodal_fusion";
}

