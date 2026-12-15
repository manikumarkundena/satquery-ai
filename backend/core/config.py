"""Application configuration loaded from environment variables with safe defaults."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime settings for SatQuery AI backend."""

    model_config = SettingsConfigDict(
        env_prefix="SATQUERY_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "SatQuery AI API"
    app_version: str = "0.4.0"
    environment: str = "development"
    log_level: str = "INFO"

    # Server / CORS
    api_prefix: str = "/api/v1"
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:3001",
            "http://127.0.0.1:3001",
        ]
    )

    # Public STAC provider (Element84 Earth Search v1 — free, public, no API key)
    stac_api_url: str = "https://earth-search.aws.element84.com/v1"
    stac_default_collection: str = "sentinel-2-l1c"
    stac_supported_collections: list[str] = Field(
        default_factory=lambda: [
            "sentinel-2-l1c",
            "sentinel-2-l2a",
            "sentinel-2-c1-l2a",
        ]
    )
    stac_timeout_seconds: float = 20.0
    stac_max_limit: int = 50

    # Geocoding (OpenStreetMap Nominatim — free, no API key)
    nominatim_url: str = "https://nominatim.openstreetmap.org/search"
    nominatim_user_agent: str = "SatQueryAI/0.2.0 (geospatial-research-platform)"
    nominatim_timeout_seconds: float = 10.0

    # AOI safety constraints (MVP interactive bounds)
    aoi_min_area_km2: float = 0.01
    aoi_max_area_km2: float = 25000.0
    inference_max_area_km2: float = 100.0
    aoi_max_vertices: int = 500
    max_date_range_days: int = 1825  # 5 years

    # Locked ML baseline paths (read-only)
    repo_root: Path = Field(
        default_factory=lambda: Path(__file__).resolve().parents[2]
    )
    checkpoint_path: Path = Path("checkpoints/unet_ms13_wce_dice_e10/best.pt")
    stats_path: Path = Path("data/processed/dfc2020/train_band_stats.json")
    summary_path: Path = Path("experiments/unet_ms13_wce_dice_e10/summary.json")
    config_path: Path = Path("experiments/unet_ms13_wce_dice_e10/config.json")
    output_dir: Path = Path("data/outputs")

    # Persistence (PostgreSQL via SATQUERY_DATABASE_URL, or isolated ORBIT SQLite DB)
    database_url: str | None = None
    sqlite_path: Path = Path("data/satquery_orbit.db")

    # Async background job engine
    job_max_workers: int = 2
    job_timeout_seconds: float = 180.0

    # Public Sentinel-1 SAR STAC (Microsoft Planetary Computer — free, public anonymous SAS signing)
    s1_stac_api_url: str = "https://planetarycomputer.microsoft.com/api/stac/v1"
    s1_sign_api_url: str = "https://planetarycomputer.microsoft.com/api/sas/v1/sign"
    s1_default_collection: str = "sentinel-1-rtc"
    s1_timeout_seconds: float = 25.0

    # Persistent AOI raster cache & bounded concurrency
    raster_cache_dir: Path = Path("data/raster_cache")
    raster_cache_max_mb: int = 512
    raster_memory_cache_items: int = 32
    raster_max_concurrent_bands: int = 6

    # Public deployment rate limiting & artifact retention
    rate_limit_enabled: bool = True
    rate_limit_general_rpm: int = 120
    rate_limit_heavy_rpm: int = 15
    rate_limit_llm_rpm: int = 20
    llm_daily_limit: int = 250
    artifact_retention_days: int = 14

    # Environment-configurable LLM & VLM providers (zero hardcoded keys)
    llm_provider: str | None = None  # "openai", "gemini", "anthropic", "openai_compatible", or None
    llm_model: str | None = None
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_timeout_seconds: float = 30.0
    vlm_provider: str | None = None  # falls back to llm_provider if multimodal-capable
    vlm_model: str | None = None
    vlm_api_key: str | None = None
    vlm_base_url: str | None = None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings singleton."""
    return Settings()
