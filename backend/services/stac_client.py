"""Real Sentinel-2 STAC catalog integration (Element84 Earth Search v1)."""

from __future__ import annotations

from datetime import date, datetime
import logging
from typing import Any

import httpx

from backend.core.config import Settings, get_settings
from backend.schemas.stac import (
    CollectionInfo,
    SceneResult,
    SceneSearchRequest,
    SceneSearchResponse,
    SortOption,
)
from backend.services.aoi_validation import validate_aoi_geometry
from backend.services.asset_handler import parse_scene_assets

logger = logging.getLogger("satquery.stac")

PROVIDER_NAME = "Element84 Earth Search v1"

SUPPORTED_COLLECTIONS: dict[str, CollectionInfo] = {
    "sentinel-2-l2a": CollectionInfo(
        id="sentinel-2-l2a",
        title="Sentinel-2 Level-2A (COGs)",
        processing_level="L2A",
        band_count=12,
        has_b10_cirrus=False,
        public_https_cogs=True,
        has_scl_mask=True,
        notes=(
            "Public, no-auth HTTPS Cloud-Optimized GeoTIFFs with RGB thumbnails and SCL cloud masks. "
            "Missing B10 Cirrus band (12 bands); gated from locked 13-band L1C model."
        ),
    ),
    "sentinel-2-c1-l2a": CollectionInfo(
        id="sentinel-2-c1-l2a",
        title="Sentinel-2 Collection 1 Level-2A (COGs)",
        processing_level="L2A",
        band_count=12,
        has_b10_cirrus=False,
        public_https_cogs=True,
        has_scl_mask=True,
        notes=(
            "Harmonized ESA Collection 1 Level-2A public COGs with SCL masks and PVI previews. "
            "Missing B10 Cirrus band (12 bands); gated from locked 13-band L1C model."
        ),
    ),
    "sentinel-2-l1c": CollectionInfo(
        id="sentinel-2-l1c",
        title="Sentinel-2 Level-1C (TOA, 13 bands · AI Ready)",
        processing_level="L1C",
        band_count=13,
        has_b10_cirrus=True,
        public_https_cogs=True,
        has_scl_mask=False,
        notes=(
            "Scientifically compatible with the locked MS13 U-Net: includes all 13 L1C TOA "
            "bands (B01–B12 including B10 Cirrus) via public HTTPS mirrors + PB04.00 offset harmonization."
        ),
    ),
}


class STACServiceError(RuntimeError):
    """Base error for STAC catalogue integration."""


class STACProviderError(STACServiceError):
    """Raised when the upstream STAC provider returns an HTTP or malformed payload error."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class STACNetworkError(STACServiceError):
    """Raised on network timeouts, DNS failures, or connection drops."""


class STACNotFoundError(STACServiceError):
    """Raised when a requested scene ID or collection does not exist."""


def infer_processing_level(collection: str, properties: dict[str, Any]) -> str:
    """Infer Sentinel-2 product level (L2A or L1C) from STAC properties/collection."""
    proc = properties.get("s2:product_type") or properties.get("processing:level")
    if isinstance(proc, str):
        upper = proc.upper()
        if "L2A" in upper:
            return "L2A"
        if "L1C" in upper:
            return "L1C"
    col_lower = collection.lower()
    if "l2a" in col_lower:
        return "L2A"
    if "l1c" in col_lower:
        return "L1C"
    return "UNKNOWN"


def build_stac_search_payload(
    *,
    aoi_geojson: dict[str, Any],
    start_date: date,
    end_date: date,
    max_cloud_cover: float,
    collection: str,
    limit: int,
) -> dict[str, Any]:
    """Construct a standards-compliant STAC API /search POST payload."""
    datetime_range = (
        f"{start_date.isoformat()}T00:00:00Z/{end_date.isoformat()}T23:59:59Z"
    )
    return {
        "collections": [collection],
        "intersects": aoi_geojson,
        "datetime": datetime_range,
        "query": {
            "eo:cloud_cover": {
                "lte": round(float(max_cloud_cover), 2),
            }
        },
        "limit": int(limit),
        "sortby": [{"field": "properties.datetime", "direction": "desc"}],
    }


def _extract_epsg(properties: dict[str, Any]) -> int | None:
    epsg = properties.get("proj:epsg")
    if isinstance(epsg, int):
        return epsg
    proj_code = properties.get("proj:code")
    if isinstance(proj_code, str) and ":" in proj_code:
        try:
            return int(proj_code.split(":")[-1])
        except ValueError:
            return None
    return None


def _extract_mgrs_tile(properties: dict[str, Any]) -> str | None:
    grid_code = properties.get("grid:code")
    if isinstance(grid_code, str) and grid_code:
        return grid_code.replace("MGRS-", "")
    utm = properties.get("mgrs:utm_zone")
    lat = properties.get("mgrs:latitude_band")
    sq = properties.get("mgrs:grid_square")
    if utm is not None and lat and sq:
        return f"{utm}{lat}{sq}"
    return None


def parse_stac_item(
    feature: dict[str, Any],
    *,
    default_collection: str,
    provider: str = PROVIDER_NAME,
) -> SceneResult:
    """Parse a raw STAC Feature dict into a strongly-typed SceneResult."""
    scene_id = str(feature.get("id") or "").strip()
    if not scene_id:
        raise STACProviderError("Malformed STAC feature missing required 'id' field.")

    collection = str(feature.get("collection") or default_collection)
    props = feature.get("properties")
    if not isinstance(props, dict):
        props = {}

    raw_dt = str(props.get("datetime") or "")
    acq_date = raw_dt[:10] if len(raw_dt) >= 10 else "unknown"

    cloud_raw = props.get("eo:cloud_cover")
    cloud_cover = round(float(cloud_raw), 2) if isinstance(cloud_raw, (int, float)) else None

    processing_level = infer_processing_level(collection, props)
    baseline_raw = props.get("s2:processing_baseline")
    processing_baseline = str(baseline_raw) if baseline_raw is not None else None
    product_uri_raw = props.get("s2:product_uri")
    product_uri = str(product_uri_raw) if product_uri_raw else None

    assets, preview, avail_bands, missing_bands, has_scl, compat = parse_scene_assets(
        feature.get("assets"),
        processing_level=processing_level,
        processing_baseline=processing_baseline,
    )

    self_link: str | None = None
    for link in feature.get("links") or []:
        if isinstance(link, dict) and link.get("rel") == "self" and link.get("href"):
            self_link = str(link["href"])
            break

    bbox = feature.get("bbox")
    parsed_bbox = (
        [float(v) for v in bbox[:4]]
        if isinstance(bbox, list) and len(bbox) >= 4
        else None
    )

    return SceneResult(
        scene_id=scene_id,
        collection=collection,
        provider=provider,
        acquisition_datetime=raw_dt,
        acquisition_date=acq_date,
        cloud_cover=cloud_cover,
        platform=str(props["platform"]) if props.get("platform") else None,
        constellation=str(props["constellation"]) if props.get("constellation") else None,
        mgrs_tile=_extract_mgrs_tile(props),
        epsg=_extract_epsg(props),
        processing_level=processing_level,
        processing_baseline=processing_baseline,
        product_uri=product_uri,
        bbox=parsed_bbox,
        geometry=feature.get("geometry") if isinstance(feature.get("geometry"), dict) else None,
        preview=preview,
        available_spectral_bands=avail_bands,
        missing_model_bands=missing_bands,
        has_scl_mask=has_scl,
        asset_count=len(assets),
        assets=assets,
        compatibility=compat,
        stac_item_url=self_link,
    )


def _timestamp_of(iso_str: str) -> float:
    if not iso_str:
        return 0.0
    try:
        return datetime.fromisoformat(iso_str.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def sort_scenes(scenes: list[SceneResult], sort_by: SortOption) -> list[SceneResult]:
    """Deterministically sort STAC scenes by cloud cover, recency, or balanced score."""
    if sort_by == "cloud_asc":
        return sorted(
            scenes,
            key=lambda s: (
                s.cloud_cover if s.cloud_cover is not None else 101.0,
                -_timestamp_of(s.acquisition_datetime),
                s.scene_id,
            ),
        )
    if sort_by == "date_desc":
        return sorted(
            scenes,
            key=lambda s: (
                -_timestamp_of(s.acquisition_datetime),
                s.cloud_cover if s.cloud_cover is not None else 101.0,
                s.scene_id,
            ),
        )
    if sort_by == "date_asc":
        return sorted(
            scenes,
            key=lambda s: (
                _timestamp_of(s.acquisition_datetime),
                s.cloud_cover if s.cloud_cover is not None else 101.0,
                s.scene_id,
            ),
        )

    # "balanced": prefer low cloud cover AND recent imagery (cloud_cover + slight age penalty)
    if not scenes:
        return []
    max_ts = max(_timestamp_of(s.acquisition_datetime) for s in scenes)

    def balanced_key(s: SceneResult) -> tuple[float, float, str]:
        cloud = s.cloud_cover if s.cloud_cover is not None else 100.0
        age_days = max(0.0, (max_ts - _timestamp_of(s.acquisition_datetime)) / 86400.0)
        # 10% cloud cover penalty equals ~30 days older
        score = cloud + (age_days / 3.0)
        return (score, cloud, s.scene_id)

    return sorted(scenes, key=balanced_key)


class STACClient:
    """HTTP client querying real Element84 Earth Search v1 STAC endpoints."""

    def __init__(
        self,
        settings: Settings | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._http_client = http_client

    def list_collections(self) -> list[CollectionInfo]:
        return [
            SUPPORTED_COLLECTIONS[cid]
            for cid in self.settings.stac_supported_collections
            if cid in SUPPORTED_COLLECTIONS
        ]

    def _post_json(self, url: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            if self._http_client is not None:
                resp = self._http_client.post(
                    url, json=payload, timeout=self.settings.stac_timeout_seconds
                )
            else:
                with httpx.Client(timeout=self.settings.stac_timeout_seconds) as client:
                    resp = client.post(url, json=payload)
        except httpx.TimeoutException as exc:
            raise STACNetworkError(
                f"STAC provider timed out after {self.settings.stac_timeout_seconds}s: {url}"
            ) from exc
        except httpx.RequestError as exc:
            raise STACNetworkError(f"Failed to connect to STAC provider ({url}): {exc}") from exc

        if resp.status_code >= 400:
            snippet = resp.text[:250].strip()
            raise STACProviderError(
                f"STAC provider returned HTTP {resp.status_code}: {snippet}",
                status_code=resp.status_code,
            )

        try:
            data = resp.json()
        except ValueError as exc:
            raise STACProviderError("STAC provider returned non-JSON response.") from exc

        if not isinstance(data, dict):
            raise STACProviderError("STAC provider returned unexpected JSON root type.")
        return data

    def _get_json(self, url: str) -> dict[str, Any]:
        try:
            if self._http_client is not None:
                resp = self._http_client.get(url, timeout=self.settings.stac_timeout_seconds)
            else:
                with httpx.Client(timeout=self.settings.stac_timeout_seconds) as client:
                    resp = client.get(url)
        except httpx.TimeoutException as exc:
            raise STACNetworkError(
                f"STAC provider timed out after {self.settings.stac_timeout_seconds}s: {url}"
            ) from exc
        except httpx.RequestError as exc:
            raise STACNetworkError(f"Failed to connect to STAC provider ({url}): {exc}") from exc

        if resp.status_code == 404:
            raise STACNotFoundError(f"STAC resource not found: {url}")
        if resp.status_code >= 400:
            raise STACProviderError(
                f"STAC provider returned HTTP {resp.status_code}: {resp.text[:250].strip()}",
                status_code=resp.status_code,
            )

        try:
            data = resp.json()
        except ValueError as exc:
            raise STACProviderError("STAC provider returned non-JSON response.") from exc

        if not isinstance(data, dict):
            raise STACProviderError("STAC provider returned unexpected JSON root type.")
        return data

    def search_scenes(self, request: SceneSearchRequest) -> SceneSearchResponse:
        """Validate AOI, execute live STAC search, normalize assets, and sort results."""
        if request.collection not in self.settings.stac_supported_collections:
            raise ValueError(
                f"Unsupported collection '{request.collection}'. Supported collections: "
                f"{', '.join(self.settings.stac_supported_collections)}."
            )

        normalized_aoi, aoi_metrics = validate_aoi_geometry(
            request.aoi,
            min_area_km2=self.settings.aoi_min_area_km2,
            max_area_km2=self.settings.aoi_max_area_km2,
            max_vertices=self.settings.aoi_max_vertices,
        )

        payload = build_stac_search_payload(
            aoi_geojson=normalized_aoi,
            start_date=request.start_date,
            end_date=request.end_date,
            max_cloud_cover=request.max_cloud_cover,
            collection=request.collection,
            limit=min(request.limit, self.settings.stac_max_limit),
        )

        search_url = f"{self.settings.stac_api_url.rstrip('/')}/search"
        logger.info(
            "Executing live STAC search: collection=%s dates=%s..%s max_cloud=%.1f area=%.2fkm2",
            request.collection,
            request.start_date,
            request.end_date,
            request.max_cloud_cover,
            aoi_metrics.area_km2,
        )
        raw_response = self._post_json(search_url, payload)

        features = raw_response.get("features")
        if not isinstance(features, list):
            raise STACProviderError("STAC response missing 'features' list.")

        scenes: list[SceneResult] = []
        warnings: list[str] = []
        for idx, feat in enumerate(features):
            if not isinstance(feat, dict):
                warnings.append(f"Skipped malformed feature at index {idx}.")
                continue
            try:
                scenes.append(parse_stac_item(feat, default_collection=request.collection))
            except Exception as exc:
                logger.warning("Failed to parse STAC feature index %d: %s", idx, exc)
                warnings.append(f"Skipped unparseable scene at index {idx}: {exc}")

        sorted_scenes = sort_scenes(scenes, request.sort_by)

        total_matched = raw_response.get("numberMatched")
        if total_matched is None and isinstance(raw_response.get("context"), dict):
            total_matched = raw_response["context"].get("matched")

        if not sorted_scenes:
            warnings.append(
                "No Sentinel-2 scenes matched your AOI, date range, and cloud-cover threshold. "
                "Try expanding the date window or increasing maximum cloud cover."
            )

        return SceneSearchResponse(
            provider=PROVIDER_NAME,
            stac_api_url=self.settings.stac_api_url,
            collection=request.collection,
            aoi_metrics=aoi_metrics,
            query={
                "start_date": request.start_date.isoformat(),
                "end_date": request.end_date.isoformat(),
                "max_cloud_cover": request.max_cloud_cover,
                "limit": request.limit,
                "sort_by": request.sort_by,
            },
            total_matched=int(total_matched) if isinstance(total_matched, int) else None,
            returned_count=len(sorted_scenes),
            scenes=sorted_scenes,
            warnings=warnings,
        )

    def get_scene(self, collection: str, scene_id: str) -> SceneResult:
        """Fetch and normalize a single STAC item by collection and scene ID."""
        if collection not in self.settings.stac_supported_collections:
            raise ValueError(
                f"Unsupported collection '{collection}'. Supported collections: "
                f"{', '.join(self.settings.stac_supported_collections)}."
            )
        item_url = (
            f"{self.settings.stac_api_url.rstrip('/')}/collections/"
            f"{collection}/items/{scene_id}"
        )
        raw_item = self._get_json(item_url)
        return parse_stac_item(raw_item, default_collection=collection)
