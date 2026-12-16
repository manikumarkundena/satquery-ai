"""Acceptance audit security & ownership tests:
- 2-account isolation on private analyses, reports, exports, and artifacts
- Anonymous work transfer (/api/v1/auth/claim-work) with CSRF protection
- Session fixation protection on login/register
- HTML report export & privacy-safe telemetry endpoint
"""

from datetime import datetime, timezone
import json
import uuid

from fastapi.testclient import TestClient

from backend.db.database import db_session
from backend.db.models import AnalysisRecordORM, UserORM
from backend.main import app
from backend.services.auth_service import _hash_token


def _seed_analysis(
    analysis_id: str,
    owner_user_id: str | None,
    anon_session_hash: str | None = None,
    scene_id: str | None = None,
) -> None:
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
    ]
    with db_session() as s:
        s.merge(
            AnalysisRecordORM(
                analysis_id=analysis_id,
                status="completed",
                aoi_hash=f"hash_{analysis_id}",
                aoi_geojson_json=json.dumps(aoi),
                aoi_metrics_json=json.dumps({
                    "geometry_type": "Polygon",
                    "area_km2": 1.0,
                    "area_hectares": 100.0,
                    "bbox": [11.55, 48.13, 11.57, 48.15],
                    "centroid": [11.56, 48.14],
                    "vertex_count": 5,
                }),
                scene_id=scene_id or f"S2A_MSIL1C_{analysis_id}",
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
                    "overlay_url": f"/api/v1/analysis/{analysis_id}/overlay.png",
                    "overlay_coordinates_wgs84": [[11.55, 48.15], [11.57, 48.15], [11.57, 48.13], [11.55, 48.13]],
                    "geotiff_download_url": f"/api/v1/analysis/{analysis_id}/geotiff",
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
                owner_user_id=owner_user_id,
                anon_session_hash=anon_session_hash,
            )
        )


def test_private_analysis_ownership_claim_and_html_export():
    c1 = TestClient(app)
    c2 = TestClient(app)
    anon = TestClient(app)

    suf = uuid.uuid4().hex[:6]
    email1 = f"sec_u1_{suf}@example.com"
    email2 = f"sec_u2_{suf}@example.com"
    anl_id = f"anl_{uuid.uuid4().hex[:12]}"

    r1 = c1.post("/api/v1/auth/register", json={"email": email1, "display_name": "U1", "password": "StrongPassword123!"})
    assert r1.status_code == 201
    csrf1 = r1.json()["csrf_token"]
    old_session_cookie = c1.cookies.get("satquery_session")

    # Session rotation on re-login (session fixation protection)
    r1_login = c1.post("/api/v1/auth/login", json={"email": email1, "password": "StrongPassword123!"})
    assert r1_login.status_code == 200
    csrf1 = r1_login.json()["csrf_token"]
    assert c1.cookies.get("satquery_session") != old_session_cookie

    r2 = c2.post("/api/v1/auth/register", json={"email": email2, "display_name": "U2", "password": "StrongPassword123!"})
    assert r2.status_code == 201

    # Seed anonymous analysis bound to anon_sid_a
    anon_sid_a = "anon_session_token_a_12345"
    _seed_analysis(
        anl_id,
        owner_user_id=None,
        anon_session_hash=_hash_token(anon_sid_a),
        scene_id="S2A_MSIL1C_<script>alert(1)</script>",
    )
    try:
        # Unauthenticated telemetry summary is rejected (401)
        assert anon.get("/api/v1/telemetry/summary").status_code == 401

        # Missing anon cookie rejected (403)
        assert (
            c1.post(
                "/api/v1/auth/claim-work",
                json={"analysis_ids": [anl_id]},
                headers={"X-CSRF-Token": csrf1},
            ).status_code
            == 403
        )

        # Cross-session claim by c2 with wrong anon cookie returns 0 claimed
        c2.cookies.set("satquery_anon_sid", "wrong_session_token_b")
        csrf2 = r2.json()["csrf_token"]
        r_cross = c2.post(
            "/api/v1/auth/claim-work",
            json={"analysis_ids": [anl_id]},
            headers={"X-CSRF-Token": csrf2},
        )
        assert r_cross.status_code == 200
        assert r_cross.json()["claimed_count"] == 0

        # Legitimate session claim by c1 with anon_sid_a succeeds
        c1.cookies.set("satquery_anon_sid", anon_sid_a)
        assert c1.post("/api/v1/auth/claim-work", json={"analysis_ids": [anl_id]}).status_code == 403
        r_claim = c1.post(
            "/api/v1/auth/claim-work",
            json={"analysis_ids": [anl_id]},
            headers={"X-CSRF-Token": csrf1},
        )
        assert r_claim.status_code == 200
        assert r_claim.json()["claimed_count"] == 1

        # Replay claim attempt returns 0
        r_replay = c1.post(
            "/api/v1/auth/claim-work",
            json={"analysis_ids": [anl_id]},
            headers={"X-CSRF-Token": csrf1},
        )
        assert r_replay.status_code == 200
        assert r_replay.json()["claimed_count"] == 0

        # Owner (User 1) can access analysis, HTML report (XSS escaped!), and telemetry summary
        assert c1.get(f"/api/v1/analysis/{anl_id}").status_code == 200
        assert c1.get("/api/v1/telemetry/summary").status_code == 200
        r_html = c1.get(f"/api/v1/reports/{anl_id}/export?format=html")
        assert r_html.status_code == 200
        assert "Reproducible Land-Cover Report" in r_html.text
        assert "<script>alert(1)</script>" not in r_html.text
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in r_html.text

        # User 2 and Anonymous CANNOT access User 1's private analysis, report, or artifacts
        assert c2.get(f"/api/v1/analysis/{anl_id}").status_code == 403
        assert anon.get(f"/api/v1/analysis/{anl_id}").status_code == 403
        assert c2.get(f"/api/v1/analysis/{anl_id}/overlay.png").status_code == 403
        assert c2.get(f"/api/v1/analysis/{anl_id}/geotiff").status_code == 403
        assert c2.get(f"/api/v1/reports/{anl_id}/export?format=html").status_code == 403
        assert not any(h["analysis_id"] == anl_id for h in c2.get("/api/v1/analysis/history").json())
        assert not any(ev["id"] == anl_id for ev in c2.get("/api/v1/monitor/timeline").json()["timeline"])

        # Telemetry endpoint records allowed events and rejects invalid ones
        r_tel = c1.post("/api/v1/telemetry/events", json={"event": "workspace_launch", "duration_ms": 420})
        assert r_tel.status_code == 202
        assert c1.post("/api/v1/telemetry/events", json={"event": "invalid_event_xyz"}).status_code == 400
    finally:
        with db_session() as s:
            s.query(AnalysisRecordORM).filter(AnalysisRecordORM.analysis_id == anl_id).delete()
            s.query(UserORM).filter(UserORM.email.in_([email1, email2])).delete(synchronize_session=False)
