from __future__ import annotations

from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import text

from pigeon.store import SqliteStore
from pigeon.store.migrations import BASELINE_REVISION, build_alembic_config


def test_alembic_history_is_linear_from_baseline():
    script = ScriptDirectory.from_config(build_alembic_config())
    assert script.get_bases() == [BASELINE_REVISION]
    assert len(script.get_heads()) == 1


def test_sqlite_migrations_match_schema_metadata(tmp_path):
    store = SqliteStore(tmp_path / "check.db", seed=False)
    try:
        with store.engine.connect() as conn:
            command.check(build_alembic_config(conn))
    finally:
        store.close()


def test_sqlite_inference_upgrade_preserves_existing_bindings(tmp_path):
    db_path = tmp_path / "existing.db"
    store = SqliteStore(db_path, seed=False)
    try:
        with store.engine.begin() as conn:
            command.downgrade(build_alembic_config(conn), "20261213_120000")
            conn.execute(
                text("INSERT INTO org_model_bindings "
                     "(org_id, model_name, spec_version, endpoint, credential_ref, enabled) "
                     "VALUES (:org, :name, :version, :endpoint, :credential, :enabled)"),
                {"org": "test-org", "name": "test-model", "version": "2",
                 "endpoint": "https://inference.example.test", "credential": "test-ref",
                 "enabled": True},
            )
    finally:
        store.close()

    migrated = SqliteStore(db_path, seed=False)
    try:
        assert migrated.get_binding("test-org", "test-model") == {
            "org_id": "test-org",
            "model_name": "test-model",
            "spec_version": "2",
            "endpoint": "https://inference.example.test",
            "credential_ref": "test-ref",
            "enabled": True,
            "call_config": None,
        }
    finally:
        migrated.close()
