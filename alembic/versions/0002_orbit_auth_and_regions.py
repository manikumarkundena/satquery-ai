"""Add ORBIT users, user_sessions, saved_regions, and analysis_records.owner_user_id.

Revision ID: 0002_orbit_auth_and_regions
Revises: 0001_initial_schema
Create Date: 2026-12-15
"""
from __future__ import annotations

from alembic import op
from sqlalchemy.engine import Connection

import backend.db.models  # noqa: F401
from backend.db.migrations import run_migrations

revision = "0002_orbit_auth_and_regions"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind: Connection = op.get_bind()
    run_migrations(bind.engine)


def downgrade() -> None:
    op.drop_table("saved_regions")
    op.drop_table("user_sessions")
    op.drop_table("users")
