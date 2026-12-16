"""Alembic environment for Pigeon's SQLAlchemy Core schema."""

from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import URL, engine_from_config, pool

from pigeon.store.schema import metadata
from pigeon.store.sql import normalize_database_url

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = metadata

# Tables managed outside Alembic (legacy pre-Alembic trackers or SQLite stash).
_IGNORED_TABLES = frozenset({"schema_migrations", "modelspec_versions_global_stash"})


def _include_object(obj, name, type_, reflected, compare_to):
    if type_ == "table" and name in _IGNORED_TABLES:
        return False
    return True


def _resolve_url() -> str | URL:
    configured = config.get_main_option("sqlalchemy.url")
    if configured:
        return normalize_database_url(configured)
    env_url = os.environ.get("PIGEON_DATABASE_URL")
    if env_url:
        return normalize_database_url(env_url)
    return URL.create("sqlite", database=os.environ.get("PIGEON_DB_PATH", "pigeon.db"))


def run_migrations_offline() -> None:
    context.configure(
        url=_resolve_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_object=_include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    existing_conn = config.attributes.get("connection")
    if existing_conn is not None:
        context.configure(
            connection=existing_conn,
            target_metadata=target_metadata,
            include_object=_include_object,
            render_as_batch=existing_conn.dialect.name == "sqlite",
        )
        with context.begin_transaction():
            context.run_migrations()
        return

    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = _resolve_url()
    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_object=_include_object,
            render_as_batch=connection.dialect.name == "sqlite",
        )
        with context.begin_transaction():
            context.run_migrations()
    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
