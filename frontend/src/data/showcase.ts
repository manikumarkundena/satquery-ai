/**
 * Authoritative showcase dataset derived strictly from verified SatQuery AI
 * database records (`data/satquery.db`), generated GeoTIFF/PNG artifacts, and
 * locked Phase II / Phase V validation metrics.
 *
 * No metrics, scenes, dates, or percentages are fabricated.
 */

export interface ShowcaseLayer {
  id: "rgb" | "ndvi" | "sar" | "segmentation" | "agreement";
  label: string;
  shortLabel: string;
  image: string;
  sensor: string;
  sceneId: string;
  acquisitionDate: string;
  resolution: string;
  crs: string;
  source: string;
  summary: string;
  telemetry: { label: string; value: string }[];
  legend?: { label: string; color: string }[];
}

export const MUNICH_OBSERVATION = {
  region: "Munich Metropolitan Corridor, Germany",
  coordinates: "48.1351° N, 11.5820° E",
  areaKm2: 19.86,
  crs: "EPSG:32632 (UTM Zone 32N)",
  gridPixels: "568 × 378 px (10 m ground sampling)",
  opticalScene: "S2B_32UPU_20260929_0_L1C",
  opticalDate: "2026-09-29",
  sarScene: "S1C_IW_GRDH_1SDV_20261015T052651_004569_0090BD_rtc",
  sarDate: "2026-10-15",
  recordIds: {
    segmentation: "anl_62406eddf035",
    ndvi: "idx_0f6225325172",
    sar: "sar_c5c93f82248f",
    fusion: "fus_70bf75df1d38",
    temporal: "cmp_35329b7afc0f",
  },
};

export const LAKE_CONSTANCE_OBSERVATION = {
  region: "Lake Constance Basin, Germany / Switzerland",
  coordinates: "47.6280° N, 9.3810° E",
  areaKm2: 23.37,
  crs: "EPSG:32632",
  opticalScene: "S2C_32TNT_20260930_0_L1C",
  opticalDate: "2026-09-30",
  sarScene: "S1C_IW_GRDH_1SDV_20261015T052651_004569_0090BD_rtc",
  sarDate: "2026-10-15",
  recordId: "fus_72aa041422b7",
  opticalWaterPct: 100.0,
  sarWaterPct: 97.32,
  jointIoU: 0.9732,
};

export const MUNICH_LAYERS: ShowcaseLayer[] = [
  {
    id: "rgb",
    label: "True-Color Optical (S2 L1C)",
    shortLabel: "True Color",
    image: "/showcase/munich_rgb_20260929.png",
    sensor: "Sentinel-2B MSI · Bands B04 / B03 / B02",
    sceneId: "S2B_32UPU_20260929_0_L1C",
    acquisitionDate: "2026-09-29 UTC",
    resolution: "10 m native optical",
    crs: "EPSG:32632",
    source: "Element84 Earth Search STAC (AWS S3 L1C)",
    summary:
      "Visible-spectrum reflectance rendered directly from cached Sentinel-2B Top-of-Atmosphere bands B04, B03, and B02 with radiometric offset harmonization.",
    telemetry: [
      { label: "Cloud Mask", value: "0.0% cloud" },
      { label: "AOI Area", value: "19.86 km²" },
      { label: "Bands Read", value: "13 spectral" },
    ],
  },
  {
    id: "ndvi",
    label: "Multispectral Vegetation (NDVI)",
    shortLabel: "NDVI",
    image: "/showcase/munich_ndvi_20260929.png",
    sensor: "Sentinel-2B MSI · (B08 − B04) / (B08 + B04)",
    sceneId: "S2B_32UPU_20260929_0_L1C",
    acquisitionDate: "2026-09-29 UTC",
    resolution: "10 m NIR / Red",
    crs: "EPSG:32632",
    source: "SatQuery Deterministic Index Engine · idx_0f6225325172",
    summary:
      "Normalized Difference Vegetation Index isolates Englischer Garten parkland and Isar riparian corridors from dense central urban masonry.",
    telemetry: [
      { label: "Mean NDVI", value: "0.3027" },
      { label: "Dense Veg (>0.5)", value: "27.1%" },
      { label: "Valid Coverage", value: "100.0%" },
    ],
    legend: [
      { label: "Non-veg (< 0.1)", color: "#8c510a" },
      { label: "Sparse (0.1–0.3)", color: "#dfc27d" },
      { label: "Moderate (0.3–0.5)", color: "#80cdc1" },
      { label: "Dense (> 0.5)", color: "#1b7837" },
    ],
  },
  {
    id: "sar",
    label: "Sentinel-1 SAR Backscatter",
    shortLabel: "SAR Radar",
    image: "/showcase/munich_sar_20261015.png",
    sensor: "Sentinel-1C C-Band RTC · VV / VH Dual-Pol",
    sceneId: "S1C_IW_GRDH_1SDV_20261015T052651_004569_0090BD_rtc",
    acquisitionDate: "2026-10-15 UTC (Descending)",
    resolution: "10 m co-registered to S2 grid",
    crs: "EPSG:32632",
    source: "Microsoft Planetary Computer STAC · sar_c5c93f82248f",
    summary:
      "Cloud-penetrating C-band radar gamma-nought backscatter highlights double-bounce urban structures (bright) and smooth water surfaces (dark).",
    telemetry: [
      { label: "Mean VV", value: "−3.10 dB" },
      { label: "Mean VH", value: "−10.96 dB" },
      { label: "Orbit Pass", value: "Descending" },
    ],
    legend: [
      { label: "Specular / Water (Low dB)", color: "#0b1320" },
      { label: "Vegetated Volume", color: "#5b7c99" },
      { label: "Double-Bounce Urban", color: "#e9f0f6" },
    ],
  },
  {
    id: "segmentation",
    label: "AI Land-Cover Segmentation",
    shortLabel: "AI Land Cover",
    image: "/showcase/munich_segmentation_20260929.png",
    sensor: "Locked MS13 U-Net (4.32M params, 13-band L1C)",
    sceneId: "S2B_32UPU_20260929_0_L1C",
    acquisitionDate: "2026-09-29 UTC",
    resolution: "10 m tiled inference",
    crs: "EPSG:32632",
    source: "SatQuery Locked Baseline · anl_62406eddf035",
    summary:
      "Eight-class semantic segmentation trained on DFC2020 multispectral patches. Predictions are explicitly separated from independently verified ground truth.",
    telemetry: [
      { label: "Urban / Built-up", value: "61.3%" },
      { label: "Croplands", value: "3.9%" },
      { label: "Water", value: "1.0%" },
    ],
    legend: [
      { label: "Urban / Built-up", color: "#dc2626" },
      { label: "Forest", color: "#15803d" },
      { label: "Grassland", color: "#84cc16" },
      { label: "Croplands", color: "#eab308" },
      { label: "Water", color: "#2563eb" },
      { label: "Wetlands", color: "#06b6d4" },
    ],
  },
  {
    id: "agreement",
    label: "Optical + SAR Built-Up Agreement",
    shortLabel: "Optical + SAR",
    image: "/showcase/munich_agreement_20260929_20261015.png",
    sensor: "Evidence-Level Multimodal Fusion (S2 + S1 RTC)",
    sceneId: "S2B 2026-09-29 × S1C 2026-10-15",
    acquisitionDate: "16-day sensor separation",
    resolution: "10 m common UTM grid",
    crs: "EPSG:32632",
    source: "SatQuery Evidence Fusion · fus_70bf75df1d38",
    summary:
      "Cross-sensor evidence comparison intersecting optical U-Net Urban predictions with high-backscatter SAR double-bounce detections (IoU 0.67).",
    telemetry: [
      { label: "Joint Built-Up", value: "9.723 km²" },
      { label: "Cross-Sensor IoU", value: "0.67" },
      { label: "Fusion Mode", value: "Evidence-level" },
    ],
    legend: [
      { label: "Optical + SAR Agree", color: "#38b89a" },
      { label: "Optical Only", color: "#79cfe5" },
      { label: "SAR Only", color: "#f59e0b" },
    ],
  },
];

export interface PersistedExampleQuery {
  id: string;
  prompt: string;
  region: string;
  recordId: string;
  mode: string;
  overlayImage: string;
  overlayCaption: string;
  answer: string;
  toolTrace: { tool: string; status: string; detail: string }[];
  metrics: { label: string; value: string; unit?: string }[];
  caveat: string;
}

export const PERSISTED_EXAMPLE_QUERIES: PersistedExampleQuery[] = [
  {
    id: "built-up",
    prompt: "What percentage of this region is built-up?",
    region: "Munich AOI (19.86 km²)",
    recordId: "anl_62406eddf035",
    mode: "Persisted Example · Deterministic Tool Output",
    overlayImage: "/showcase/munich_segmentation_20260929.png",
    overlayCaption: "MS13 U-Net 8-class segmentation · S2B 2026-09-29",
    answer:
      "Across the 19.86 km² Munich AOI (Sentinel-2B L1C, 2026-09-29), the locked MS13 U-Net predicts 61.3% Urban/Built-up coverage (12.18 km²), 3.9% Croplands (0.78 km²), 1.0% Water (0.20 km²), and 32.5% Wetlands (6.46 km² — automatically flagged because Wetlands validation precision is 39.8% and shadowed urban parkland can trigger false positives). All figures are model predictions, not cadastral ground truth.",
    toolTrace: [
      {
        tool: "resolve_analysis_context",
        status: "reused",
        detail: "Loaded persisted record anl_62406eddf035 (EPSG:32632)",
      },
      {
        tool: "compute_class_area_stats",
        status: "verified",
        detail: "Class 5 (Urban/Built-up): 12.176 km² of 19.859 km² valid AOI",
      },
    ],
    metrics: [
      { label: "Urban / Built-up", value: "61.3%", unit: "12.18 km²" },
      { label: "Croplands", value: "3.9%", unit: "0.78 km²" },
      { label: "Valid Pixels", value: "100.0%", unit: "0 px cloud" },
    ],
    caveat:
      "Persisted example analysis. External LLM/VLM providers require user-configured API keys; otherwise SatQuery executes deterministic tool routing.",
  },
  {
    id: "water",
    prompt: "Highlight the predicted water bodies.",
    region: "Munich AOI · Isar River Corridor",
    recordId: "anl_62406eddf035",
    mode: "Persisted Example · Class Mask Isolation",
    overlayImage: "/showcase/munich_water_highlight_20260929.png",
    overlayCaption: "Isolated Class 7 (Water) mask · 0.198 km²",
    answer:
      "Class 7 (Water) covers 1.00% of the Munich AOI (0.198 km²), tracing the northeast-flowing Isar River channel and parkland ponds. On the separate Lake Constance benchmark AOI (23.37 km²), optical water prediction (100.0%) and Sentinel-1 SAR specular water detection (97.32%) achieve 0.9732 cross-sensor IoU.",
    toolTrace: [
      {
        tool: "highlight_landcover_class",
        status: "ok",
        detail: "Isolated class_id=7 (Water) alpha mask over EPSG:32632 grid",
      },
      {
        tool: "compute_class_area_stats",
        status: "verified",
        detail: "Water area: 0.198 km² (1.00% of 19.86 km² AOI)",
      },
    ],
    metrics: [
      { label: "Munich Water", value: "1.00%", unit: "0.198 km²" },
      { label: "Validation Water IoU", value: "98.27%", unit: "DFC2020 val" },
      { label: "Lake Constance IoU", value: "0.9732", unit: "S2 × S1" },
    ],
    caveat:
      "Narrow urban canals (< 10 m width) experience mixed-pixel reflectance at Sentinel-2 10 m spatial resolution.",
  },
  {
    id: "ndvi",
    prompt: "Calculate the vegetation index for this region.",
    region: "Munich AOI (19.86 km²)",
    recordId: "idx_0f6225325172",
    mode: "Persisted Example · Deterministic Spectral Index",
    overlayImage: "/showcase/munich_ndvi_20260929.png",
    overlayCaption: "Sentinel-2B NDVI · (B08 − B04) / (B08 + B04)",
    answer:
      "Computed directly from Sentinel-2B bands B08 (NIR) and B04 (Red) on 2026-09-29 with Processing Baseline 05.11 radiometric offset correction: mean NDVI is 0.3027 across 100% valid pixels, with dense vegetation (NDVI > 0.5) concentrated along Englischer Garten and southern park corridors.",
    toolTrace: [
      {
        tool: "acquire_cached_bands",
        status: "cache_hit",
        detail: "Reused B08, B04 from persistent AOI cache (0.04 s)",
      },
      {
        tool: "compute_spectral_index",
        status: "verified",
        detail: "Formula: (B08 - B04) / (B08 + B04), valid_mask=100%",
      },
    ],
    metrics: [
      { label: "Mean NDVI", value: "0.3027", unit: "dimensionless" },
      { label: "Band Inputs", value: "B08 / B04", unit: "10 m native" },
      { label: "Offset Harmonized", value: "PB 05.11", unit: "−1000 DN" },
    ],
    caveat:
      "Spectral indices measure relative canopy reflectance and are not independently verified ecological biomass ground truth.",
  },
  {
    id: "temporal",
    prompt: "Compare these two satellite observations.",
    region: "Munich AOI · 2026-08-15 vs 2026-10-29",
    recordId: "cmp_35329b7afc0f",
    mode: "Persisted Example · Uncertainty-Aware Temporal Diff",
    overlayImage: "/showcase/munich_corroborated_change.png",
    overlayCaption: "Multi-sensor corroborated candidate changes (2.28%)",
    answer:
      "Between 2026-08-15 and 2026-10-29 (75 days across late-summer to autumn phenology), raw argmax predictions differ across 32.27% of pixels — however 28.59% of those transitions occur at uncalibrated softmax confidence < 0.60. Requiring both high confidence and spectral index corroboration narrows candidate changes to 2.28% (0.14 km²).",
    toolTrace: [
      {
        tool: "align_temporal_grids",
        status: "ok",
        detail: "Common EPSG:32632 grid, intersected valid cloud-free masks",
      },
      {
        tool: "corroborate_temporal_change",
        status: "verified",
        detail: "Filtered 28.59% low-conf transitions; spectral ΔNDVI/ΔNDBI check",
      },
    ],
    metrics: [
      { label: "Raw Argmax Diff", value: "32.27%", unit: "unfiltered" },
      { label: "Low-Conf (<0.60)", value: "28.59%", unit: "flagged noisy" },
      { label: "Corroborated", value: "2.28%", unit: "0.14 km²" },
    ],
    caveat:
      "Candidate changes reflect seasonal leaf senescence, illumination angle differences, and model uncertainty — not confirmed construction or deforestation.",
  },
  {
    id: "optical-sar",
    prompt: "Compare optical and SAR evidence.",
    region: "Munich Built-Up + Lake Constance Water",
    recordId: "fus_70bf75df1d38",
    mode: "Persisted Example · Evidence-Level Cross-Sensor Fusion",
    overlayImage: "/showcase/munich_agreement_20260929_20261015.png",
    overlayCaption: "Evidence-level S2 Urban × S1 RTC Backscatter agreement",
    answer:
      "Evidence-level fusion co-registers Sentinel-1C RTC (2026-10-15) onto the Sentinel-2B 10 m UTM grid (2026-09-29, 16-day separation). Over Munich, optical Urban predictions and high-backscatter SAR targets agree across 9.723 km² (IoU 0.67). Over Lake Constance, optical and SAR water masks achieve 0.9732 IoU.",
    toolTrace: [
      {
        tool: "search_and_acquire_sar",
        status: "ok",
        detail: "Planetary Computer S1C RTC VV/VH reprojected to EPSG:32632",
      },
      {
        tool: "fuse_optical_sar_evidence",
        status: "verified",
        detail: "Independent sensor-specific masks intersected (no neural fusion)",
      },
    ],
    metrics: [
      { label: "Munich Urban IoU", value: "0.67", unit: "9.723 km² joint" },
      { label: "Lake Water IoU", value: "0.9732", unit: "22.74 km² joint" },
      { label: "Temporal Gap", value: "16 days", unit: "explicit warning" },
    ],
    caveat:
      "Current production fusion is evidence-level (independent optical and SAR indicators). Trained neural multimodal models are under controlled Phase V research evaluation and remain deployment-locked.",
  },
];

export const VERIFIED_MODEL_METRICS = {
  checkpoint: "checkpoints/unet_ms13_wce_dice_e10/best.pt",
  architecture: "13-Band Multispectral U-Net (base_channels=32, bilinear)",
  parameters: "4,321,512",
  inputBands: "13 Sentinel-2 L1C bands (B01–B12, incl. B8A & B10)",
  trainingLoss: "Training-weighted Cross-Entropy + Multiclass Soft Dice",
  fullValMiou: "58.01%",
  valSelectMiou: "57.72%",
  macroF1: "70.33%",
  overallAccuracy: "82.65%",
  valPatches: 986,
  testPatchesStatus: "986 patches held out & untouched",
  perClassValidation: [
    { name: "Water", iou: 98.27, precision: 99.42, recall: 98.84, color: "#2563eb" },
    { name: "Forest", iou: 79.58, precision: 91.43, recall: 86.0, color: "#15803d" },
    { name: "Urban / Built-up", iou: 74.01, precision: 85.96, recall: 84.19, color: "#dc2626" },
    { name: "Croplands", iou: 62.81, precision: 78.16, recall: 76.18, color: "#eab308" },
    { name: "Grassland", iou: 59.12, precision: 70.8, recall: 78.18, color: "#84cc16" },
    { name: "Shrubland", iou: 35.94, precision: 47.68, recall: 59.34, color: "#a16207" },
    { name: "Wetlands", iou: 28.22, precision: 39.79, recall: 49.26, color: "#06b6d4" },
    { name: "Barren", iou: 26.14, precision: 47.2, recall: 36.95, color: "#94a3b8" },
  ],
};
