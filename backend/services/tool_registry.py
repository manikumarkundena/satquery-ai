"""Modular registry of deterministic geospatial analysis tools for SatQuery AI."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import logging
from typing import Any, Callable

from backend.schemas.analysis import AnalysisRunRequest, AnalysisRunResponse
from backend.schemas.aoi import GeoJSONPolygonGeometry
from backend.schemas.intelligence import (
    SpectralIndexRequest,
    SpectralIndexResponse,
    SpectralIndexType,
    TemporalCompareRequest,
    TemporalCompareResponse,
)
from backend.schemas.multimodal import (
    MultimodalFusionRequest,
    MultimodalFusionResponse,
    SARAnalysisRequest,
    SARAnalysisResponse,
    SARSearchRequest,
    SARSearchResponse,
)
from backend.schemas.stac import SceneSearchRequest, SceneSearchResponse
from backend.services.inference_service import (
    BackendInferenceService,
    get_inference_service,
)
from backend.services.multimodal_fusion import MultimodalFusionService
from backend.services.repository import get_analysis_record
from backend.services.sar_analysis import SARAnalysisService
from backend.services.sar_client import Sentinel1STACClient
from backend.services.spectral_indices import SpectralIndexService
from backend.services.stac_client import STACClient
from backend.services.temporal_change import TemporalChangeService
from ml.datasets.dfc2020_spec import CLASS_NAMES

logger = logging.getLogger("satquery.tools.registry")


@dataclass(frozen=True)
class RegisteredTool:
    name: str
    description: str
    handler: Callable[..., Any]


class GeospatialToolRegistry:
    """Deterministic geospatial tool registry with explicit provenance and units."""

    def __init__(
        self,
        stac_client: STACClient | None = None,
        inference_service: BackendInferenceService | None = None,
    ) -> None:
        self.stac_client = stac_client or STACClient()
        self.sar_client = Sentinel1STACClient()
        self.inference_service = inference_service or get_inference_service()
        self.spectral_service = SpectralIndexService()
        self.temporal_service = TemporalChangeService(self.inference_service)
        self.sar_service = SARAnalysisService()
        self.fusion_service = MultimodalFusionService(self.inference_service, self.sar_service)
        self._tools: dict[str, RegisteredTool] = {
            "discover_scenes": RegisteredTool(
                name="discover_scenes",
                description="Query live Element84 Earth Search v1 Sentinel-2 STAC catalog for an AOI and date window.",
                handler=self.discover_scenes,
            ),
            "discover_sar_scenes": RegisteredTool(
                name="discover_sar_scenes",
                description="Query live Microsoft Planetary Computer Sentinel-1 RTC SAR catalog for an AOI and date window.",
                handler=self.discover_sar_scenes,
            ),
            "run_landcover_segmentation": RegisteredTool(
                name="run_landcover_segmentation",
                description="Acquire compatible 13-band L1C assets and execute (or reuse) locked MS13 U-Net segmentation.",
                handler=self.run_landcover_segmentation,
            ),
            "get_class_area_statistics": RegisteredTool(
                name="get_class_area_statistics",
                description="Extract exact metric area (km², ha, %) and generate single-class highlight overlay from a persisted analysis.",
                handler=self.get_class_area_statistics,
            ),
            "compute_spectral_index": RegisteredTool(
                name="compute_spectral_index",
                description="Compute deterministic NDVI, NDWI, or NDBI from harmonized real Sentinel-2 reflectance bands.",
                handler=self.compute_spectral_index,
            ),
            "assess_scene_quality": RegisteredTool(
                name="assess_scene_quality",
                description="Assess cloud coverage, valid/excluded AOI pixels, radiometric baseline, and model limitations.",
                handler=self.assess_scene_quality,
            ),
            "compare_temporal_landcover": RegisteredTool(
                name="compare_temporal_landcover",
                description="Compare predicted land cover between two compatible L1C dates with confidence separation and ΔNDVI/ΔNDWI/ΔNDBI spectral corroboration.",
                handler=self.compare_temporal_landcover,
            ),
            "run_sar_backscatter_analysis": RegisteredTool(
                name="run_sar_backscatter_analysis",
                description="Acquire Sentinel-1 RTC VV/VH backscatter over an AOI, compute calibrated gamma0 dB statistics and VV/VH ratio, and generate georeferenced SAR overlays.",
                handler=self.run_sar_backscatter_analysis,
            ),
            "run_optical_sar_fusion": RegisteredTool(
                name="run_optical_sar_fusion",
                description="Co-register Sentinel-2 optical segmentation/indices with Sentinel-1 RTC SAR backscatter on a common 10 m UTM grid for evidence-level cross-sensor comparison (water, vegetation, built-up).",
                handler=self.run_optical_sar_fusion,
            ),
        }

    def list_tools(self) -> list[dict[str, str]]:
        return [{"name": t.name, "description": t.description} for t in self._tools.values()]

    def get_llm_tool_schemas(self) -> list[dict[str, Any]]:
        """Return JSON-Schema tool declarations for OpenAI/Gemini/Anthropic function calling."""
        return [
            {
                "name": "discover_scenes",
                "description": self._tools["discover_scenes"].description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "start_date": {"type": "string", "description": "ISO YYYY-MM-DD"},
                        "end_date": {"type": "string", "description": "ISO YYYY-MM-DD"},
                        "max_cloud_cover": {"type": "number", "description": "0 to 100"},
                    },
                },
            },
            {
                "name": "discover_sar_scenes",
                "description": self._tools["discover_sar_scenes"].description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "start_date": {"type": "string", "description": "ISO YYYY-MM-DD"},
                        "end_date": {"type": "string", "description": "ISO YYYY-MM-DD"},
                        "orbit_direction": {"type": "string", "enum": ["any", "ascending", "descending"]},
                    },
                },
            },
            {
                "name": "run_landcover_segmentation",
                "description": self._tools["run_landcover_segmentation"].description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "scene_id": {"type": "string"},
                    },
                },
            },
            {
                "name": "get_class_area_statistics",
                "description": self._tools["get_class_area_statistics"].description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "class_id": {"type": "integer", "minimum": 0, "maximum": 7},
                    },
                    "required": ["class_id"],
                },
            },
            {
                "name": "compute_spectral_index",
                "description": self._tools["compute_spectral_index"].description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "index_type": {"type": "string", "enum": ["NDVI", "NDWI", "NDBI"]},
                        "scene_id": {"type": "string"},
                    },
                    "required": ["index_type"],
                },
            },
            {
                "name": "assess_scene_quality",
                "description": self._tools["assess_scene_quality"].description,
                "parameters": {"type": "object", "properties": {}},
            },
            {
                "name": "compare_temporal_landcover",
                "description": self._tools["compare_temporal_landcover"].description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "before_scene_id": {"type": "string"},
                        "after_scene_id": {"type": "string"},
                        "focus": {"type": "string", "enum": ["general", "veg_to_builtup", "corroborated"]},
                    },
                },
            },
            {
                "name": "run_sar_backscatter_analysis",
                "description": self._tools["run_sar_backscatter_analysis"].description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "sar_scene_id": {"type": "string"},
                        "visualization_mode": {"type": "string", "enum": ["dual_pol_rgb", "vv_db", "vh_db", "vv_vh_ratio"]},
                    },
                },
            },
            {
                "name": "run_optical_sar_fusion",
                "description": self._tools["run_optical_sar_fusion"].description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "optical_scene_id": {"type": "string"},
                        "sar_scene_id": {"type": "string"},
                        "focus_domain": {"type": "string", "enum": ["all", "water", "vegetation", "built_up"]},
                    },
                },
            },
        ]

    def discover_scenes(
        self,
        *,
        aoi: GeoJSONPolygonGeometry,
        start_date: str | None = None,
        end_date: str | None = None,
        max_cloud_cover: float = 20.0,
        collection: str = "sentinel-2-l1c",
        limit: int = 15,
    ) -> SceneSearchResponse:
        today = date.today()
        d_end = date.fromisoformat(end_date) if end_date else today
        d_start = (
            date.fromisoformat(start_date)
            if start_date
            else (d_end - timedelta(days=365))
        )
        req = SceneSearchRequest(
            aoi=aoi,
            start_date=d_start,
            end_date=d_end,
            max_cloud_cover=max_cloud_cover,
            collection=collection,
            limit=limit,
            sort_by="cloud_asc",
        )
        return self.stac_client.search_scenes(req)

    def run_landcover_segmentation(
        self,
        *,
        scene_id: str,
        collection: str,
        aoi: GeoJSONPolygonGeometry,
        force_recompute: bool = False,
    ) -> AnalysisRunResponse:
        req = AnalysisRunRequest(
            scene_id=scene_id,
            collection=collection,
            aoi=aoi,
            force_recompute=force_recompute,
        )
        return self.inference_service.run_live_l1c_analysis(req, self.stac_client)

    def get_class_area_statistics(
        self,
        *,
        analysis_id: str,
        class_id: int,
    ) -> dict[str, Any]:
        record = get_analysis_record(analysis_id)
        if record is None:
            raise FileNotFoundError(f"Analysis record '{analysis_id}' not found.")
        stat = next((c for c in record.class_statistics if c.class_id == class_id), None)
        if stat is None:
            raise ValueError(f"Class ID {class_id} not found in analysis '{analysis_id}'.")

        _, corners, class_name = self.inference_service.get_or_create_class_highlight_png(
            analysis_id, class_id
        )
        highlight_url = (
            f"{self.inference_service.settings.api_prefix}/analysis/"
            f"{analysis_id}/highlight/{class_id}.png"
        )
        return {
            "analysis_id": record.analysis_id,
            "scene_id": record.scene_id,
            "acquisition_date": record.acquisition_date,
            "crs": record.crs,
            "class_id": stat.class_id,
            "class_name": class_name,
            "color_hex": stat.color_hex,
            "pixels": stat.pixels,
            "area_m2": stat.area_m2,
            "area_hectares": stat.area_hectares,
            "area_km2": stat.area_km2,
            "percentage_valid": stat.percentage_valid,
            "valid_area_km2": record.valid_area_km2,
            "highlight_overlay_url": highlight_url,
            "overlay_coordinates_wgs84": corners,
            "units": "km², hectares, % of valid cloud-free AOI",
            "disclaimer": record.prediction_disclaimer,
        }

    def compute_spectral_index(
        self,
        *,
        index_type: SpectralIndexType,
        scene_id: str,
        collection: str,
        aoi: GeoJSONPolygonGeometry,
        force_recompute: bool = False,
    ) -> SpectralIndexResponse:
        req = SpectralIndexRequest(
            index_type=index_type,
            scene_id=scene_id,
            collection=collection,
            aoi=aoi,
            force_recompute=force_recompute,
        )
        return self.spectral_service.compute_index(req, self.stac_client)

    def assess_scene_quality(
        self,
        *,
        scene_id: str,
        collection: str,
        analysis_id: str | None = None,
    ) -> dict[str, Any]:
        scene = self.stac_client.get_scene(collection, scene_id)
        record = get_analysis_record(analysis_id) if analysis_id else None

        result: dict[str, Any] = {
            "scene_id": scene.scene_id,
            "collection": scene.collection,
            "acquisition_date": scene.acquisition_date,
            "processing_level": scene.processing_level,
            "processing_baseline": scene.processing_baseline,
            "scene_wide_cloud_cover_pct": scene.cloud_cover,
            "available_bands_count": len(scene.available_spectral_bands),
            "missing_model_bands": scene.missing_model_bands,
            "model_compatible": scene.compatibility.ready_for_real_inference,
            "compatibility_blockers": scene.compatibility.blockers,
            "compatibility_warnings": scene.compatibility.warnings,
            "model_validation_miou_pct": 58.01,
            "model_limitations": [
                "Locked MS13 U-Net was trained on reprocessed DFC2020-S2 patches (all 3 splits sampled from the original DFC2020 test partition); independent global geographic generalization is not guaranteed.",
                "Per-class validation precision varies substantially: Water 99.4%, Forest 91.4%, Urban/Built-up 86.0%, Croplands 78.2%, Grassland 70.8%, Shrubland 47.7%, Barren 47.2%, Wetlands 39.8%.",
                "Sentinel-2 L1C is Top-of-Atmosphere reflectance without Sen2Cor atmospheric correction; haze, aerosols, and seasonal sun angles affect predictions.",
                "Predictions are statistical model outputs, NOT independently verified ground truth.",
            ],
        }
        if record is not None:
            pixel_area_m2 = record.pixel_resolution_m ** 2
            cloud_area_km2 = round((record.cloud_masked_pixels * pixel_area_m2) / 1_000_000.0, 6)
            total_aoi_px = record.valid_pixels + record.cloud_masked_pixels
            cloud_pct_aoi = (
                round(100.0 * record.cloud_masked_pixels / total_aoi_px, 2)
                if total_aoi_px > 0
                else 0.0
            )
            result.update(
                {
                    "analysis_id": record.analysis_id,
                    "aoi_valid_pixels": record.valid_pixels,
                    "aoi_valid_area_km2": record.valid_area_km2,
                    "aoi_cloud_masked_pixels": record.cloud_masked_pixels,
                    "aoi_cloud_masked_area_km2": cloud_area_km2,
                    "aoi_cloud_masked_pct": cloud_pct_aoi,
                    "aoi_ignored_pixels": record.ignored_pixels,
                    "cloud_mask_source": record.tensor_diagnostics.cloud_mask_source,
                    "radiometric_offset_source": record.tensor_diagnostics.radiometric_offset_source,
                    "quality_warnings": record.quality_warnings,
                }
            )
        return result

    def compare_temporal_landcover(
        self,
        *,
        before_scene_id: str,
        after_scene_id: str,
        collection: str,
        aoi: GeoJSONPolygonGeometry,
        force_recompute: bool = False,
    ) -> TemporalCompareResponse:
        req = TemporalCompareRequest(
            before_scene_id=before_scene_id,
            after_scene_id=after_scene_id,
            collection=collection,
            aoi=aoi,
            force_recompute=force_recompute,
        )
        return self.temporal_service.compare_dates(req, self.stac_client)

    def discover_sar_scenes(
        self,
        *,
        aoi: GeoJSONPolygonGeometry | dict[str, Any],
        start_date: str | None = None,
        end_date: str | None = None,
        orbit_direction: str = "any",
        collection: str = "sentinel-1-rtc",
        limit: int = 12,
    ) -> SARSearchResponse:
        today = date.today()
        d_end = date.fromisoformat(end_date) if end_date else today
        d_start = (
            date.fromisoformat(start_date)
            if start_date
            else (d_end - timedelta(days=180))
        )
        aoi_dict = aoi.model_dump() if hasattr(aoi, "model_dump") else aoi
        req = SARSearchRequest(
            aoi=aoi_dict,
            start_date=d_start,
            end_date=d_end,
            collection=collection,
            orbit_direction=orbit_direction,  # type: ignore[arg-type]
            limit=limit,
        )
        return self.sar_client.search_scenes(req)

    def run_sar_backscatter_analysis(
        self,
        *,
        scene_id: str,
        aoi: GeoJSONPolygonGeometry | dict[str, Any],
        collection: str = "sentinel-1-rtc",
        visualization_mode: str = "dual_pol_rgb",
        force_recompute: bool = False,
    ) -> SARAnalysisResponse:
        aoi_dict = aoi.model_dump() if hasattr(aoi, "model_dump") else aoi
        req = SARAnalysisRequest(
            scene_id=scene_id,
            collection=collection,
            aoi=aoi_dict,
            visualization_mode=visualization_mode,  # type: ignore[arg-type]
            force_recompute=force_recompute,
        )
        return self.sar_service.run_sar_analysis(req, self.sar_client)

    def run_optical_sar_fusion(
        self,
        *,
        optical_scene_id: str,
        sar_scene_id: str,
        aoi: GeoJSONPolygonGeometry | dict[str, Any],
        optical_collection: str = "sentinel-2-l1c",
        sar_collection: str = "sentinel-1-rtc",
        force_recompute: bool = False,
    ) -> MultimodalFusionResponse:
        aoi_dict = aoi.model_dump() if hasattr(aoi, "model_dump") else aoi
        req = MultimodalFusionRequest(
            optical_scene_id=optical_scene_id,
            optical_collection=optical_collection,
            sar_scene_id=sar_scene_id,
            sar_collection=sar_collection,
            aoi=aoi_dict,
            force_recompute=force_recompute,
        )
        return self.fusion_service.run_optical_sar_fusion(
            req, self.stac_client, self.sar_client
        )


def resolve_class_id_from_text(text: str) -> int | None:
    """Resolve a user phrase to one of the 8 canonical DFC2020 class IDs."""
    q = text.lower()
    synonyms: list[tuple[int, tuple[str, ...]]] = [
        (7, ("water", "river", "lake", "pond", "canal", "reservoir", "ocean", "sea", "lagoon")),
        (5, ("built-up", "built up", "urban", "city", "cities", "building", "impervious", "developed")),
        (0, ("forest", "trees", "woodland", "woods", "timber")),
        (4, ("cropland", "croplands", "agriculture", "agricultural", "farm", "farmland", "crop")),
        (3, ("wetland", "wetlands", "marsh", "swamp", "bog")),
        (2, ("grassland", "grass", "meadow", "pasture", "lawn")),
        (1, ("shrubland", "shrub", "scrub", "bush")),
        (6, ("barren", "bare soil", "bare land", "sand", "desert", "rock")),
    ]
    for cid, terms in synonyms:
        if any(term in q for term in terms):
            return cid
    for cid, cname in enumerate(CLASS_NAMES):
        if cname.lower() in q:
            return cid
    return None
