"""Locked ML baseline metadata and scene compatibility endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from backend.schemas.model import (
    BandCompatibilityRequest,
    BandCompatibilitySchema,
    LockedModelBaselineSchema,
)
from backend.services.inference_service import get_inference_service

router = APIRouter(prefix="/model", tags=["model"])


@router.get("/baseline", response_model=LockedModelBaselineSchema)
def get_locked_baseline() -> LockedModelBaselineSchema:
    """Return read-only metadata for the locked 13-band U-Net validation champion."""
    return get_inference_service().get_baseline_info()


@router.post("/check-compatibility", response_model=BandCompatibilitySchema)
def check_scene_compatibility(
    request: BandCompatibilityRequest,
) -> BandCompatibilitySchema:
    """Audit whether a scene's bands and processing level satisfy the locked model."""
    return get_inference_service().check_compatibility(request)
