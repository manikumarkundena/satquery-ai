"""Health and readiness endpoints."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from backend.core.config import get_settings
from backend.db.database import get_engine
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


@router.get("/ready")
def readiness_check() -> JSONResponse:
    """Verify database connectivity and locked ML baseline before accepting traffic."""
    baseline = get_inference_service().get_baseline_info()
    db_ok = False
    try:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    ready = db_ok and baseline.checkpoint_exists
    status_code = 200 if ready else 503
    return JSONResponse(
        status_code=status_code,
        content={
            "ready": ready,
            "database_ok": db_ok,
            "locked_checkpoint_present": baseline.checkpoint_exists,
        },
    )
