"""Automated tests for Phase III: persistence, authoritative radiometry, async jobs, and NLQ negative cases."""

from __future__ import annotations

import unittest

import httpx
import numpy as np
from fastapi.testclient import TestClient

from backend.api.routes_scenes import get_stac_client
from backend.core.config import Settings
from backend.main import create_app
from backend.schemas.analysis import AnalysisRunResponse, ClassAreaStat, TensorDiagnostics
from backend.schemas.aoi import AOIMetrics
from backend.services.raster_preprocessing import apply_pb04_radiometric_harmonization
from backend.services.repository import (
    find_matching_analysis,
    get_analysis_record,
    list_analysis_history,
    save_analysis_record,
)
from backend.services.stac_client import STACClient
from ml.datasets.dfc2020_spec import CLASS_COLORS_HEX, CLASS_NAMES, S2_BAND_NAMES

SAMPLE_AOI = {
    "type": "Polygon",
    "coordinates": [
        [[11.55, 48.13], [11.59, 48.13], [11.59, 48.16], [11.55, 48.16], [11.55, 48.13]]
    ],
}


class TestAuthoritativeRadiometricOffset(unittest.TestCase):
    def test_uses_authoritative_stac_scale_and_offset(self) -> None:
        raw = np.array([[0, 1000, 1835, 3500]], dtype=np.uint16)
        # Post-PB04.00 metadata explicitly carries scale=0.0001, offset=-0.1
        harm_pb05, valid_pb05 = apply_pb04_radiometric_harmonization(
            raw, processing_baseline="02.09", scale=0.0001, offset=-0.1
        )
        np.testing.assert_array_equal(valid_pb05, np.array([[False, True, True, True]]))
        np.testing.assert_allclose(harm_pb05, np.array([[0.0, 0.0, 835.0, 2500.0]]), atol=1e-3)

        # Pre-PB04.00 metadata explicitly carries scale=0.0001, offset=0.0 -> NO subtraction!
        harm_pb02, _ = apply_pb04_radiometric_harmonization(
            raw, processing_baseline="05.12", scale=0.0001, offset=0.0
        )
        np.testing.assert_allclose(harm_pb02, np.array([[0.0, 1000.0, 1835.0, 3500.0]]), atol=1e-3)


class TestPersistenceRepository(unittest.TestCase):
    def test_save_retrieve_and_reuse_analysis_record(self) -> None:
        rec = AnalysisRunResponse(
            analysis_id="anl_deadbeef0001",
            scene_id="S2C_TEST_PERSIST_L1C",
            collection="sentinel-2-l1c",
            acquisition_date="2026-08-15",
            processing_level="L1C",
            processing_baseline="05.12",
            model_run_name="unet_ms13_wce_dice_e10",
            checkpoint_sha256="c7125a078a9817c35929fc85657962a867191c53a36f872733cc7c7bd78bf8a7",
            crs="EPSG:32632",
            pixel_resolution_m=10.0,
            raster_shape=[200, 200],
            aoi_metrics=AOIMetrics(
                geometry_type="Polygon",
                area_km2=4.0,
                area_hectares=400.0,
                bbox=[11.55, 48.13, 11.59, 48.16],
                centroid=[11.57, 48.145],
                vertex_count=4,
            ),
            valid_pixels=40000,
            ignored_pixels=0,
            cloud_masked_pixels=0,
            valid_area_km2=4.0,
            ignored_area_km2=0.0,
            overlay_url="/api/v1/analysis/anl_deadbeef0001/overlay.png",
            overlay_coordinates_wgs84=[[11.55, 48.16], [11.59, 48.16], [11.59, 48.13], [11.55, 48.13]],
            geotiff_download_url="/api/v1/analysis/anl_deadbeef0001/geotiff",
            class_statistics=[
                ClassAreaStat(
                    class_id=i,
                    class_name=name,
                    color_hex=color,
                    pixels=40000 if i == 5 else 0,
                    area_m2=4_000_000.0 if i == 5 else 0.0,
                    area_hectares=400.0 if i == 5 else 0.0,
                    area_km2=4.0 if i == 5 else 0.0,
                    percentage_valid=100.0 if i == 5 else 0.0,
                )
                for i, (name, color) in enumerate(zip(CLASS_NAMES, CLASS_COLORS_HEX))
            ],
            quality_warnings=["Test warning"],
            tensor_diagnostics=TensorDiagnostics(
                band_order=list(S2_BAND_NAMES),
                tensor_shape=[13, 200, 200],
                harmonized_dn_range=[10.0, 4000.0],
                normalized_z_range=[-1.5, 4.0],
                per_band_harmonized_mean={b: 1000.0 for b in S2_BAND_NAMES},
                pb04_offset_applied=True,
                radiometric_offset_source="stac_raster_bands_metadata",
                cloud_mask_source="MSK_CLASSI",
                asset_source_mirror="AWS",
                device="cuda",
                tile_size=256,
                tile_stride=192,
                num_tiles=1,
                acquisition_time_sec=5.0,
                inference_time_ms=120.0,
                total_time_sec=5.5,
            ),
        )
        save_analysis_record(rec, SAMPLE_AOI)
        loaded = get_analysis_record("anl_deadbeef0001")
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(loaded.scene_id, "S2C_TEST_PERSIST_L1C")

        reused = find_matching_analysis("S2C_TEST_PERSIST_L1C", SAMPLE_AOI)
        self.assertIsNotNone(reused)
        assert reused is not None
        self.assertTrue(reused.reused_from_cache)

        history = list_analysis_history(limit=10)
        self.assertTrue(any(h.analysis_id == "anl_deadbeef0001" for h in history))

        # Clean up synthetic test record so persisted history keeps only real analyses
        from backend.db.database import db_session
        from backend.db.models import AnalysisRecordORM

        with db_session() as session:
            row = session.get(AnalysisRecordORM, "anl_deadbeef0001")
            if row is not None:
                session.delete(row)


class TestNLQNegativeAndRoutingCases(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app()
        self.client = TestClient(self.app)

    def test_list_registered_tools(self) -> None:
        r = self.client.get("/api/v1/intelligence/tools")
        self.assertEqual(r.status_code, 200)
        names = {t["name"] for t in r.json()}
        self.assertTrue(
            {
                "discover_scenes",
                "run_landcover_segmentation",
                "get_class_area_statistics",
                "compute_spectral_index",
                "assess_scene_quality",
                "compare_temporal_landcover",
            }.issubset(names)
        )

    def test_negative_unsupported_question(self) -> None:
        r = self.client.post(
            "/api/v1/intelligence/query",
            json={"query": "What is the exact population and GDP of this region?"},
        )
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["status"], "rejected")
        self.assertEqual(body["intent"], "unsupported")

    def test_negative_missing_aoi_requests_clarification(self) -> None:
        r = self.client.post(
            "/api/v1/intelligence/query",
            json={"query": "Calculate the vegetation index for this region."},
        )
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["status"], "needs_clarification")
        self.assertIsNotNone(body["clarification_prompt"])

    def test_negative_invalid_dates_rejected(self) -> None:
        r = self.client.post(
            "/api/v1/intelligence/query",
            json={
                "query": "Compare land cover between 2026-09-01 and 2026-06-01",
                "aoi": SAMPLE_AOI,
            },
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "rejected")
        self.assertIn("Invalid date range", r.json()["answer"])

        r_future = self.client.post(
            "/api/v1/intelligence/query",
            json={
                "query": "Compare land cover between 2026-08-01 and 2099-01-01",
                "aoi": SAMPLE_AOI,
            },
        )
        self.assertEqual(r_future.status_code, 200)
        self.assertEqual(r_future.json()["status"], "rejected")
        self.assertIn("future date", r_future.json()["answer"].lower())

    def test_negative_unavailable_llm_credentials(self) -> None:
        r = self.client.post(
            "/api/v1/intelligence/query",
            json={
                "query": "What are the limitations of this analysis?",
                "require_llm": True,
            },
        )
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["status"], "llm_unavailable")
        self.assertEqual(body["llm_provider_status"], "unavailable")

    def test_negative_incompatible_l2a_collection_rejected(self) -> None:
        def l2a_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "id": "S2B_L2A_MOCK",
                    "collection": "sentinel-2-l2a",
                    "properties": {"datetime": "2026-08-15T10:00:00Z", "eo:cloud_cover": 2.0},
                    "assets": {"red": {"href": "https://example.com/B04.tif"}},
                },
            )

        app = create_app()
        mock_http = httpx.Client(transport=httpx.MockTransport(l2a_handler))
        app.dependency_overrides[get_stac_client] = lambda: STACClient(
            settings=Settings(), http_client=mock_http
        )
        client = TestClient(app)

        r = client.post(
            "/api/v1/intelligence/query",
            json={
                "query": "What percentage of this region is built-up?",
                "aoi": SAMPLE_AOI,
                "selected_scene_id": "S2B_L2A_MOCK",
                "selected_collection": "sentinel-2-l2a",
            },
        )
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["status"], "rejected")
        self.assertIn("B10", body["answer"])

    def test_negative_empty_stac_observations_handled(self) -> None:
        def empty_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"numberMatched": 0, "features": []})

        app = create_app()
        mock_http = httpx.Client(transport=httpx.MockTransport(empty_handler))
        app.dependency_overrides[get_stac_client] = lambda: STACClient(
            settings=Settings(), http_client=mock_http
        )
        client = TestClient(app)

        r = client.post(
            "/api/v1/intelligence/query",
            json={
                "query": "What percentage of this region is built-up?",
                "aoi": SAMPLE_AOI,
                "selected_collection": "sentinel-2-l1c",
                "max_cloud_cover": 1.0,
            },
        )
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["status"], "rejected")
        self.assertIn("No sentinel-2-l1c", body["answer"])

    def test_limitations_query_succeeds_without_aoi(self) -> None:
        r = self.client.post(
            "/api/v1/intelligence/query",
            json={"query": "What are the limitations of this analysis?"},
        )
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["status"], "answered")
        self.assertIn("58.01%", body["answer"])
        self.assertGreater(len(body["tool_trace"]), 0)
        self.assertGreater(len(body["evidence_cards"]), 0)


if __name__ == "__main__":
    unittest.main()
