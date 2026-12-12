"""SQLAlchemy 2.0 session and engine management supporting PostgreSQL and local SQLite."""

from __future__ import annotations

from contextlib import contextmanager
from functools import lru_cache
import logging
from pathlib import Path
from typing import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.core.config import Settings, get_settings

logger = logging.getLogger("satquery.db")


class Base(DeclarativeBase):
    """Declarative base for SatQuery AI SQLAlchemy ORM models."""


def resolve_database_url(settings: Settings | None = None) -> str:
    cfg = settings or get_settings()
    if cfg.database_url:
        return cfg.database_url
    db_path = (
        cfg.sqlite_path
        if cfg.sqlite_path.is_absolute()
        else (cfg.repo_root / cfg.sqlite_path)
    )
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{db_path}"


def create_db_engine(database_url: str | None = None) -> Engine:
    url = database_url or resolve_database_url()
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    engine = create_engine(url, future=True, pool_pre_ping=True, connect_args=connect_args)
    return engine


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    url = resolve_database_url()
    engine = create_db_engine(url)
    # Import ORM models and apply idempotent versioned schema migrations
    import backend.db.models  # noqa: F401
    from backend.db.migrations import run_migrations

    run_migrations(engine)
    backend_kind = "PostgreSQL" if url.startswith("postgresql") else "SQLite (SQLAlchemy)"
    logger.info("Initialized persistent database (%s)", backend_kind)
    return engine


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


@contextmanager
def db_session() -> Iterator[Session]:
    factory = get_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
