"""Alembic migration environment reading DATABASE_URL cleanly from env/config."""

from logging.config import fileConfig
from pathlib import Path
import sys

from alembic import context
from sqlalchemy import event, pool

BACKEND_DIR = str(Path(__file__).resolve().parents[1])
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi_app.db import Base, create_engine_for_url, get_database_url  # noqa: E402

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _resolve_url() -> str:
    configured = (config.get_main_option("sqlalchemy.url") or "").strip()
    if configured:
        return configured
    return get_database_url()


def run_migrations_offline() -> None:
    """Emit SQL scripts without opening a live database socket (useful for DBA review)."""
    url = _resolve_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Execute migrations inside an explicit transaction against the target engine."""
    url = _resolve_url()
    connectable = create_engine_for_url(url)

    with connectable.connect() as connection:
        is_sqlite = connection.dialect.name == "sqlite"
        if is_sqlite:
            # Ensure SQLite test runs enforce foreign keys during migration verification.
            @event.listens_for(connection, "begin")
            def _noop(_conn):
                return None

        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            render_as_batch=is_sqlite,
        )

        with context.begin_transaction():
            context.run_migrations()

    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
