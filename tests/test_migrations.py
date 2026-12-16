from __future__ import annotations

from alembic import command
from alembic.script import ScriptDirectory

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
