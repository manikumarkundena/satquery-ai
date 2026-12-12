"""Automated tests for SatQuery AI backend API, AOI validation, STAC parsing, and Phase 3 guards."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import tempfile
import unittest

import httpx
import numpy as np
from fastapi.testclient import TestClient
from pydantic import ValidationError
from rasterio.crs import CRS
from rasterio.transform import Affine

from backend.api.routes_scenes import get_stac_client
from backend.core.config import Settings
from backend.main import create_app
from backend.schemas.stac import SceneSearchRequest
from backend.services.aoi_validation import AOIValidationError, validate_aoi_geometry
from backend.services.geospatial_output import (
    GeospatialMetadataError,
    compute_georeferenced_class_areas,
    validate_metric_georeferencing,
    write_wgs84_overlay_png,
)
from ml.inference.service import SegmentationInferenceService
from backend.services.raster_preprocessing import (
    PreprocessingCompatibilityError,
    apply_pb04_radiometric_harmonization,
    validate_band_stack_for_ms13,
)
from backend.services.stac_client import (
    STACClient,
    build_stac_search_payload,
    parse_stac_item,
    sort_scenes,
)
from ml.datasets.dfc2020_spec import S2_BAND_NAMES

VALID_BERLIN_AOI = {
    "type": "Polygon",
    "coordinates": [
        [
            [13.30, 52.45],
            [13.50, 52.45],
            [13.50, 52.58],
            [13.30, 52.58],
            [13.30, 52.45],
        ]
    ],
}


def _make_sample_l2a_feature(
    scene_id: str = "S2B_32UQD_20250818_0_L2A",
    cloud_cover: float = 3.52,
    dt: str = "2025-08-18T10:26:13.577000Z",
    include_thumbnail: bool = True,
) -> dict:
    assets = {
        "coastal": {
            "href": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/B01.tif",
            "type": "image/tiff; application=geotiff; profile=cloud-optimized",
            "gsd": 60,
            "raster:bands": [{"nodata": 0, "scale": 0.0001, "offset": -0.1}],
        },
        "blue": {"href": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/B02.tif", "gsd": 10},
        "green": {"href": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/B03.tif", "gsd": 10},
        "red": {"href": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/B04.tif", "gsd": 10},
        "rededge1": {"href": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/B05.tif", "gsd": 20},
        "rededge2": {"href": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/B06.tif", "gsd": 20},
        "rededge3": {"href": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/B07.tif", "gsd": 20},
        "nir": {"href": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/B08.tif", "gsd": 10},
        "nir08": {"href": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/B8A.tif", "gsd": 20},
        "nir09": {"href": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/B09.tif", "gsd": 60},
        "swir16": {"href": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/B11.tif", "gsd": 20},
        "swir22": {"href": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/B12.tif", "gsd": 20},
        "scl": {"href": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/SCL.tif", "gsd": 20},
        "visual": {"href": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/TCI.tif", "gsd": 10},
    }
    if include_thumbnail:
        assets["thumbnail"] = {
            "href": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/preview.jpg",
            "type": "image/jpeg",
        }
    return {
        "id": scene_id,
        "collection": "sentinel-2-l2a",
        "bbox": [11.927835, 52.175494, 13.634167, 53.211984],
        "geometry": VALID_BERLIN_AOI,
        "properties": {
            "datetime": dt,
            "eo:cloud_cover": cloud_cover,
            "s2:processing_baseline": "05.11",
            "grid:code": "MGRS-32UQD",
            "proj:epsg": 32632,
            "platform": "sentinel-2b",
            "constellation": "sentinel-2",
        },
        "assets": assets,
        "links": [
            {
                "rel": "self",
                "href": f"https://earth-search.aws.element84.com/v1/collections/sentinel-2-l2a/items/{scene_id}",
            }
        ],
    }


class TestAOIValidation(unittest.TestCase):
    def test_valid_polygon_geodesic_metrics(self) -> None:
        normalized, metrics = validate_aoi_geometry(VALID_BERLIN_AOI)
        self.assertEqual(normalized["type"], "Polygon")
        self.assertEqual(metrics.vertex_count, 4)
        self.assertGreater(metrics.area_km2, 150.0)
        self.assertLess(metrics.area_km2, 250.0)
        self.assertAlmostEqual(metrics.centroid[0], 13.40, places=2)
        self.assertAlmostEqual(metrics.centroid[1], 52.515, places=2)

    def test_rejects_self_intersecting_bowtie(self) -> None:
        bowtie = {
            "type": "Polygon",
            "coordinates": [[[0, 0], [1, 1], [1, 0], [0, 1], [0, 0]]],
        }
        with self.assertRaises(AOIValidationError) as ctx:
            validate_aoi_geometry(bowtie)
        self.assertIn("invalid", str(ctx.exception).lower())

    def test_rejects_out_of_bounds_coordinates(self) -> None:
        bad_lon = {
            "type": "Polygon",
            "coordinates": [[[190, 10], [191, 10], [191, 11], [190, 11], [190, 10]]],
        }
        with self.assertRaises(AOIValidationError) as ctx:
            validate_aoi_geometry(bad_lon)
        self.assertIn("WGS84 bounds", str(ctx.exception))

    def test_rejects_too_small_and_too_large_areas(self) -> None:
        tiny = {
            "type": "Polygon",
            "coordinates": [[[0.0, 0.0], [0.0001, 0.0], [0.0001, 0.0001], [0.0, 0.0001], [0.0, 0.0]]],
        }
        with self.assertRaises(AOIValidationError):
            validate_aoi_geometry(tiny, min_area_km2=0.01)

        huge = {
            "type": "Polygon",
            "coordinates": [[[0.0, 0.0], [20.0, 0.0], [20.0, 20.0], [0.0, 20.0], [0.0, 0.0]]],
        }
        with self.assertRaises(AOIValidationError):
            validate_aoi_geometry(huge, max_area_km2=25000.0)

    def test_rejects_non_polygon_type(self) -> None:
        with self.assertRaises(AOIValidationError):
            validate_aoi_geometry({"type": "Point", "coordinates": [13.4, 52.5]})


class TestSearchRequestValidation(unittest.TestCase):
    def test_rejects_inverted_date_range(self) -> None:
        with self.assertRaises(ValidationError):
            SceneSearchRequest(
                aoi=VALID_BERLIN_AOI,  # type: ignore[arg-type]
                start_date=date(2025, 9, 1),
                end_date=date(2025, 8, 1),
                max_cloud_cover=20.0,
            )

    def test_rejects_excessive_date_span(self) -> None:
        with self.assertRaises(ValidationError):
            SceneSearchRequest(
                aoi=VALID_BERLIN_AOI,  # type: ignore[arg-type]
                start_date=date(2018, 1, 1),
                end_date=date(2025, 1, 1),
                max_cloud_cover=20.0,
            )

    def test_rejects_out_of_range_cloud_cover(self) -> None:
        for bad_cloud in (-1.0, 101.0):
            with self.assertRaises(ValidationError):
                SceneSearchRequest(
                    aoi=VALID_BERLIN_AOI,  # type: ignore[arg-type]
                    start_date=date(2025, 6, 1),
                    end_date=date(2025, 8, 1),
                    max_cloud_cover=bad_cloud,
                )


class TestSTACQueryAndParsing(unittest.TestCase):
    def test_query_payload_construction(self) -> None:
        payload = build_stac_search_payload(
            aoi_geojson=VALID_BERLIN_AOI,
            start_date=date(2025, 6, 1),
            end_date=date(2025, 8, 31),
            max_cloud_cover=15.0,
            collection="sentinel-2-l2a",
            limit=12,
        )
        self.assertEqual(payload["collections"], ["sentinel-2-l2a"])
        self.assertEqual(payload["datetime"], "2025-06-01T00:00:00Z/2025-08-31T23:59:59Z")
        self.assertEqual(payload["query"]["eo:cloud_cover"]["lte"], 15.0)
        self.assertEqual(payload["limit"], 12)
        self.assertEqual(payload["intersects"]["type"], "Polygon")

    def test_parse_l2a_item_flags_missing_b10_and_offset(self) -> None:
        feat = _make_sample_l2a_feature()
        scene = parse_stac_item(feat, default_collection="sentinel-2-l2a")
        self.assertEqual(scene.scene_id, "S2B_32UQD_20250818_0_L2A")
        self.assertEqual(scene.cloud_cover, 3.52)
        self.assertEqual(scene.mgrs_tile, "32UQD")
        self.assertEqual(scene.epsg, 32632)
        self.assertTrue(scene.preview.preview_available)
        self.assertTrue(scene.has_scl_mask)
        self.assertEqual(len(scene.available_spectral_bands), 12)
        self.assertEqual(scene.missing_model_bands, ["B10"])
        self.assertFalse(scene.compatibility.compatible)
        self.assertFalse(scene.compatibility.ready_for_real_inference)
        self.assertTrue(scene.compatibility.has_radiometric_offset)

    def test_missing_assets_and_thumbnail_handled_gracefully(self) -> None:
        feat = _make_sample_l2a_feature(include_thumbnail=False)
        feat["assets"] = {"red": {"href": "https://example.com/B04.tif"}}
        scene = parse_stac_item(feat, default_collection="sentinel-2-l2a")
        self.assertFalse(scene.preview.preview_available)
        self.assertIsNone(scene.preview.thumbnail_url)
        self.assertEqual(scene.available_spectral_bands, ["B04"])
        self.assertEqual(len(scene.missing_model_bands), 12)

    def test_sorting_modes(self) -> None:
        s_clear_old = parse_stac_item(
            _make_sample_l2a_feature("S_CLEAR_OLD", cloud_cover=1.0, dt="2025-06-01T10:00:00Z"),
            default_collection="sentinel-2-l2a",
        )
        s_cloudy_new = parse_stac_item(
            _make_sample_l2a_feature("S_CLOUDY_NEW", cloud_cover=18.0, dt="2025-08-25T10:00:00Z"),
            default_collection="sentinel-2-l2a",
        )
        by_cloud = sort_scenes([s_cloudy_new, s_clear_old], "cloud_asc")
        self.assertEqual(by_cloud[0].scene_id, "S_CLEAR_OLD")
        by_date = sort_scenes([s_clear_old, s_cloudy_new], "date_desc")
        self.assertEqual(by_date[0].scene_id, "S_CLOUDY_NEW")


class TestPhase3Guards(unittest.TestCase):
    def test_pb04_offset_harmonization(self) -> None:
        raw = np.array([[0, 950, 1500, 3200]], dtype=np.uint16)
        harmonized, valid = apply_pb04_radiometric_harmonization(
            raw, processing_baseline="05.11"
        )
        np.testing.assert_array_equal(valid, np.array([[False, True, True, True]]))
        np.testing.assert_allclose(harmonized, np.array([[0.0, 0.0, 500.0, 2200.0]], dtype=np.float32))

    def test_ms13_stack_refuses_missing_b10(self) -> None:
        twelve_bands = {b: np.ones((16, 16), dtype=np.float32) for b in S2_BAND_NAMES if b != "B10"}
        with self.assertRaises(PreprocessingCompatibilityError) as ctx:
            validate_band_stack_for_ms13(twelve_bands)
        self.assertIn("B10", str(ctx.exception))

    def test_georeferencing_guard_rejects_identity_transform(self) -> None:
        with self.assertRaises(GeospatialMetadataError):
            validate_metric_georeferencing(CRS.from_epsg(32632), Affine.identity())

        with self.assertRaises(GeospatialMetadataError):
            validate_metric_georeferencing(CRS.from_epsg(4326), Affine(0.0001, 0, 10, 0, -0.0001, 50))

        # Valid 10m UTM raster computes exact physical area
        mask = np.zeros((10, 10), dtype=np.uint8)  # 100 pixels of Forest (class 0)
        transform = Affine(10.0, 0.0, 500000.0, 0.0, -10.0, 5800000.0)
        stats = compute_georeferenced_class_areas(mask, crs=CRS.from_epsg(32632), transform=transform)
        self.assertAlmostEqual(stats["valid_area_km2"], 0.01, places=6)
        self.assertEqual(stats["classes"][0]["area_m2"], 10000.0)


class TestFastAPIEndpoints(unittest.TestCase):
    def _build_client_with_mock_transport(self, handler) -> TestClient:
        app = create_app()
        mock_http = httpx.Client(transport=httpx.MockTransport(handler))
        settings = Settings()

        def _override_stac_client() -> STACClient:
            return STACClient(settings=settings, http_client=mock_http)

        app.dependency_overrides[get_stac_client] = _override_stac_client
        return TestClient(app)

    def test_health_and_locked_baseline_endpoints(self) -> None:
        app = create_app()
        client = TestClient(app)

        health = client.get("/api/v1/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["status"], "ok")
        self.assertTrue(health.json()["locked_checkpoint_present"])

        baseline = client.get("/api/v1/model/baseline")
        self.assertEqual(baseline.status_code, 200)
        body = baseline.json()
        self.assertEqual(body["run_name"], "unet_ms13_wce_dice_e10")
        self.assertEqual(body["in_channels"], 13)
        self.assertEqual(body["num_classes"], 8)
        self.assertEqual(body["expected_bands"], list(S2_BAND_NAMES))
        self.assertAlmostEqual(body["validation_miou"], 0.5801, places=3)
        self.assertTrue(body["real_scene_inference_enabled"])

    def test_l1c_item_resolves_public_https_and_is_compatible(self) -> None:
        l1c_feat = {
            "id": "S2C_32UPU_20260815_0_L1C",
            "collection": "sentinel-2-l1c",
            "bbox": [10.33, 47.73, 11.85, 48.74],
            "geometry": VALID_BERLIN_AOI,
            "properties": {
                "datetime": "2026-08-15T10:27:25Z",
                "eo:cloud_cover": 0.0,
                "s2:processing_baseline": "05.12",
                "s2:product_uri": "S2C_MSIL1C_20260815T102121_N0512_R065_T32UPU_20260815T140000.SAFE",
                "grid:code": "MGRS-32UPU",
                "proj:epsg": 32632,
                "platform": "sentinel-2c",
            },
            "assets": {
                k: {"href": f"s3://sentinel-s2-l1c/tiles/32/U/PU/2026/8/15/0/{b}.jp2"}
                for k, b in [
                    ("coastal", "B01"),
                    ("blue", "B02"),
                    ("green", "B03"),
                    ("red", "B04"),
                    ("rededge1", "B05"),
                    ("rededge2", "B06"),
                    ("rededge3", "B07"),
                    ("nir", "B08"),
                    ("nir08", "B8A"),
                    ("nir09", "B09"),
                    ("cirrus", "B10"),
                    ("swir16", "B11"),
                    ("swir22", "B12"),
                ]
            },
        }
        scene = parse_stac_item(l1c_feat, default_collection="sentinel-2-l1c")
        self.assertTrue(scene.compatibility.compatible)
        self.assertTrue(scene.compatibility.ready_for_real_inference)
        self.assertEqual(len(scene.available_spectral_bands), 13)
        self.assertEqual(scene.missing_model_bands, [])
        self.assertTrue(scene.preview.preview_available)
        self.assertTrue(
            scene.preview.thumbnail_url.endswith("/tiles/32/U/PU/2026/8/15/0/preview.jpg")
        )
        self.assertTrue(
            scene.assets["cirrus"].href.startswith("https://sentinel-s2-l1c.s3.amazonaws.com/")
        )

    def test_analysis_endpoint_rejects_l2a_and_oversized_aoi(self) -> None:
        small_aoi = {
            "type": "Polygon",
            "coordinates": [
                [[13.38, 52.50], [13.42, 52.50], [13.42, 52.53], [13.38, 52.53], [13.38, 52.50]]
            ],
        }

        def l2a_item_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=_make_sample_l2a_feature())

        client = self._build_client_with_mock_transport(l2a_item_handler)
        resp_l2a = client.post(
            "/api/v1/analysis/run",
            json={
                "scene_id": "S2B_32UQD_20250818_0_L2A",
                "collection": "sentinel-2-l2a",
                "aoi": small_aoi,
            },
        )
        self.assertEqual(resp_l2a.status_code, 422)
        self.assertEqual(resp_l2a.json()["detail"]["code"], "INCOMPATIBLE_SCENE")
        self.assertIn("B10", resp_l2a.json()["detail"]["message"])

        # Oversized AOI (> 100 km2) rejected before STAC call
        resp_big = client.post(
            "/api/v1/analysis/run",
            json={
                "scene_id": "S2B_32UQD_20250818_0_L1C",
                "collection": "sentinel-2-l1c",
                "aoi": VALID_BERLIN_AOI,  # ~196 km2
            },
        )
        self.assertEqual(resp_big.status_code, 422)
        self.assertEqual(resp_big.json()["detail"]["code"], "INVALID_AOI")

    def test_tiled_inference_and_wgs84_overlay_generation(self) -> None:
        svc = SegmentationInferenceService()
        stack = np.full((13, 270, 270), 1000.0, dtype=np.float32)
        stack[10, :, :] = 12.0  # B10 realistic cirrus DN
        valid = np.ones((270, 270), dtype=bool)
        valid[:10, :10] = False

        res = svc.predict_tiled_13band_raster(stack, valid, tile_size=256, tile_stride=192)
        self.assertEqual(res.class_mask.shape, (270, 270))
        self.assertEqual(res.num_tiles, 4)
        self.assertTrue(np.all(res.class_mask[:10, :10] == 255))
        valid_preds = res.class_mask[valid]
        self.assertTrue(np.all((valid_preds >= 0) & (valid_preds < 8)))

        with tempfile.TemporaryDirectory() as td:
            out_png = Path(td) / "overlay.png"
            _, corners = write_wgs84_overlay_png(
                res.class_mask,
                output_path=out_png,
                crs=CRS.from_epsg(32632),
                transform=Affine(10.0, 0.0, 690000.0, 0.0, -10.0, 5337000.0),
            )
            self.assertTrue(out_png.is_file())
            self.assertGreater(out_png.stat().st_size, 100)
            self.assertEqual(len(corners), 4)

    def test_search_success_and_empty_results(self) -> None:
        def ok_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={"numberMatched": 1, "features": [_make_sample_l2a_feature()]},
            )

        client = self._build_client_with_mock_transport(ok_handler)
        resp = client.post(
            "/api/v1/scenes/search",
            json={
                "aoi": VALID_BERLIN_AOI,
                "start_date": "2025-06-01",
                "end_date": "2025-09-01",
                "max_cloud_cover": 20.0,
                "collection": "sentinel-2-l2a",
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["returned_count"], 1)
        self.assertEqual(data["scenes"][0]["scene_id"], "S2B_32UQD_20250818_0_L2A")

        def empty_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"numberMatched": 0, "features": []})

        client_empty = self._build_client_with_mock_transport(empty_handler)
        resp_empty = client_empty.post(
            "/api/v1/scenes/search",
            json={
                "aoi": VALID_BERLIN_AOI,
                "start_date": "2025-06-01",
                "end_date": "2025-09-01",
                "max_cloud_cover": 5.0,
                "collection": "sentinel-2-l2a",
            },
        )
        self.assertEqual(resp_empty.status_code, 200)
        self.assertEqual(resp_empty.json()["returned_count"], 0)
        self.assertGreater(len(resp_empty.json()["warnings"]), 0)

    def test_provider_http_error_and_timeout(self) -> None:
        def error_503(request: httpx.Request) -> httpx.Response:
            return httpx.Response(503, text="Upstream STAC unavailable")

        client_err = self._build_client_with_mock_transport(error_503)
        resp = client_err.post(
            "/api/v1/scenes/search",
            json={
                "aoi": VALID_BERLIN_AOI,
                "start_date": "2025-06-01",
                "end_date": "2025-09-01",
                "max_cloud_cover": 20.0,
            },
        )
        self.assertEqual(resp.status_code, 502)
        self.assertEqual(resp.json()["detail"]["code"], "STAC_PROVIDER_ERROR")

        def timeout_handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out")

        client_timeout = self._build_client_with_mock_transport(timeout_handler)
        resp_to = client_timeout.post(
            "/api/v1/scenes/search",
            json={
                "aoi": VALID_BERLIN_AOI,
                "start_date": "2025-06-01",
                "end_date": "2025-09-01",
                "max_cloud_cover": 20.0,
            },
        )
        self.assertEqual(resp_to.status_code, 504)
        self.assertEqual(resp_to.json()["detail"]["code"], "STAC_NETWORK_ERROR")


if __name__ == "__main__":
    unittest.main()
