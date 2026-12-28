"""SQLAlchemy Core table definitions shared by SQLite, Postgres, and Alembic."""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    Column,
    Double,
    ForeignKey,
    Integer,
    JSON,
    MetaData,
    Table,
    Text,
    true,
)

metadata = MetaData()

orgs = Table(
    "orgs",
    metadata,
    Column("id", Text, primary_key=True),
    Column("display_name", Text, nullable=False),
    Column("created_at", Double, nullable=False),
)

api_tokens = Table(
    "api_tokens",
    metadata,
    Column("id", Text, primary_key=True),
    Column("org_id", Text, ForeignKey("orgs.id"), nullable=False),
    Column("name", Text, nullable=False),
    Column("token_hash", Text, nullable=False, unique=True),
    Column("scopes", Text, nullable=True),
    Column("description", Text, nullable=True),
    Column("created_at", Double, nullable=False),
    Column("expires_at", Double, nullable=True),
    Column("last_used_at", Double, nullable=True),
    Column("revoked_at", Double, nullable=True),
)

org_credentials = Table(
    "org_credentials",
    metadata,
    Column("org_id", Text, ForeignKey("orgs.id"), primary_key=True),
    Column("name", Text, primary_key=True),
    Column("ciphertext", Text, nullable=False),
    Column("description", Text, nullable=True),
    Column("created_at", Double, nullable=False),
    Column("updated_at", Double, nullable=False),
)

ui_sessions = Table(
    "ui_sessions",
    metadata,
    Column("session_hash", Text, primary_key=True),
    Column("kind", Text, nullable=False),
    Column("org_id", Text, nullable=True),
    Column("token_id", Text, nullable=True),
    Column("created_at", Double, nullable=False),
    Column("expires_at", Double, nullable=False),
)

policies = Table(
    "policies",
    metadata,
    Column("org_id", Text, primary_key=True),
    Column("name", Text, primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("base", Text, nullable=False),
    Column("base_version", Text, nullable=True),
    Column("policy_text", Text, nullable=False),
    Column("display", Text, nullable=False),
    Column("created_at", Double, nullable=False),
)

modelspec_versions = Table(
    "modelspec_versions",
    metadata,
    Column("org_id", Text, primary_key=True),
    Column("name", Text, primary_key=True),
    Column("version", Text, primary_key=True),
    Column("spec_json", Text, nullable=False),
    Column("source", Text, nullable=False),
    Column("created_at", Double, nullable=False),
)

org_model_bindings = Table(
    "org_model_bindings",
    metadata,
    Column("org_id", Text, primary_key=True),
    Column("model_name", Text, primary_key=True),
    Column("spec_version", Text, nullable=False),
    Column("endpoint", Text, nullable=True),
    Column("credential_ref", Text, nullable=True),
    Column("call_config", JSON(none_as_null=True), nullable=True),
    Column("enabled", Boolean, nullable=False, server_default=true()),
)
