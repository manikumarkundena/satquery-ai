"""SatQuery AI FastAPI application entrypoint."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.api import (
    routes_analysis,
    routes_auth,
    routes_geocode,
    routes_health,
    routes_intelligence,
    routes_jobs,
    routes_model,
    routes_multimodal,
    routes_regions,
    routes_reports,
    routes_scenes,
)
from backend.core.config import get_settings
from backend.core.logging import configure_logging
from backend.core.rate_limit import RateLimitMiddleware, SlidingWindowRateLimiter


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Geospatial intelligence API for Sentinel-2 STAC discovery, AOI validation, "
            "and 13-band U-Net land-cover segmentation."
        ),
    )

    if settings.rate_limit_enabled:
        limiter = SlidingWindowRateLimiter(
            general_rpm=settings.rate_limit_general_rpm,
            heavy_rpm=settings.rate_limit_heavy_rpm,
            llm_rpm=settings.rate_limit_llm_rpm,
            llm_daily_limit=settings.llm_daily_limit,
        )
        app.add_middleware(RateLimitMiddleware, limiter=limiter)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    prefix = settings.api_prefix
    app.include_router(routes_health.router, prefix=prefix)
    app.include_router(routes_auth.router, prefix=prefix)
    app.include_router(routes_regions.router, prefix=prefix)
    app.include_router(routes_scenes.router, prefix=prefix)
    app.include_router(routes_analysis.router, prefix=prefix)
    app.include_router(routes_intelligence.router, prefix=prefix)
    app.include_router(routes_multimodal.router, prefix=prefix)
    app.include_router(routes_model.router, prefix=prefix)
    app.include_router(routes_jobs.router, prefix=prefix)
    app.include_router(routes_geocode.router, prefix=prefix)
    app.include_router(routes_reports.router, prefix=prefix)

    return app


app = create_app()
