"""Typed schemas for spectral indices, temporal change detection, and evidence-grounded NLQ."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field

from backend.schemas.aoi import GeoJSONPolygonGeometry

SpectralIndexType = Literal["NDVI", "NDWI", "NDBI"]


class SpectralIndexRequest(BaseModel):
    """Request to compute a deterministic spectral index (NDVI, NDWI, or NDBI) from live assets."""

    index_type: SpectralIndexType
    scene_id: str = Field(..., min_length=3)
    collection: str = Field(..., min_length=3)
    aoi: GeoJSONPolygonGeometry
    force_recompute: bool = False


class SpectralIndexCategory(BaseModel):
    label: str
    range_label: str
    color_hex: str
    pixels: int
    area_km2: float
    percentage_valid: float


class SpectralIndexResponse(BaseModel):
    """Structured result of deterministic NDVI / NDWI / NDBI calculation."""

    index_id: str
    index_type: SpectralIndexType
    reused_from_cache: bool = False
    created_at: str | None = None
    scene_id: str
    collection: str
    acquisition_date: str
    crs: str
    pixel_resolution_m: float
    valid_pixels: int
    cloud_masked_pixels: int
    valid_area_km2: float
    formula: str
    bands_used: list[str]
    units: str = "dimensionless reflectance index [-1, 1]"
    mean: float
    median: float
    std: float
    p10: float
    p90: float
    min_value: float
    max_value: float
    category_breakdown: list[SpectralIndexCategory]
    overlay_url: str
    overlay_coordinates_wgs84: list[list[float]]
    interpretation_disclaimer: str
    warnings: list[str] = Field(default_factory=list)


class TemporalCompareRequest(BaseModel):
    """Request to compare predicted land cover between two compatible L1C observations."""

    before_scene_id: str = Field(..., min_length=3)
    after_scene_id: str = Field(..., min_length=3)
    collection: str = Field(default="sentinel-2-l1c", min_length=3)
    aoi: GeoJSONPolygonGeometry
    force_recompute: bool = False


class ClassDeltaStat(BaseModel):
    class_id: int
    class_name: str
    color_hex: str
    before_area_km2: float
    after_area_km2: float
    delta_area_km2: float
    before_pct: float
    after_pct: float
    delta_pct: float


class TransitionEntry(BaseModel):
    from_class_id: int
    from_class: str
    to_class_id: int
    to_class: str
    pixels: int
    area_km2: float
    percentage_of_valid: float


class TemporalCompareResponse(BaseModel):
    """Structured two-date predicted land-cover comparison with transition matrix & overlays."""

    comparison_id: str
    reused_from_cache: bool = False
    created_at: str | None = None
    before_analysis_id: str
    after_analysis_id: str
    before_scene_id: str
    after_scene_id: str
    before_date: str
    after_date: str
    days_apart: int
    common_crs: str
    common_grid_shape: list[int]
    intersection_valid_pixels: int
    intersection_valid_area_km2: float
    excluded_pixels: int
    changed_pixels: int
    changed_area_km2: float
    changed_percentage: float
    vegetation_to_builtup_area_km2: float
    vegetation_to_builtup_pct: float
    class_deltas: list[ClassDeltaStat]
    transition_matrix: list[list[int]]
    class_names: list[str]
    top_transitions: list[TransitionEntry]
    before_overlay_url: str
    after_overlay_url: str
    change_overlay_url: str
    veg_to_urban_overlay_url: str
    corroborated_overlay_url: str | None = None
    overlay_coordinates_wgs84: list[list[float]]
    # Phase IV scientific reliability & corroboration separation
    confidence_threshold: float = 0.60
    confidence_calibrated: bool = False
    high_confidence_changed_area_km2: float | None = None
    high_confidence_changed_pct: float | None = None
    low_confidence_changed_area_km2: float | None = None
    low_confidence_changed_pct: float | None = None
    corroborated_change_area_km2: float | None = None
    corroborated_change_pct: float | None = None
    corroborated_veg_to_urban_area_km2: float | None = None
    corroborated_veg_to_urban_pct: float | None = None
    mean_delta_ndvi_changed: float | None = None
    mean_delta_ndwi_changed: float | None = None
    mean_delta_ndbi_changed: float | None = None
    seasonal_compatibility: str | None = None
    verified_real_world_change_status: str = (
        "Not independently verified — corroborated candidate changes require field survey or "
        "high-resolution reference imagery before declaring confirmed land-cover change."
    )
    scientific_disclaimer: str
    warnings: list[str] = Field(default_factory=list)


class ConversationTurn(BaseModel):
    """Compact conversation turn passed for multi-turn follow-up resolution."""

    role: Literal["user", "assistant"]
    content: str
    intent: str | None = None
    scene_id: str | None = None
    sar_scene_id: str | None = None
    analysis_id: str | None = None
    comparison_id: str | None = None
    fusion_id: str | None = None


class NLQueryRequest(BaseModel):
    """Natural language geospatial intelligence query with workspace and conversational context."""

    query: str = Field(..., min_length=2, max_length=1200)
    conversation_id: str | None = None
    conversation_history: list[ConversationTurn] = Field(default_factory=list)
    observation_mode: Literal["optical", "sar", "combined"] = "optical"
    aoi: GeoJSONPolygonGeometry | None = None
    selected_scene_id: str | None = None
    selected_collection: str | None = None
    selected_sar_scene_id: str | None = None
    selected_sar_collection: str | None = "sentinel-1-rtc"
    active_analysis_id: str | None = None
    active_sar_analysis_id: str | None = None
    active_fusion_id: str | None = None
    active_comparison_id: str | None = None
    compare_scene_id: str | None = None
    available_scene_ids: list[str] = Field(default_factory=list)
    available_sar_scene_ids: list[str] = Field(default_factory=list)
    start_date: str | None = None
    end_date: str | None = None
    max_cloud_cover: float = Field(default=20.0, ge=0.0, le=100.0)
    require_llm: bool = False
    require_vlm: bool = False


class ToolTraceStep(BaseModel):
    step: int
    tool_name: str
    status: Literal["completed", "reused", "rejected", "failed", "skipped"]
    duration_ms: float
    summary: str
    inputs: dict[str, Any] = Field(default_factory=dict)


class EvidenceCard(BaseModel):
    title: str
    kind: Literal[
        "metric",
        "scene",
        "spectral_index",
        "temporal_change",
        "sar",
        "multimodal_fusion",
        "vqa",
        "quality",
        "limitation",
    ]
    primary_value: str
    subtitle: str
    provenance: str
    source_type: Literal[
        "satellite_metadata",
        "segmentation_prediction",
        "spectral_measurement",
        "sar_measurement",
        "visual_model_interpretation",
    ] = "segmentation_prediction"
    details: dict[str, Any] = Field(default_factory=dict)


class MapActionDirective(BaseModel):
    """Optional UI directive allowing the map to highlight a class or show an index/change/SAR overlay."""

    action: Literal[
        "none",
        "show_segmentation",
        "highlight_class",
        "show_spectral_index",
        "show_temporal_change",
        "show_corroborated_change",
        "show_veg_to_builtup",
        "show_sar_overlay",
        "show_multimodal_agreement",
    ] = "none"
    highlight_class_id: int | None = None
    highlight_class_name: str | None = None
    overlay_url: str | None = None
    overlay_coordinates_wgs84: list[list[float]] | None = None
    legend_title: str | None = None


class NLQueryResponse(BaseModel):
    """Evidence-grounded natural language response with full tool execution trace and provenance."""

    query: str
    conversation_id: str | None = None
    intent: str
    status: Literal[
        "answered",
        "needs_clarification",
        "rejected",
        "llm_unavailable",
        "vlm_unavailable",
        "error",
    ]
    answer: str
    clarification_prompt: str | None = None
    llm_provider_status: str
    orchestration_mode: Literal[
        "llm_tool_calling",
        "vlm_visual_grounded",
        "deterministic_fallback",
    ] = "deterministic_fallback"
    vqa_status: str | None = None
    grounded_in_evidence: bool = True
    evidence_sources: list[str] = Field(default_factory=list)
    tool_trace: list[ToolTraceStep] = Field(default_factory=list)
    evidence_cards: list[EvidenceCard] = Field(default_factory=list)
    map_action: MapActionDirective = Field(default_factory=MapActionDirective)
    analysis_result: dict[str, Any] | None = None
    spectral_index_result: SpectralIndexResponse | None = None
    temporal_comparison_result: TemporalCompareResponse | None = None
    sar_analysis_result: dict[str, Any] | None = None
    multimodal_fusion_result: dict[str, Any] | None = None
    limitations: list[str] = Field(default_factory=list)
    suggested_followups: list[str] = Field(default_factory=list)
