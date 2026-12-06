"""Database engine and session handling (SQLAlchemy 2).

SQLite is the demo default; any SQLAlchemy URL (e.g. PostgreSQL) works through
``DATABASE_URL``.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

DEFAULT_URL = "sqlite:///data/xray.db"


class Base(DeclarativeBase):
    """Declarative base of all ORM models."""


_engine: Engine | None = None
_factory: sessionmaker[Session] | None = None


def init_engine(url: str | None = None) -> Engine:
    """Create (or replace) the global engine and session factory."""
    global _engine, _factory
    url = url or os.environ.get("DATABASE_URL", DEFAULT_URL)
    if url.startswith("postgres://"):  # Render-style URL
        url = url.replace("postgres://", "postgresql://", 1)
    kwargs: dict = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        path = url.split("///", 1)[-1]
        if path and path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
    _engine = create_engine(url, **kwargs)
    _factory = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


def engine() -> Engine:
    """Return the global engine, creating it on first use."""
    return _engine or init_engine()


def new_session() -> Session:
    """Open a new ORM session (caller closes it)."""
    if _factory is None:
        init_engine()
    assert _factory is not None
    return _factory()


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a session per request."""
    db = new_session()
    try:
        yield db
    finally:
        db.close()
