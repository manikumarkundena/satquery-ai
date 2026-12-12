"""Satellite STAC asset normalization, band mapping, and compatibility auditing."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from ml.datasets.dfc2020_spec import S2_BAND_NAMES
from ml.inference.service import SegmentationInferenceService
from backend.schemas.model import BandCompatibilitySchema
from backend.schemas.stac import SceneAssetInfo, ScenePreviewInfo

# Canonical mapping from Element84 / STAC EO common asset keys to Sentinel-2 band IDs.
# Explicitly excludes *-jp2 duplicates so primary COG keys are preferred when available.
STAC_ASSET_KEY_TO_S2_BAND: dict[str, str] = {
    "coastal": "B01",
    "b01": "B01",
    "blue": "B02",
    "b02": "B02",
    "green": "B03",
    "b03": "B03",
    "red": "B04",
    "b04": "B04",
    "rededge1": "B05",
    "b05": "B05",
    "rededge2": "B06",
    "b06": "B06",
    "rededge3": "B07",
    "b07": "B07",
    "nir": "B08",
    "b08": "B08",
    "nir08": "B8A",
    "b8a": "B8A",
    "nir09": "B09",
    "b09": "B09",
    "cirrus": "B10",
    "b10": "B10",
    "swir16": "B11",
    "b11": "B11",
    "swir22": "B12",
    "b12": "B12",
}

DEFAULT_S2_GSD_METERS: dict[str, float] = {
    "B01": 60.0,
    "B02": 10.0,
    "B03": 10.0,
    "B04": 10.0,
    "B05": 20.0,
    "B06": 20.0,
    "B07": 20.0,
    "B08": 10.0,
    "B8A": 20.0,
    "B09": 60.0,
    "B10": 60.0,
    "B11": 20.0,
    "B12": 20.0,
}


def _resolve_public_https_href(href: str) -> str:
    """Resolve verified public HTTPS URLs for Sentinel-2 L1C S3 tile URIs."""
    if href.startswith("s3://sentinel-s2-l1c/"):
        path = href[len("s3://sentinel-s2-l1c/") :]
        return f"https://sentinel-s2-l1c.s3.amazonaws.com/{path}"
    return href


def _protocol_of(href: str) -> str:
    parsed = urlparse(href)
    return (parsed.scheme or "unknown").lower()


def _is_public_https(href: str) -> bool:
    return _protocol_of(href) in ("https", "http")


def parse_scene_assets(
    raw_assets: dict[str, Any] | None,
    *,
    processing_level: str,
    processing_baseline: str | None = None,
) -> tuple[
    dict[str, SceneAssetInfo],
    ScenePreviewInfo,
    list[str],
    list[str],
    bool,
    BandCompatibilitySchema,
]:
    """Parse raw STAC assets into typed metadata and audit compatibility with locked 13-band model."""
    assets_in = raw_assets if isinstance(raw_assets, dict) else {}
    parsed_assets: dict[str, SceneAssetInfo] = {}
    found_bands: set[str] = set()
    spectral_protocols: list[str] = []

    thumbnail_url: str | None = None
    thumbnail_type: str | None = None
    visual_url: str | None = None
    has_scl = False

    for key, asset_obj in assets_in.items():
        if not isinstance(asset_obj, dict):
            continue
        raw_href = asset_obj.get("href")
        if not raw_href or not isinstance(raw_href, str):
            continue

        href = _resolve_public_https_href(raw_href)

        key_lower = key.lower()
        # Skip redundant *-jp2 mirror keys if a primary COG asset exists
        if key_lower.endswith("-jp2") and key_lower[:-4] in {k.lower() for k in assets_in}:
            continue

        band_name = STAC_ASSET_KEY_TO_S2_BAND.get(key_lower)
        protocol = _protocol_of(href)
        is_https = _is_public_https(href)

        raster_bands = asset_obj.get("raster:bands")
        first_rb = raster_bands[0] if isinstance(raster_bands, list) and raster_bands and isinstance(raster_bands[0], dict) else {}

        gsd = asset_obj.get("gsd") or first_rb.get("spatial_resolution")
        if gsd is None and band_name:
            gsd = DEFAULT_S2_GSD_METERS.get(band_name)

        roles_raw = asset_obj.get("roles")
        roles = [str(r) for r in roles_raw] if isinstance(roles_raw, list) else []

        info = SceneAssetInfo(
            key=key,
            band_name=band_name,
            title=asset_obj.get("title"),
            href=href,
            media_type=asset_obj.get("type"),
            gsd_meters=float(gsd) if gsd is not None else None,
            protocol=protocol,
            public_https=is_https,
            roles=roles,
            scale=float(first_rb["scale"]) if first_rb.get("scale") is not None else None,
            offset=float(first_rb["offset"]) if first_rb.get("offset") is not None else None,
            nodata=first_rb.get("nodata"),
        )

        # Keep spectral bands, visual/thumbnail/preview, and SCL
        if band_name or key_lower in ("thumbnail", "preview", "visual", "scl", "granule_metadata"):
            parsed_assets[key] = info

        if band_name:
            found_bands.add(band_name)
            spectral_protocols.append(protocol)

        if key_lower == "scl":
            has_scl = True
        elif key_lower in ("thumbnail", "preview") and is_https:
            # Prefer explicit 'thumbnail' over 'preview'
            if key_lower == "thumbnail" or thumbnail_url is None:
                thumbnail_url = href
                thumbnail_type = asset_obj.get("type")
        elif key_lower == "visual":
            visual_url = href

    ordered_available = [b for b in S2_BAND_NAMES if b in found_bands]
    ordered_missing = [b for b in S2_BAND_NAMES if b not in found_bands]

    # Sentinel-2 L1C public AWS tile directories publish preview.jpg alongside band JP2s
    if thumbnail_url is None:
        sample_l1c_href = next(
            (
                a.href
                for a in parsed_assets.values()
                if a.href.startswith("https://sentinel-s2-l1c.s3.amazonaws.com/tiles/")
            ),
            None,
        )
        if sample_l1c_href:
            tile_base = sample_l1c_href.rsplit("/", 1)[0]
            thumbnail_url = f"{tile_base}/preview.jpg"
            thumbnail_type = "image/jpeg"

    preview = ScenePreviewInfo(
        thumbnail_url=thumbnail_url,
        visual_url=visual_url,
        preview_available=bool(thumbnail_url),
        media_type=thumbnail_type,
    )

    compat_report = SegmentationInferenceService.check_scene_compatibility(
        available_bands=ordered_available,
        processing_level=processing_level,
        processing_baseline=processing_baseline,
        asset_protocols=spectral_protocols,
    )
    compat_schema = BandCompatibilitySchema(
        compatible=compat_report.compatible,
        ready_for_real_inference=compat_report.ready_for_real_inference,
        processing_level=compat_report.processing_level,
        processing_baseline=compat_report.processing_baseline,
        expected_bands=list(compat_report.expected_bands),
        available_bands=list(compat_report.available_bands),
        missing_bands=list(compat_report.missing_bands),
        has_radiometric_offset=compat_report.has_radiometric_offset,
        blockers=list(compat_report.blockers),
        warnings=list(compat_report.warnings),
        recommended_action=compat_report.recommended_action,
    )

    return parsed_assets, preview, ordered_available, ordered_missing, has_scl, compat_schema
