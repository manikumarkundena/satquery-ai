"""Idempotent versioned SQLAlchemy schema migrations (PostgreSQL and SQLite compatible)."""

from __future__ import annotations

from datetime import datetime, timezone
import logging

from sqlalchemy import Engine, inspect, text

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


def run_migrations(engine: Engine) -> list[str]:
    """Ensure all schema tables and incremental column migrations are applied idempotently."""
    from backend.db.database import Base
    import backend.db.models  # noqa: F401

    # 1. Create any tables that do not yet exist (non-destructive)
    Base.metadata.create_all(bind=engine)

    applied_now: list[str] = []
    with engine.begin() as conn:
        insp = inspect(conn)
        existing_versions = set(
            row[0]
            for row in conn.execute(text("SELECT version FROM schema_migrations")).fetchall()
        )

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

    if applied_now:
        logger.info("Applied database migrations: %s", ", ".join(applied_now))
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
