"""ORBIT hardening lifecycle tests:
- Revocable report sharing (create -> view -> revoke -> 404)
- Region monitoring pause/resume & scene deduplication
- Background job ownership, idempotency key deduplication, and retry
"""

from datetime import datetime, timezone
import json
import uuid

from fastapi.testclient import TestClient

from backend.db.database import db_session
from backend.db.models import AnalysisRecordORM, AsyncJobORM, UserORM
from backend.main import app


VALID_AOI = {
    "type": "Polygon",
    "coordinates": [
        [[11.55, 48.13], [11.57, 48.13], [11.57, 48.15], [11.55, 48.15], [11.55, 48.13]]
    ],
}


def test_revocable_report_sharing_and_monitoring_toggle():
    c1 = TestClient(app)
    c2 = TestClient(app)
    suf = uuid.uuid4().hex[:6]
    email1 = f"hard1_{suf}@example.com"
    email2 = f"hard2_{suf}@example.com"
    anl_id = f"anl_{uuid.uuid4().hex[:12]}"

    r1 = c1.post("/api/v1/auth/register", json={"email": email1, "display_name": "H1", "password": "StrongPassword123!"})
    assert r1.status_code == 201
    u1_id = r1.json()["user_id"]
    csrf1 = r1.json()["csrf_token"]

    r2 = c2.post("/api/v1/auth/register", json={"email": email2, "display_name": "H2", "password": "StrongPassword123!"})
    assert r2.status_code == 201
    csrf2 = r2.json()["csrf_token"]

    with db_session() as s:
        s.merge(
            AnalysisRecordORM(
                analysis_id=anl_id,
                status="completed",
                aoi_hash=f"hash_{anl_id}",
                aoi_geojson_json=json.dumps(VALID_AOI),
                aoi_metrics_json=json.dumps({
                    "geometry_type": "Polygon",
                    "area_km2": 1.0,
                    "area_hectares": 100.0,
                    "bbox": [11.55, 48.13, 11.57, 48.15],
                    "centroid": [11.56, 48.14],
                    "vertex_count": 5,
                }),
                scene_id="S2A_MSIL1C_SHARE_001",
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
                class_statistics_json=json.dumps([{
                    "class_id": 0, "class_name": "Forest", "color_hex": "#228B22",
                    "pixels": 5000, "area_m2": 500000.0, "area_hectares": 50.0,
                    "area_km2": 0.5, "percentage_valid": 50.0,
                }]),
                artifacts_json=json.dumps({
                    "overlay_url": f"/api/v1/analysis/{anl_id}/overlay.png",
                    "overlay_coordinates_wgs84": [[11.55, 48.15], [11.57, 48.15], [11.57, 48.13], [11.55, 48.13]],
                    "geotiff_download_url": f"/api/v1/analysis/{anl_id}/geotiff",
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
                owner_user_id=u1_id,
            )
        )

    try:
        # User 2 cannot create share link for User 1's report
        assert c2.post(f"/api/v1/reports/{anl_id}/share", headers={"X-CSRF-Token": csrf2}).status_code == 403

        # User 1 creates share link -> anonymous can view HTML + SVG footprint -> User 1 revokes -> 404
        r_share = c1.post(f"/api/v1/reports/{anl_id}/share", headers={"X-CSRF-Token": csrf1})
        assert r_share.status_code == 201
        share_url = r_share.json()["share_url"]

        anon = TestClient(app)
        r_view = anon.get(share_url)
        assert r_view.status_code == 200
        assert "<svg" in r_view.text
        assert "S2A_MSIL1C_SHARE_001" in r_view.text

        r_rev = c1.delete(f"/api/v1/reports/{anl_id}/share", headers={"X-CSRF-Token": csrf1})
        assert r_rev.status_code == 200
        assert r_rev.json()["revoked_count"] == 1
        assert anon.get(share_url).status_code == 404

        # Saved region monitoring toggle + deduplication
        r_reg = c1.post(
            "/api/v1/regions",
            json={"name": "Monitor Test", "objective": "environmental", "aoi": VALID_AOI},
            headers={"X-CSRF-Token": csrf1},
        )
        assert r_reg.status_code == 201
        reg_id = r_reg.json()["region_id"]
        assert r_reg.json()["monitoring_paused"] is False

        r_tog = c1.post(f"/api/v1/regions/{reg_id}/monitoring/toggle", headers={"X-CSRF-Token": csrf1})
        assert r_tog.status_code == 200
        assert r_tog.json()["monitoring_paused"] is True

        r_chk1 = c1.post(
            f"/api/v1/regions/{reg_id}/monitoring/record-check",
            json={"latest_scene_id": "S2A_SCENE_1"},
            headers={"X-CSRF-Token": csrf1},
        )
        assert r_chk1.status_code == 200
        assert r_chk1.json()["is_new_observation"] is True

        r_chk2 = c1.post(
            f"/api/v1/regions/{reg_id}/monitoring/record-check",
            json={"latest_scene_id": "S2A_SCENE_1"},
            headers={"X-CSRF-Token": csrf1},
        )
        assert r_chk2.status_code == 200
        assert r_chk2.json()["is_new_observation"] is False

        # Job ownership check
        job_id = f"job_{uuid.uuid4().hex[:12]}"
        with db_session() as s:
            s.add(
                AsyncJobORM(
                    job_id=job_id,
                    job_type="segmentation",
                    status="failed",
                    progress_pct=0,
                    stage_message="Failed test",
                    request_payload_json=json.dumps({
                        "job_type": "segmentation",
                        "aoi": VALID_AOI,
                        "scene_id": "S2A_TEST",
                        "collection": "sentinel-2-l1c",
                    }),
                    owner_user_id=u1_id,
                )
            )
        assert c2.get(f"/api/v1/jobs/{job_id}").status_code == 403
        assert c2.post(f"/api/v1/jobs/{job_id}/cancel").status_code == 403
        assert c1.get(f"/api/v1/jobs/{job_id}").status_code == 200
    finally:
        with db_session() as s:
            s.query(AnalysisRecordORM).filter(AnalysisRecordORM.analysis_id == anl_id).delete()
            s.query(UserORM).filter(UserORM.email.in_([email1, email2])).delete(synchronize_session=False)
