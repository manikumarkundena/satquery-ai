"""Live Sentinel-1 SAR STAC client (Microsoft Planetary Computer sentinel-1-rtc).

Uses Microsoft Planetary Computer's public STAC API and anonymous SAS signing endpoint
(no paid API keys required). Explicitly rejects incompatible products (e.g. non-RTC
unprojected raw GRD or scenes missing VV/VH polarizations) with actionable diagnostics.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

import httpx

from backend.core.config import Settings, get_settings
from backend.schemas.multimodal import (
    SARAssetInfo,
    SARSceneResult,
    SARSearchRequest,
    SARSearchResponse,
)
from backend.services.aoi_validation import validate_aoi_geometry

logger = logging.getLogger("satquery.sar.stac")


class SARProviderError(RuntimeError):
    """Raised when the Sentinel-1 STAC or SAS signing service fails or is unreachable."""


class SARCompatibilityError(ValueError):
    """Raised when a Sentinel-1 scene lacks compatible RTC assets or required polarizations."""


class Sentinel1STACClient:
    """Client for public Sentinel-1 RTC discovery and SAS asset signing."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._lock = threading.Lock()
        self._http: httpx.Client | None = None
        # SAS token short-lived cache: href -> (signed_href, expires_ts)
        self._sas_cache: dict[str, tuple[str, float]] = {}

    def _client(self) -> httpx.Client:
        if self._http is None:
            with self._lock:
                if self._http is None:
                    self._http = httpx.Client(
                        timeout=self.settings.s1_timeout_seconds,
                        follow_redirects=True,
                        limits=httpx.Limits(max_connections=12, max_keepalive_connections=6),
                    )
        return self._http

    def sign_asset_href(self, href: str) -> str:
        """Sign a Planetary Computer Azure Blob asset URL via anonymous SAS endpoint."""
        if "blob.core.windows.net" not in href:
            return href
        now = time.time()
        with self._lock:
            cached = self._sas_cache.get(href)
            if cached and cached[1] > now + 60.0:
                return cached[0]

        try:
            resp = self._client().get(
                self.settings.s1_sign_api_url,
                params={"href": href},
            )
            resp.raise_for_status()
            signed = resp.json().get("href")
            if not signed:
                raise SARProviderError("Planetary Computer SAS signing returned no href.")
            # SAS tokens remain valid ~45-60 min; cache conservatively for 20 min
            with self._lock:
                self._sas_cache[href] = (signed, now + 1200.0)
            return signed
        except httpx.HTTPError as exc:
            raise SARProviderError(
                f"Failed to sign Sentinel-1 RTC asset URL via Planetary Computer SAS: {exc}"
            ) from exc

    @staticmethod
    def _parse_feature(feat: dict[str, Any], collection: str) -> SARSceneResult:
        props = feat.get("properties") or {}
        dt_str = str(props.get("datetime") or "")
        acq_date = dt_str[:10] if len(dt_str) >= 10 else dt_str
        pols = [str(p).upper() for p in (props.get("sar:polarizations") or [])]

        raw_assets = feat.get("assets") or {}
        parsed_assets: dict[str, SARAssetInfo] = {}
        for pol_key in ("vv", "vh", "hh", "hv"):
            a = raw_assets.get(pol_key)
            if not isinstance(a, dict) or not a.get("href"):
                continue
            rb = (a.get("raster:bands") or [{}])[0] if isinstance(a.get("raster:bands"), list) else {}
            parsed_assets[pol_key] = SARAssetInfo(
                key=pol_key,
                polarization=pol_key.upper(),
                href=str(a["href"]),
                media_type=a.get("type"),
                spatial_resolution_m=float(rb["spatial_resolution"])
                if rb.get("spatial_resolution") is not None
                else 10.0,
                nodata=rb.get("nodata", -32768.0),
                data_type=rb.get("data_type", "float32"),
                requires_sas_signing="blob.core.windows.net" in str(a["href"]),
            )

        crs = props.get("proj:code") or (
            f"EPSG:{props['proj:epsg']}" if props.get("proj:epsg") else None
        )
        notes: list[str] = []
        compatible = True

        if collection != "sentinel-1-rtc":
            compatible = False
            notes.append(
                f"Collection '{collection}' is not Radiometrically Terrain Corrected (RTC); "
                "use 'sentinel-1-rtc' for projected 10 m gamma0 backscatter analysis."
            )
        if not crs:
            compatible = False
            notes.append("Scene lacks projected CRS metadata (proj:code / proj:epsg).")
        if "vv" not in parsed_assets and "vh" not in parsed_assets:
            compatible = False
            notes.append(
                f"Scene does not contain VV or VH backscatter assets (available: {list(parsed_assets.keys()) or 'none'})."
            )
        elif "vv" in parsed_assets and "vh" not in parsed_assets:
            notes.append(
                "Single-polarization VV only (VH absent); VV/VH cross-pol ratio and volume-scattering metrics will be unavailable."
            )
        elif "vh" in parsed_assets and "vv" not in parsed_assets:
            notes.append(
                "Single-polarization VH only (VV absent); VV/VH ratio will be unavailable."
            )
        else:
            notes.append(
                "Dual-polarization IW GRD-RTC (VV + VH gamma0 linear power float32 @ 10 m UTM). Ready for live SAR and optical-SAR evidence analysis."
            )

        bbox = feat.get("bbox") or [0.0, 0.0, 0.0, 0.0]
        return SARSceneResult(
            scene_id=str(feat.get("id") or ""),
            collection=str(feat.get("collection") or collection),
            platform=props.get("platform"),
            acquisition_datetime=dt_str,
            acquisition_date=acq_date,
            orbit_direction=props.get("sat:orbit_state"),
            relative_orbit=props.get("sat:relative_orbit"),
            absolute_orbit=props.get("sat:absolute_orbit"),
            instrument_mode=props.get("sar:instrument_mode"),
            product_type=props.get("sar:product_type"),
            calibration_type=(
                "RTC gamma0 linear power (float32, 10*log10 -> dB)"
                if collection == "sentinel-1-rtc"
                else "Unprojected raw GRD DN (incompatible for direct terrain-corrected dB)"
            ),
            polarizations=pols or [k.upper() for k in parsed_assets.keys()],
            crs=crs,
            pixel_spacing_m=float(props.get("sar:pixel_spacing_range") or 10.0),
            bbox=[float(x) for x in bbox[:4]],
            footprint=feat.get("geometry"),
            assets=parsed_assets,
            compatible_for_rtc_analysis=compatible,
            compatibility_notes=notes,
        )

    def search_scenes(self, request: SARSearchRequest) -> SARSearchResponse:
        """Search live Sentinel-1 SAR scenes intersecting an AOI and date range."""
        normalized_aoi, metrics = validate_aoi_geometry(
            request.aoi,
            min_area_km2=self.settings.aoi_min_area_km2,
            max_area_km2=self.settings.aoi_max_area_km2,
            max_vertices=self.settings.aoi_max_vertices,
        )
        if request.collection not in ("sentinel-1-rtc", "sentinel-1-grd"):
            raise SARCompatibilityError(
                f"Unsupported Sentinel-1 collection '{request.collection}'. "
                "Supported collections: 'sentinel-1-rtc' (recommended RTC) or 'sentinel-1-grd'."
            )

        dt_range = f"{request.start_date.isoformat()}T00:00:00Z/{request.end_date.isoformat()}T23:59:59Z"
        payload: dict[str, Any] = {
            "collections": [request.collection],
            "intersects": normalized_aoi,
            "datetime": dt_range,
            "limit": min(request.limit * 2, 50),
        }
        if request.orbit_direction != "any":
            payload["query"] = {
                "sat:orbit_state": {"eq": request.orbit_direction}
            }

        search_url = f"{self.settings.s1_stac_api_url.rstrip('/')}/search"
        try:
            resp = self._client().post(search_url, json=payload)
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPError as exc:
            raise SARProviderError(
                f"Sentinel-1 STAC search failed ({search_url}): {exc}"
            ) from exc

        features = data.get("features") or []
        parsed = [self._parse_feature(f, request.collection) for f in features]

        # Apply polarization filter if requested
        if request.polarization_filter == "VV+VH":
            parsed = [s for s in parsed if "vv" in s.assets and "vh" in s.assets]
        elif request.polarization_filter == "VV":
            parsed = [s for s in parsed if "vv" in s.assets]
        elif request.polarization_filter == "VH":
            parsed = [s for s in parsed if "vh" in s.assets]

        # Sort most recent first, preferring dual-pol RTC compatible scenes
        parsed.sort(
            key=lambda s: (
                1 if s.compatible_for_rtc_analysis else 0,
                1 if ("vv" in s.assets and "vh" in s.assets) else 0,
                s.acquisition_datetime,
            ),
            reverse=True,
        )
        limited = parsed[: request.limit]

        warnings: list[str] = []
        if not limited:
            warnings.append(
                f"No Sentinel-1 {request.collection} scenes matched this AOI and date range ({dt_range})."
            )
        if request.collection != "sentinel-1-rtc":
            warnings.append(
                "Collection 'sentinel-1-grd' lacks radiometric terrain correction and projected CRS. "
                "Switch to 'sentinel-1-rtc' for calibrated 10 m UTM backscatter analysis."
            )

        return SARSearchResponse(
            provider="Microsoft Planetary Computer STAC",
            stac_api_url=self.settings.s1_stac_api_url,
            collection=request.collection,
            query_datetime=dt_range,
            aoi_area_km2=metrics.area_km2,
            aoi_bbox=list(metrics.bbox),
            matched_count=len(parsed),
            returned_count=len(limited),
            scenes=limited,
            warnings=warnings,
        )

    def get_scene(self, collection: str, scene_id: str) -> SARSceneResult:
        """Fetch a single Sentinel-1 STAC item by collection and ID."""
        if collection not in ("sentinel-1-rtc", "sentinel-1-grd"):
            raise SARCompatibilityError(
                f"Unsupported Sentinel-1 collection '{collection}'."
            )
        url = f"{self.settings.s1_stac_api_url.rstrip('/')}/collections/{collection}/items/{scene_id}"
        try:
            resp = self._client().get(url)
            if resp.status_code == 404:
                raise SARCompatibilityError(
                    f"Sentinel-1 scene '{scene_id}' was not found in collection '{collection}'."
                )
            resp.raise_for_status()
            feat = resp.json()
        except httpx.HTTPError as exc:
            raise SARProviderError(
                f"Failed to retrieve Sentinel-1 scene '{scene_id}': {exc}"
            ) from exc
        return self._parse_feature(feat, collection)
