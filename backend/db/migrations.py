"""Idempotent versioned SQLAlchemy schema migrations (PostgreSQL and SQLite compatible)."""

from __future__ import annotations

from datetime import datetime, timezone
import logging
from typing import Any

from sqlalchemy import Connection, Engine, inspect, text

logger = logging.getLogger("satquery.db.migrations")


def _record_migration(conn, version: str, description: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        text(
            "INSERT INTO schema_migrations (version, description, applied_at) "
            "VALUES (:v, :d, :t)"
        ),
        {"v": version, "d": description, "t": now},
    )


def run_migrations(target: Engine | Connection) -> list[str]:
    """Ensure all schema tables and incremental column migrations are applied idempotently."""
    from backend.db.database import Base
    import backend.db.models  # noqa: F401

    # 1. Create any tables that do not yet exist (non-destructive)
    Base.metadata.create_all(bind=target)

    def _apply(conn: Connection) -> list[str]:
        applied: list[str] = []
        insp = inspect(conn)
        existing_versions = set(
            row[0]
            for row in conn.execute(text("SELECT version FROM schema_migrations")).fetchall()
        )
        return _apply_steps(conn, insp, existing_versions, applied)

    if isinstance(target, Connection):
        applied_now = _apply(target)
    else:
        with target.begin() as conn:
            applied_now = _apply(conn)

    if applied_now:
        logger.info("Applied database migrations: %s", ", ".join(applied_now))
    return applied_now


def _apply_steps(conn: Connection, insp: Any, existing_versions: set[str], applied_now: list[str]) -> list[str]:
    if True:

        # v001: Base Phase III tables recorded
        if "v001_phase3_core_schema" not in existing_versions:
            _record_migration(
                conn,
                "v001_phase3_core_schema",
                "Core analysis_records, spectral_index_records, temporal_comparisons, async_jobs tables",
            )
            applied_now.append("v001_phase3_core_schema")

        # v002: Add corroboration_json to temporal_comparisons for existing DBs + SAR/Fusion tables
        if "v002_phase4_multimodal_and_corroboration" not in existing_versions:
            tc_cols = {col["name"] for col in insp.get_columns("temporal_comparisons")}
            if "corroboration_json" not in tc_cols:
                conn.execute(
                    text("ALTER TABLE temporal_comparisons ADD COLUMN corroboration_json TEXT")
                )
            _record_migration(
                conn,
                "v002_phase4_multimodal_and_corroboration",
                "Add corroboration_json to temporal_comparisons and create sar_analysis_records & multimodal_fusion_records",
            )
            applied_now.append("v002_phase4_multimodal_and_corroboration")

        # v003: Persistent multi-turn conversation_messages table
        if "v003_phase4_conversations" not in existing_versions:
            _record_migration(
                conn,
                "v003_phase4_conversations",
                "Create conversation_messages table for multi-turn geospatial NLQ context",
            )
            applied_now.append("v003_phase4_conversations")

        # v004: ORBIT Auth (users, user_sessions), saved_regions, and analysis owner_user_id
        if "v004_orbit_auth_and_regions" not in existing_versions:
            ar_cols = {col["name"] for col in insp.get_columns("analysis_records")}
            if "owner_user_id" not in ar_cols:
                conn.execute(
                    text("ALTER TABLE analysis_records ADD COLUMN owner_user_id VARCHAR(32)")
                )
            _record_migration(
                conn,
                "v004_orbit_auth_and_regions",
                "Add users, user_sessions, saved_regions tables and analysis_records.owner_user_id",
            )
            applied_now.append("v004_orbit_auth_and_regions")

        # v005: ORBIT Hardening (anon_session_hash, job ownership/retry/idempotency, monitor pause/dedup, report share tokens)
        if "v005_orbit_hardening" not in existing_versions:
            ar_cols = {col["name"] for col in insp.get_columns("analysis_records")}
            if "anon_session_hash" not in ar_cols:
                conn.execute(
                    text("ALTER TABLE analysis_records ADD COLUMN anon_session_hash VARCHAR(64)")
                )
            job_cols = {col["name"] for col in insp.get_columns("async_jobs")}
            if "owner_user_id" not in job_cols:
                conn.execute(
                    text("ALTER TABLE async_jobs ADD COLUMN owner_user_id VARCHAR(32)")
                )
            if "idempotency_key" not in job_cols:
                conn.execute(
                    text("ALTER TABLE async_jobs ADD COLUMN idempotency_key VARCHAR(64)")
                )
            if "retry_count" not in job_cols:
                conn.execute(
                    text("ALTER TABLE async_jobs ADD COLUMN retry_count INTEGER DEFAULT 0")
                )
            reg_cols = {col["name"] for col in insp.get_columns("saved_regions")}
            if "monitoring_paused" not in reg_cols:
                conn.execute(
                    text("ALTER TABLE saved_regions ADD COLUMN monitoring_paused BOOLEAN DEFAULT FALSE")
                )
            if "last_checked_at" not in reg_cols:
                conn.execute(
                    text("ALTER TABLE saved_regions ADD COLUMN last_checked_at TIMESTAMP")
                )
            if "last_scene_id" not in reg_cols:
                conn.execute(
                    text("ALTER TABLE saved_regions ADD COLUMN last_scene_id VARCHAR(128)")
                )
            _record_migration(
                conn,
                "v005_orbit_hardening",
                "Add anon_session_hash, job ownership/idempotency/retry, monitor pause/dedup, and report_share_tokens",
            )
            applied_now.append("v005_orbit_hardening")

    return applied_now


def list_applied_migrations(engine: Engine) -> list[dict[str, str]]:
    """Return applied schema migration versions in chronological order."""
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT version, description, applied_at FROM schema_migrations ORDER BY version ASC")
        ).fetchall()
    return [
        {"version": str(r[0]), "description": str(r[1]), "applied_at": str(r[2])}
        for r in rows
    ]
