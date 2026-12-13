"""Phase VI production readiness tests: rate limiting, readiness probe, and semantic grounding."""

from fastapi.testclient import TestClient

from backend.core.rate_limit import SlidingWindowRateLimiter
from backend.main import app
from backend.services.llm_provider import verify_semantic_grounding


def test_readiness_endpoint():
    client = TestClient(app)
    resp = client.get("/api/v1/ready")
    assert resp.status_code == 200
    data = resp.json()
    assert data["ready"] is True
    assert data["database_ok"] is True
    assert data["locked_checkpoint_present"] is True


def test_rate_limiter_enforces_429_and_retry_after():
    limiter = SlidingWindowRateLimiter(general_rpm=2, heavy_rpm=1, llm_rpm=2, llm_daily_limit=5)
    ok1, _, _ = limiter.check("1.2.3.4", "/api/v1/model/baseline")
    ok2, _, _ = limiter.check("1.2.3.4", "/api/v1/model/baseline")
    ok3, retry, msg = limiter.check("1.2.3.4", "/api/v1/model/baseline")
    assert ok1 is True and ok2 is True and ok3 is False
    assert retry >= 1
    assert "Too many requests" in msg


def test_semantic_grounding_blocks_causal_and_ungrounded_ids():
    evidence = {
        "scene_id": "S2C_43PGQ_20261123_0_L1C",
        "acquisition_date": "2026-11-23",
        "mean": 0.25,
    }
    ok_good, issues_good = verify_semantic_grounding(
        "On 2026-11-23 (S2C_43PGQ_20261123_0_L1C), mean NDVI is 0.25.",
        evidence,
    )
    assert ok_good is True
    assert issues_good == []

    ok_bad, issues_bad = verify_semantic_grounding(
        "This proves confirmed deforestation on 2026-01-01 in S2A_FAKE999999_0_L1C.",
        evidence,
    )
    assert ok_bad is False
    assert any("unsupported_causal_claim" in i for i in issues_bad)
    assert any("ungrounded_scene_id" in i for i in issues_bad)
    assert any("ungrounded_date" in i for i in issues_bad)
