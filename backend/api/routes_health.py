"""Health and readiness endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from backend.core.config import get_settings
from backend.services.inference_service import get_inference_service

router = APIRouter(tags=["health"])


@router.get("/health")
def health_check() -> dict:
    settings = get_settings()
    baseline = get_inference_service().get_baseline_info()
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "stac_provider": settings.stac_api_url,
        "locked_checkpoint_present": baseline.checkpoint_exists,
        "locked_run_name": baseline.run_name,
        "real_scene_inference_enabled": baseline.real_scene_inference_enabled,
    }
