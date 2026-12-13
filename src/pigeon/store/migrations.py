"""Programmatic Alembic migration runner and pre-Alembic database adoption."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Connection, Engine, inspect, text

ALEMBIC_SCRIPT_LOCATION = Path(__file__).resolve().parent / "alembic"
BASELINE_REVISION = "20261206_200400"
_PG_MIGRATION_LOCK_KEY = "pigeon_alembic_migrations"


def build_alembic_config(connection: Optional[Connection] = None) -> Config:
    """Build an Alembic Config pointing at the packaged migration scripts."""
    cfg = Config()
    cfg.set_main_option("script_location", str(ALEMBIC_SCRIPT_LOCATION))
    if connection is not None:
        cfg.attributes["connection"] = connection
    return cfg


def _migrate_sqlite_legacy_modelspecs_org_scope(conn: Connection) -> None:
    """Copy a pre-org-scoped SQLite catalog into every existing org (prototype DBs)."""
    inspector = inspect(conn)
    if "modelspec_versions" not in inspector.get_table_names():
        return
    cols = {col["name"] for col in inspector.get_columns("modelspec_versions")}
    if not cols or "org_id" in cols:
        return

    old_rows = conn.execute(text("SELECT * FROM modelspec_versions")).mappings().all()
    if not old_rows:
        conn.execute(text("DROP TABLE modelspec_versions"))
        conn.execute(
            text(
                """
                CREATE TABLE modelspec_versions (
                    org_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    version TEXT NOT NULL,
                    spec_json TEXT NOT NULL,
                    source TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    PRIMARY KEY (org_id, name, version)
                )
                """
            )
        )
        return

    org_ids = [r["id"] for r in conn.execute(text("SELECT id FROM orgs")).mappings().all()]
    if not org_ids:
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS modelspec_versions_global_stash (
                    name TEXT NOT NULL,
                    version TEXT NOT NULL,
                    spec_json TEXT NOT NULL,
                    source TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    PRIMARY KEY (name, version)
                )
                """
            )
        )
        conn.execute(
            text(
                "INSERT OR IGNORE INTO modelspec_versions_global_stash "
                "(name, version, spec_json, source, created_at) "
                "SELECT name, version, spec_json, source, created_at "
                "FROM modelspec_versions"
            )
        )
        conn.execute(text("DROP TABLE modelspec_versions"))
        conn.execute(
            text(
                """
                CREATE TABLE modelspec_versions (
                    org_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    version TEXT NOT NULL,
                    spec_json TEXT NOT NULL,
                    source TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    PRIMARY KEY (org_id, name, version)
                )
                """
            )
        )
        return

    # Recover cleanly if a previous startup crashed after creating the temp table.
    conn.execute(text("DROP TABLE IF EXISTS modelspec_versions_v2"))
    conn.execute(
        text(
            """
            CREATE TABLE modelspec_versions_v2 (
                org_id TEXT NOT NULL,
                name TEXT NOT NULL,
                version TEXT NOT NULL,
                spec_json TEXT NOT NULL,
                source TEXT NOT NULL,
                created_at REAL NOT NULL,
                PRIMARY KEY (org_id, name, version)
            )
            """
        )
    )
    for org_id in org_ids:
        for row in old_rows:
            conn.execute(
                text(
                    "INSERT INTO modelspec_versions_v2 "
                    "(org_id, name, version, spec_json, source, created_at) "
                    "VALUES (:org_id, :name, :version, :spec_json, :source, :created_at)"
                ),
                {
                    "org_id": org_id,
                    "name": row["name"],
                    "version": row["version"],
                    "spec_json": row["spec_json"],
                    "source": row["source"],
                    "created_at": row["created_at"],
                },
            )
    conn.execute(text("DROP TABLE modelspec_versions"))
    conn.execute(text("ALTER TABLE modelspec_versions_v2 RENAME TO modelspec_versions"))


def _ensure_baseline_tables(conn: Connection) -> None:
    """Create any missing baseline tables matching BASELINE_REVISION (20261206_200400)."""
    existing = set(inspect(conn).get_table_names())
    if "api_tokens" not in existing:
        conn.execute(
            text(
                """
                CREATE TABLE api_tokens (
                    id TEXT PRIMARY KEY,
                    org_id TEXT NOT NULL REFERENCES orgs(id),
                    name TEXT NOT NULL,
                    token_hash TEXT NOT NULL UNIQUE,
                    created_at DOUBLE PRECISION NOT NULL,
                    revoked_at DOUBLE PRECISION
                )
                """
            )
        )
    if "policies" not in existing:
        conn.execute(
            text(
                """
                CREATE TABLE policies (
                    org_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    base TEXT NOT NULL,
                    base_version TEXT,
                    policy_text TEXT NOT NULL,
                    display TEXT NOT NULL,
                    created_at DOUBLE PRECISION NOT NULL,
                    PRIMARY KEY (org_id, name, version)
                )
                """
            )
        )
    if "modelspec_versions" not in existing:
        conn.execute(
            text(
                """
                CREATE TABLE modelspec_versions (
                    org_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    version TEXT NOT NULL,
                    spec_json TEXT NOT NULL,
                    source TEXT NOT NULL,
                    created_at DOUBLE PRECISION NOT NULL,
                    PRIMARY KEY (org_id, name, version)
                )
                """
            )
        )
    if "org_model_bindings" not in existing:
        conn.execute(
            text(
                """
                CREATE TABLE org_model_bindings (
                    org_id TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    spec_version TEXT NOT NULL,
                    endpoint TEXT,
                    credential_ref TEXT,
                    enabled BOOLEAN NOT NULL DEFAULT TRUE,
                    PRIMARY KEY (org_id, model_name)
                )
                """
            )
        )


def _adopt_pre_alembic_database(conn: Connection, cfg: Config) -> None:
    """Stamp an existing pre-Alembic database at the baseline revision."""
    inspector = inspect(conn)
    tables = set(inspector.get_table_names())
    if "alembic_version" in tables or "orgs" not in tables:
        return

    if "policies" in tables:
        policy_cols = {col["name"] for col in inspector.get_columns("policies")}
        if "base_version" not in policy_cols:
            conn.execute(text("ALTER TABLE policies ADD COLUMN base_version TEXT"))

    if conn.dialect.name == "sqlite":
        _migrate_sqlite_legacy_modelspecs_org_scope(conn)

    # Stamping skips the baseline's DDL, so create any baseline tables older DBs lack,
    # leaving post-baseline tables/columns for `command.upgrade(cfg, "head")`.
    _ensure_baseline_tables(conn)
    command.stamp(cfg, BASELINE_REVISION)


def run_migrations(engine: Engine) -> list[str]:
    """Upgrade the database to the latest Alembic head revision.

    Serializes concurrent startups on PostgreSQL with a transaction-scoped
    advisory lock and transparently adopts pre-Alembic databases.
    """
    with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            conn.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                {"key": _PG_MIGRATION_LOCK_KEY},
            )
        cfg = build_alembic_config(connection=conn)
        _adopt_pre_alembic_database(conn, cfg)
        command.upgrade(cfg, "head")
        return list(MigrationContext.configure(conn).get_current_heads())


def current_revisions(engine: Engine) -> list[str]:
    """Return the currently applied Alembic revision head(s)."""
    with engine.connect() as conn:
        return list(MigrationContext.configure(conn).get_current_heads())
