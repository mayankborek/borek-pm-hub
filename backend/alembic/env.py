"""Alembic environment (async). The database URL comes from app settings unless set explicitly."""

import asyncio
import ssl
from logging.config import fileConfig
from pathlib import Path

from sqlalchemy import pool
from sqlalchemy.engine import Connection, make_url
from sqlalchemy.ext.asyncio import create_async_engine

import app.core.model_registry  # noqa: F401  (registers all models on Base.metadata)
from alembic import context
from app.core.config import get_settings
from app.core.database import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _database_url() -> str:
    # An address set by the caller comes first: the tests set their own database here and wipe it,
    # so reading the settings first would wipe the real one. alembic.ini leaves it empty.
    return config.get_main_option("sqlalchemy.url") or get_settings().database_url


def run_migrations_offline() -> None:
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def _run_async_migrations() -> None:
    connect_args = {}
    ca_path = Path(get_settings().db_ssl_ca_path)
    host = (make_url(_database_url()).host or "").lower()
    if ca_path.is_file() and (host.endswith("supabase.co") or "pooler.supabase.com" in host):
        connect_args["ssl"] = ssl.create_default_context(cafile=str(ca_path))
    engine = create_async_engine(
        _database_url(), poolclass=pool.NullPool, connect_args=connect_args
    )
    async with engine.connect() as connection:
        await connection.run_sync(_do_run_migrations)
    await engine.dispose()


def run_migrations_online() -> None:
    asyncio.run(_run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
