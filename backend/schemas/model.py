"""Pydantic schemas for the locked ML baseline and scene compatibility checks."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ClassDefinitionSchema(BaseModel):
    """Land-cover class metadata aligned with the locked 8-class DFC2020 mapping."""

    id: int
    name: str
    color_hex: str


class LockedModelBaselineSchema(BaseModel):
    """Read-only description of the locked validation champion checkpoint."""

    run_name: str
    checkpoint_path: str
    checkpoint_exists: bool
    architecture: str
    in_channels: int
    num_classes: int
    expected_bands: list[str]
    classes: list[ClassDefinitionSchema]
    expected_patch_size: int
    normalization_mode: str
    training_domain: str
    validation_miou: float | None = None
    validation_macro_f1: float | None = None
    validation_overall_accuracy: float | None = None
    best_epoch: int | None = None
    stats_path: str
    stats_loaded: bool
    test_split_untouched: bool = True
    real_scene_inference_enabled: bool = False
    inference_gate_reason: str


class BandCompatibilityRequest(BaseModel):
    """Request to audit a scene's bands and processing level against the locked baseline."""

    available_bands: list[str] = Field(..., min_length=1)
    processing_level: str = Field(..., min_length=2)
    processing_baseline: str | None = None
    asset_protocols: list[str] = Field(default_factory=list)


class BandCompatibilitySchema(BaseModel):
    """Structured compatibility verdict for a Sentinel-2 scene."""

    compatible: bool
    ready_for_real_inference: bool
    processing_level: str
    processing_baseline: str | None = None
    expected_bands: list[str]
    available_bands: list[str]
    missing_bands: list[str]
    has_radiometric_offset: bool
    blockers: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    recommended_action: str
