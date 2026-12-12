"""Automated regression & verification tests for SatQuery AI Phase IV Multimodal Intelligence."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import threading
import time
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
import numpy as np
import pytest
from rasterio.crs import CRS
from rasterio.transform import from_origin

from backend.core.config import Settings
from backend.db.database import get_engine
from backend.db.migrations import list_applied_migrations, run_migrations
from backend.db.models import AsyncJobORM
from backend.main import app
from backend.schemas.intelligence import NLQueryRequest
from backend.services.llm_provider import (
    GeospatialLLMClient,
    verify_numeric_grounding,
)
from backend.services.multimodal_orchestrator import MultimodalOrchestrator
from backend.services.raster_cache import PersistentAOIRasterCache, build_cache_key
from backend.services.repository import (
    get_job_record,
    recover_interrupted_jobs,
    upsert_job_record,
)
from backend.services.sar_client import Sentinel1STACClient
from backend.services.temporal_change import _seasonal_compatibility


SAMPLE_AOI = {
    "type": "Polygon",
    "coordinates": [[[11.55, 48.13], [11.60, 48.13], [11.60, 48.16], [11.55, 48.16], [11.55, 48.13]]],
}


class TestRasterCacheAndSingleFlight:
    """Verify persistent AOI raster caching, key isolation, and in-flight deduplication."""

    def test_memory_disk_and_key_isolation(self, tmp_path: Path) -> None:
        settings = Settings(raster_cache_dir=tmp_path / "rcache", raster_cache_max_mb=16)
        cache = PersistentAOIRasterCache(settings=settings)
        k1 = build_cache_key(
            scene_id="S2B_TEST_L1C",
            aoi_geojson=SAMPLE_AOI,
            target_gsd_m=10.0,
            preprocessing_fingerprint="v1",
            layer_name="B04",
        )
        k2 = build_cache_key(
            scene_id="S2B_TEST_L1C",
            aoi_geojson=SAMPLE_AOI,
            target_gsd_m=20.0,
            preprocessing_fingerprint="v1",
            layer_name="B04",
        )
        assert k1 != k2

        arr = np.arange(100, dtype=np.float32).reshape(10, 10)
        crs = CRS.from_epsg(32632)
        tf = from_origin(690000, 5335000, 10.0, 10.0)

        p1, src1 = cache.get_or_compute(
            k1, lambda: {"array": arr, "crs": crs, "transform": tf, "meta": {"mirror": "AWS"}}
        )
        assert src1 == "remote_fetch"
        assert np.array_equal(p1["array"], arr)

        p2, src2 = cache.get_or_compute(k1, lambda: (_ for _ in ()).throw(AssertionError("Should hit memory")))
        assert src2 == "memory_cache"

        # Evict memory LRU only -> should hit disk cache
        with cache._lock:
            cache._mem.clear()
        p3, src3 = cache.get_or_compute(k1, lambda: (_ for _ in ()).throw(AssertionError("Should hit disk")))
        assert src3 == "disk_cache"
        assert np.array_equal(p3["array"], arr)
        assert p3["crs"] == crs

    def test_single_flight_dedup_prevents_duplicate_fetches(self, tmp_path: Path) -> None:
        settings = Settings(raster_cache_dir=tmp_path / "rcache_sf")
        cache = PersistentAOIRasterCache(settings=settings)
        key = build_cache_key(
            scene_id="S2B_SF_L1C",
            aoi_geojson=SAMPLE_AOI,
            target_gsd_m=10.0,
            preprocessing_fingerprint="v1",
            layer_name="B08",
        )
        fetch_count = 0
        count_lock = threading.Lock()

        def slow_loader():
            nonlocal fetch_count
            with count_lock:
                fetch_count += 1
            time.sleep(0.15)
            return {
                "array": np.ones((8, 8), dtype=np.float32),
                "crs": CRS.from_epsg(32632),
                "transform": from_origin(690000, 5335000, 10.0, 10.0),
                "meta": {"mirror": "AWS"},
            }

        with ThreadPoolExecutor(max_workers=4) as ex:
            results = list(ex.map(lambda _: cache.get_or_compute(key, slow_loader), range(4)))

        assert fetch_count == 1
        tags = [tag for _, tag in results]
        assert tags.count("remote_fetch") == 1
        assert sum(1 for t in tags if t in ("inflight_dedup", "memory_cache", "disk_cache")) == 3


class TestSentinel1SARParsingAndCompatibility:
    """Verify Sentinel-1 RTC metadata parsing, missing polarization notes, and GRD rejection."""

    def test_dual_pol_rtc_vs_single_pol_vs_raw_grd(self) -> None:
        base_feat = {
            "id": "S1A_IW_GRDH_1SDV_TEST_rtc",
            "collection": "sentinel-1-rtc",
            "bbox": [11.0, 48.0, 12.0, 49.0],
            "properties": {
                "datetime": "2026-10-05T17:06:55Z",
                "platform": "sentinel-1d",
                "sat:orbit_state": "ascending",
                "sat:relative_orbit": 117,
                "sar:instrument_mode": "IW",
                "sar:product_type": "GRD",
                "sar:polarizations": ["VV", "VH"],
                "proj:code": "EPSG:32632",
            },
            "assets": {
                "vv": {"href": "https://sentinel1euwestrtc.blob.core.windows.net/test/vv.tif", "raster:bands": [{"nodata": -32768, "data_type": "float32", "spatial_resolution": 10}]},
                "vh": {"href": "https://sentinel1euwestrtc.blob.core.windows.net/test/vh.tif", "raster:bands": [{"nodata": -32768, "data_type": "float32", "spatial_resolution": 10}]},
            },
        }
        dual = Sentinel1STACClient._parse_feature(base_feat, "sentinel-1-rtc")
        assert dual.compatible_for_rtc_analysis is True
        assert set(dual.polarizations) == {"VV", "VH"}
        assert dual.crs == "EPSG:32632"

        # Single-pol VV only -> compatible with explicit warning that VH ratio is unavailable
        single_feat = json.loads(json.dumps(base_feat))
        del single_feat["assets"]["vh"]
        single_feat["properties"]["sar:polarizations"] = ["VV"]
        single = Sentinel1STACClient._parse_feature(single_feat, "sentinel-1-rtc")
        assert single.compatible_for_rtc_analysis is True
        assert any("VH absent" in n for n in single.compatibility_notes)

        # Raw non-RTC GRD -> explicitly rejected as incompatible
        grd = Sentinel1STACClient._parse_feature(base_feat, "sentinel-1-grd")
        assert grd.compatible_for_rtc_analysis is False
        assert any("not Radiometrically Terrain Corrected" in n for n in grd.compatibility_notes)


class TestLLMAndVLMGuardsAndStructuredToolCalling:
    """Verify genuine LLM tool-calling parsing, numeric grounding guard, and honest VQA blocking."""

    def test_numeric_grounding_verifier_detects_hallucinated_numbers(self) -> None:
        evidence = {"urban_pct": 67.01, "area_km2": 11.09, "vv_mean_db": -3.69}
        ok, bad = verify_numeric_grounding(
            "Urban built-up covers 67.01% (11.09 km²) with SAR VV -3.69 dB.", evidence
        )
        assert ok is True
        assert bad == []

        ok2, bad2 = verify_numeric_grounding(
            "Urban built-up covers 94.5% (42.8 km²) across the region.", evidence
        )
        assert ok2 is False
        assert "94.5" in bad2 and "42.8" in bad2

    def test_vqa_explicitly_blocked_without_vlm_credentials(self) -> None:
        orch = MultimodalOrchestrator()
        resp = orch.answer_query(
            NLQueryRequest(
                query="What spatial pattern do you see visually in the overlay?",
                aoi=SAMPLE_AOI,
            )
        )
        assert resp.status == "vlm_unavailable"
        assert "does NOT substitute text-only JSON" in resp.answer
        assert resp.orchestration_mode == "deterministic_fallback"

    def test_llm_structured_tool_planner_rejects_unregistered_tools(self) -> None:
        settings = Settings(
            llm_provider="openai",
            llm_model="gpt-4o-mini",
            llm_api_key="sk-test-fake-unit-only",
        )
        client = GeospatialLLMClient(settings=settings)
        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": None,
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "compute_spectral_index",
                                    "arguments": json.dumps({"index_type": "NDVI"}),
                                }
                            },
                            {
                                "function": {
                                    "name": "fabricated_magic_tool",
                                    "arguments": "{}",
                                }
                            },
                        ],
                    }
                }
            ]
        }
        with patch("httpx.Client.post", return_value=mock_resp):
            plan = client.plan_tool_calls(
                user_query="Compute NDVI for this AOI",
                workspace_context={"has_aoi": True},
                conversation_history=[],
                tool_schemas=[{"name": "compute_spectral_index", "description": "NDVI", "parameters": {"type": "object"}}],
            )
        assert len(plan.tool_calls) == 1
        assert plan.tool_calls[0].tool_name == "compute_spectral_index"
        assert plan.tool_calls[0].arguments["index_type"] == "NDVI"

    def test_vlm_visual_qa_attaches_real_base64_png_when_configured(self, tmp_path: Path) -> None:
        from PIL import Image

        png_path = tmp_path / "overlay.png"
        Image.new("RGBA", (16, 16), (0, 128, 255, 255)).save(png_path, format="PNG")
        settings = Settings(
            vlm_provider="openai",
            vlm_model="gpt-4o-mini",
            vlm_api_key="sk-test-vlm-unit-only",
        )
        client = GeospatialLLMClient(settings=settings)
        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": "Qualitative visual observation: a uniform blue water cluster occupies the frame."
                    }
                }
            ]
        }
        with patch("httpx.Client.post", return_value=mock_resp) as mock_post:
            res = client.run_visual_question_answering(
                user_query="Describe the spatial pattern in the overlay.",
                image_paths=[("Test overlay", png_path)],
                deterministic_summary={"scene_id": "TEST"},
            )
        assert res.available is True
        assert res.images_inspected == ["Test overlay"]
        assert "Qualitative visual observation" in (res.answer or "")
        # Verify real data:image/png;base64 payload was transmitted
        sent_json = mock_post.call_args.kwargs["json"]
        user_content = sent_json["messages"][1]["content"]
        assert any(
            item.get("type") == "image_url" and item["image_url"]["url"].startswith("data:image/png;base64,")
            for item in user_content
        )


class TestMigrationsJobRecoveryAndSeasonalAudit:
    """Verify idempotent migrations, restart job recovery, and seasonal compatibility checks."""

    def test_migrations_and_job_recovery_on_restart(self) -> None:
        engine = get_engine()
        run_migrations(engine)
        migs = list_applied_migrations(engine)
        versions = {m["version"] for m in migs}
        assert "v001_phase3_core_schema" in versions
        assert "v002_phase4_multimodal_and_corroboration" in versions
        assert "v003_phase4_conversations" in versions

        # Simulate a job left in 'running' state before a crash/restart
        test_jid = "job_deadbeef0099"
        now = datetime.now(timezone.utc)
        upsert_job_record(
            AsyncJobORM(
                job_id=test_jid,
                job_type="sar_analysis",
                status="running",
                progress_pct=42,
                stage_message="Acquiring SAR",
                cancel_requested=False,
                request_payload_json=json.dumps({"scene_id": "S1_TEST", "collection": "sentinel-1-rtc"}),
                created_at=now,
                started_at=now,
            )
        )
        recovered = recover_interrupted_jobs()
        assert recovered >= 1
        rec = get_job_record(test_jid)
        assert rec is not None
        assert rec.status == "failed"
        assert rec.error_code == "BACKEND_RESTART_INTERRUPTED"

        # Cleanup synthetic test row
        from backend.db.database import db_session
        with db_session() as session:
            row = session.get(AsyncJobORM, test_jid)
            if row is not None:
                session.delete(row)

    def test_seasonal_compatibility_flags_summer_to_autumn(self) -> None:
        from datetime import date

        c1, w1 = _seasonal_compatibility(date(2026, 8, 1), date(2026, 8, 15))
        assert c1.startswith("high")
        assert len(w1) == 0

        c2, w2 = _seasonal_compatibility(date(2026, 8, 15), date(2026, 10, 29))
        assert c2.startswith("low")
        assert len(w2) >= 2

    def test_multimodal_status_and_tools_endpoints(self) -> None:
        client = TestClient(app)
        st = client.get("/api/v1/multimodal/status")
        assert st.status_code == 200
        body = st.json()
        assert "llm" in body and "vlm" in body and "database" in body and "raster_cache" in body
        assert body["database"]["migrations_applied"] >= 3

        tools = client.get("/api/v1/intelligence/tools")
        assert tools.status_code == 200
        names = {t["name"] for t in tools.json()}
        assert {"discover_sar_scenes", "run_sar_backscatter_analysis", "run_optical_sar_fusion"}.issubset(names)
