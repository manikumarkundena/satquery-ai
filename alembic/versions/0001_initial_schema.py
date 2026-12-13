"""Initial SatQuery AI schema (PostgreSQL & SQLite compatible).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-12
"""
from __future__ import annotations

from alembic import op
from sqlalchemy.engine import Connection

import backend.db.models  # noqa: F401
from backend.db.database import Base

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind: Connection = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    bind: Connection = op.get_bind()
    Base.metadata.drop_all(bind=bind)
