"""SQLAlchemy engine and session lifecycle helpers for PostgreSQL and isolated tests."""

from collections.abc import Generator
import os
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from config import Config

from ..core.errors import DatabaseUnavailableError

_REPO_ROOT = Path(__file__).resolve().parents[3]


def get_database_url() -> str:
    """Resolve DATABASE_URL from environment/Config without falling back to hardcoded credentials."""
    url = (os.getenv("DATABASE_URL") or Config.DATABASE_URL or "").strip()
    if not url:
        raise DatabaseUnavailableError(
            "PostgreSQL DATABASE_URL is not configured yet in backend/.env (MySQL v1 remains active)."
        )
    if url == "sqlite:///./crowdshield_local.db":
        root_db = _REPO_ROOT / "crowdshield_local.db"
        if root_db.exists():
            return f"sqlite:///{root_db.as_posix()}"
    return url


def create_engine_for_url(database_url: str) -> Engine:
    """Create a configured SQLAlchemy Engine supporting PostgreSQL and SQLite test engines."""
    if database_url.startswith("sqlite"):
        engine = create_engine(
            database_url,
            connect_args={"check_same_thread": False},
            future=True,
        )

        @event.listens_for(engine, "connect")
        def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine

    return create_engine(
        database_url,
        pool_pre_ping=True,
        future=True,
    )


def create_session_factory(database_url: str) -> sessionmaker[Session]:
    """Create a reusable SQLAlchemy sessionmaker bound to the specified URL."""
    engine = create_engine_for_url(database_url)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding one transactional Session and guaranteeing cleanup."""
    session_factory = create_session_factory(get_database_url())
    db = session_factory()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
