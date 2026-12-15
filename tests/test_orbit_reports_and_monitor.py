"""Milestone E regression tests: /api/v1/monitor/timeline, /api/v1/reports, & report exports."""

import json
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from backend.db.database import db_session
from backend.db.models import AnalysisRecordORM
from backend.main import app


def test_monitor_timeline_and_reports_endpoints():
    client = TestClient(app)

    r_timeline = client.get("/api/v1/monitor/timeline")
    assert r_timeline.status_code == 200
    body_tl = r_timeline.json()
    assert "saved_regions_count" in body_tl
    assert isinstance(body_tl["timeline"], list)
    assert "real persisted runs only" in body_tl["note"]

    r_reports = client.get("/api/v1/reports?limit=10")
    assert r_reports.status_code == 200
    assert isinstance(r_reports.json()["reports"], list)

    r_404 = client.get("/api/v1/reports/nonexistent_analysis_999/export?format=json")
    assert r_404.status_code == 404


def test_report_exports_csv_geojson_json():
    client = TestClient(app)
    test_id = "test_report_orbit_001"
    aoi = {
        "type": "Polygon",
        "coordinates": [
            [[11.55, 48.13], [11.57, 48.13], [11.57, 48.15], [11.55, 48.15], [11.55, 48.13]]
        ],
    }
    stats = [
        {
            "class_id": 0,
            "class_name": "Forest",
            "color_hex": "#228B22",
            "pixels": 5000,
            "area_m2": 500000.0,
            "area_hectares": 50.0,
            "area_km2": 0.5,
            "percentage_valid": 50.0,
        },
        {
            "class_id": 5,
            "class_name": "Urban/Built-up",
            "color_hex": "#E74C3C",
            "pixels": 5000,
            "area_m2": 500000.0,
            "area_hectares": 50.0,
            "area_km2": 0.5,
            "percentage_valid": 50.0,
        },
    ]

    with db_session() as s:
        s.merge(
            AnalysisRecordORM(
                analysis_id=test_id,
                status="completed",
                aoi_hash="testhash_report_001",
                aoi_geojson_json=json.dumps(aoi),
                aoi_metrics_json=json.dumps({
                    "geometry_type": "Polygon",
                    "area_km2": 1.0,
                    "area_hectares": 100.0,
                    "bbox": [11.55, 48.13, 11.57, 48.15],
                    "centroid": [11.56, 48.14],
                    "vertex_count": 5,
                }),
                scene_id="S2A_MSIL1C_TEST_001",
                acquisition_date="2025-07-01T10:30:00Z",
                collection="sentinel-2-l1c",
                processing_level="L1C",
                processing_baseline="05.10",
                model_run_name="unet_ms13_wce_dice_e10",
                checkpoint_path="checkpoints/unet_ms13_wce_dice_e10/best.pt",
                checkpoint_sha256="c7125a07deadbeef",
                preprocessing_config_json=json.dumps({"radiometric_offset": -1000}),
                crs="EPSG:32632",
                pixel_resolution_m=10.0,
                raster_shape_json=json.dumps([100, 100]),
                valid_pixels=1000,
                ignored_pixels=0,
                cloud_masked_pixels=0,
                valid_area_km2=1.0,
                ignored_area_km2=0.0,
                class_statistics_json=json.dumps(stats),
                artifacts_json=json.dumps({
                    "overlay_url": f"/api/v1/analysis/{test_id}/overlay.png",
                    "overlay_coordinates_wgs84": [[11.55, 48.15], [11.57, 48.15], [11.57, 48.13], [11.55, 48.13]],
                    "geotiff_download_url": f"/api/v1/analysis/{test_id}/geotiff",
                }),
                timings_json=json.dumps({"total_ms": 120.0}),
                quality_warnings_json=json.dumps([]),
                tensor_diagnostics_json=json.dumps({
                    "band_order": ["B01", "B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B09", "B10", "B11", "B12"],
                    "tensor_shape": [1, 13, 100, 100],
                    "harmonized_dn_range": [0.0, 5000.0],
                    "normalized_z_range": [-2.0, 3.0],
                    "per_band_harmonized_mean": {"B04": 500.0},
                    "pb04_offset_applied": True,
                    "cloud_mask_source": "SCL_or_QA60",
                    "asset_source_mirror": "PlanetaryComputer",
                    "device": "cpu",
                    "tile_size": 256,
                    "tile_stride": 192,
                    "num_tiles": 1,
                    "acquisition_time_sec": 0.5,
                    "inference_time_ms": 100.0,
                    "total_time_sec": 0.6,
                }),
                created_at=datetime.now(timezone.utc),
            )
        )

    try:
        r_json = client.get(f"/api/v1/reports/{test_id}/export?format=json")
        assert r_json.status_code == 200
        assert r_json.json()["analysis_id"] == test_id

        r_csv = client.get(f"/api/v1/reports/{test_id}/export?format=csv")
        assert r_csv.status_code == 200
        assert "text/csv" in r_csv.headers["content-type"]
        assert "Forest" in r_csv.text
        assert "Urban/Built-up" in r_csv.text

        r_geo = client.get(f"/api/v1/reports/{test_id}/export?format=geojson")
        assert r_geo.status_code == 200
        geo = r_geo.json()
        assert geo["type"] == "FeatureCollection"
        assert geo["features"][0]["properties"]["analysis_id"] == test_id
        assert geo["features"][0]["geometry"]["type"] == "Polygon"

        r_tl = client.get("/api/v1/monitor/timeline")
        assert r_tl.status_code == 200
        assert any(ev["id"] == test_id for ev in r_tl.json()["timeline"])
    finally:
        with db_session() as s:
            s.query(AnalysisRecordORM).filter(AnalysisRecordORM.analysis_id == test_id).delete()
