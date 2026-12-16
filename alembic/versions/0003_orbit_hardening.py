"""ORBIT hardening: anon_session_hash, job ownership/retry/idempotency, monitor pause/dedup, report_share_tokens.

Revision ID: 0003_orbit_hardening
Revises: 0002_orbit_auth_and_regions
Create Date: 2026-12-16
"""
from __future__ import annotations

from alembic import op
from sqlalchemy.engine import Connection

import backend.db.models  # noqa: F401
from backend.db.migrations import run_migrations

revision = "0003_orbit_hardening"
down_revision = "0002_orbit_auth_and_regions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind: Connection = op.get_bind()
    run_migrations(bind)


def downgrade() -> None:
    op.drop_table("report_share_tokens")
