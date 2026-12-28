from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from pigeon.inference_config import InferenceConfig
from pigeon.modelspecs import ModelSpec
from pigeon.store import DuplicateError, create_store
from pigeon.store.migrations import build_alembic_config, run_migrations
from pigeon.store.sql import normalize_database_url
from pigeon.tokens import hash_token

from .conftest import MODELSPECS_DIR

DATABASE_URL = os.environ.get("PIGEON_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not DATABASE_URL,
    reason="set PIGEON_TEST_DATABASE_URL to run Postgres store tests",
)


def _head_revisions() -> list[str]:
    return ScriptDirectory.from_config(build_alembic_config()).get_heads()


@pytest.fixture
def store():
    assert DATABASE_URL is not None
    s = create_store(
        backend="postgres",
        database_url=DATABASE_URL,
        seed_dir=MODELSPECS_DIR,
        seed=True,
    )
    yield s
    s.close()


@pytest.fixture
def isolated_engine(store):
    """Engine bound to a fresh, empty schema that is dropped afterwards."""
    schema = f"test_mig_{uuid.uuid4().hex[:8]}"
    with store.engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(
        normalize_database_url(DATABASE_URL),
        connect_args={"options": f"-c search_path={schema}"},
    )
    yield engine
    engine.dispose()
    with store.engine.begin() as conn:
        conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))


def test_postgres_create_org_seeds_catalog(store):
    org_id = f"pg-{uuid.uuid4().hex[:8]}"
    store.create_org(org_id, "PG Org")
    names = {row["name"] for row in store.modelspec_versions(org_id)}
    assert "shieldgemma-2b" in names
    assert store.get_modelspec(org_id, "shieldgemma-2b", "3") is not None


def test_postgres_register_duplicate(store):
    org_id = f"pg-{uuid.uuid4().hex[:8]}"
    store.create_org(org_id, "PG Org")
    spec = ModelSpec.model_validate(
        {
            "name": "demo",
            "version": "1",
            "model": {"id": "org/demo", "runtime": "endpoint"},
            "format": "classifier",
            "labels": ["ok"],
        }
    )
    assert store.register_modelspec(org_id, spec) is True
    with pytest.raises(DuplicateError):
        store.register_modelspec(org_id, spec)


def test_postgres_duplicate_org_then_list_still_works(store):
    """IntegrityError must roll back so pooled connections stay usable."""
    org_id = f"pg-{uuid.uuid4().hex[:8]}"
    store.create_org(org_id, "PG Org")
    with pytest.raises(DuplicateError):
        store.create_org(org_id, "Again")
    ids = {row["id"] for row in store.list_orgs()}
    assert org_id in ids


def test_postgres_org_isolation(store):
    a = f"pg-a-{uuid.uuid4().hex[:8]}"
    b = f"pg-b-{uuid.uuid4().hex[:8]}"
    store.create_org(a, "A")
    store.create_org(b, "B")
    private = ModelSpec.model_validate(
        {
            "name": "only-a",
            "version": "1",
            "model": {"id": "org/a", "runtime": "endpoint"},
            "format": "classifier",
            "labels": ["ok"],
        }
    )
    store.register_modelspec(a, private)
    assert store.get_modelspec(a, "only-a", "1") is not None
    assert store.get_modelspec(b, "only-a", "1") is None


def test_postgres_token_create_resolve_revoke(store):
    org_id = f"pg-{uuid.uuid4().hex[:8]}"
    store.create_org(org_id, "PG Org")
    token_hash = hash_token(f"secret-{uuid.uuid4().hex}", "pepper")
    row = store.create_api_token(org_id, "ci", token_hash)
    assert store.resolve_api_token(token_hash)["id"] == row["id"]
    assert store.revoke_api_token(org_id, row["id"]) is True
    assert store.resolve_api_token(token_hash) is None


def test_postgres_policy_versions_enable_and_delete(store):
    org_id = f"pg-{uuid.uuid4().hex[:8]}"
    store.create_org(org_id, "PG Org")
    v1 = store.upsert_policy(org_id, "harass", "cope-b-a4b", "Flag it.", "Harassment")
    v2 = store.upsert_policy(org_id, "harass", "cope-b-a4b", "Flag louder.", "Harassment")
    assert v1 == 1
    assert v2 == 2
    latest = store.get_policy(org_id, "harass")
    assert latest is not None
    assert latest["version"] == 2
    store.enable(
        org_id, "cope-b-a4b", "1", endpoint="https://example.test/infer",
        call_config=InferenceConfig(timeout_s=5, max_retries=0, max_concurrency=2),
    )
    binding = store.get_binding(org_id, "cope-b-a4b")
    assert binding is not None
    assert binding["endpoint"] == "https://example.test/infer"
    expected_config = {"timeout_s": 5, "max_retries": 0, "max_concurrency": 2}
    assert binding["call_config"] == expected_config
    store.enable(org_id, "cope-b-a4b", "1", endpoint="https://example.test/infer")
    assert store.get_binding(org_id, "cope-b-a4b")["call_config"] == expected_config
    store.enable(
        org_id, "cope-b-a4b", "1", endpoint="https://example.test/infer",
        call_config=InferenceConfig(),
    )
    assert store.get_binding(org_id, "cope-b-a4b")["call_config"] is None
    assert binding["enabled"] is True
    store.delete_policies(org_id, "harass")
    assert store.get_policy(org_id, "harass") is None


def test_postgres_seed_is_idempotent(store):
    org_id = f"pg-{uuid.uuid4().hex[:8]}"
    store.create_org(org_id, "PG Org")
    first = store.seed_from_directory(MODELSPECS_DIR, org_id)
    second = store.seed_from_directory(MODELSPECS_DIR, org_id)
    assert first == 0  # already seeded by create_org
    assert second == 0


def test_postgres_migrations_at_head_and_idempotent(store):
    assert store.current_revisions() == _head_revisions()
    assert run_migrations(store.engine) == _head_revisions()


def test_postgres_migrations_round_trip_without_drift(isolated_engine):
    assert run_migrations(isolated_engine) == _head_revisions()
    with isolated_engine.begin() as conn:
        cfg = build_alembic_config(conn)
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")
        command.check(cfg)


def test_postgres_adopts_pre_alembic_database(isolated_engine):
    """A database built by the old SQL runner (policies without base_version)."""
    with isolated_engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE orgs (
                    id TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    created_at DOUBLE PRECISION NOT NULL
                );
                CREATE TABLE api_tokens (
                    id TEXT PRIMARY KEY,
                    org_id TEXT NOT NULL REFERENCES orgs(id),
                    name TEXT NOT NULL,
                    token_hash TEXT NOT NULL UNIQUE,
                    created_at DOUBLE PRECISION NOT NULL,
                    revoked_at DOUBLE PRECISION
                );
                CREATE TABLE policies (
                    org_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    base TEXT NOT NULL,
                    policy_text TEXT NOT NULL,
                    display TEXT NOT NULL,
                    created_at DOUBLE PRECISION NOT NULL,
                    PRIMARY KEY (org_id, name, version)
                );
                CREATE TABLE modelspec_versions (
                    org_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    version TEXT NOT NULL,
                    spec_json TEXT NOT NULL,
                    source TEXT NOT NULL,
                    created_at DOUBLE PRECISION NOT NULL,
                    PRIMARY KEY (org_id, name, version)
                );
                CREATE TABLE org_model_bindings (
                    org_id TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    spec_version TEXT NOT NULL,
                    endpoint TEXT,
                    credential_ref TEXT,
                    enabled BOOLEAN NOT NULL DEFAULT TRUE,
                    PRIMARY KEY (org_id, model_name)
                );
                INSERT INTO orgs (id, display_name, created_at)
                VALUES ('legacy-org', 'Legacy', 1.0);
                """
            )
        )
    assert run_migrations(isolated_engine) == _head_revisions()
    with isolated_engine.connect() as conn:
        command.check(build_alembic_config(conn))
        assert conn.execute(text("SELECT id FROM orgs")).scalars().all() == ["legacy-org"]


def test_postgres_concurrent_policy_upsert_across_pool(store):
    org_id = f"pg-{uuid.uuid4().hex[:8]}"
    store.create_org(org_id, "PG Org")

    def write(i: int) -> int:
        return store.upsert_policy(
            org_id, "concurrent-pol", "cope-b-a4b", f"Rule {i}", "Concurrent"
        )

    with ThreadPoolExecutor(max_workers=6) as pool:
        versions = list(pool.map(write, range(6)))

    assert sorted(versions) == [1, 2, 3, 4, 5, 6]
    latest = store.get_policy(org_id, "concurrent-pol")
    assert latest is not None
    assert latest["version"] == 6


def test_postgres_concurrent_seed_tokens_from_map(store):
    org_id = f"pg-seed-{uuid.uuid4().hex[:8]}"
    secret = f"secret-{uuid.uuid4().hex}"

    def seed(_: int) -> int:
        return store.seed_tokens_from_map({secret: org_id}, pepper="pepper")

    with ThreadPoolExecutor(max_workers=6) as pool:
        counts = list(pool.map(seed, range(6)))

    assert sum(counts) == 1
    assert store.get_org(org_id) is not None
    assert len(store.list_api_tokens(org_id)) == 1


def test_postgres_credentials_crud_and_scoped_tokens(store):
    org_a = f"pg-ca-{uuid.uuid4().hex[:8]}"
    org_b = f"pg-cb-{uuid.uuid4().hex[:8]}"
    store.create_org(org_a, "A")
    store.create_org(org_b, "B")

    created = store.upsert_credential(org_a, "openai", "v1:ct1", description="primary")
    assert created["name"] == "openai"
    assert "ciphertext" not in created
    assert store.get_credential_ciphertext(org_a, "openai") == "v1:ct1"
    assert store.get_credential_ciphertext(org_b, "openai") is None

    rotated = store.upsert_credential(org_a, "openai", "v1:ct2", description="rotated")
    assert rotated["description"] == "rotated"
    assert store.get_credential_ciphertext(org_a, "openai") == "v1:ct2"
    assert [c["name"] for c in store.list_credentials(org_a)] == ["openai"]
    assert store.delete_credential(org_b, "openai") is False
    assert store.delete_credential(org_a, "openai") is True
    assert store.get_credential_ciphertext(org_a, "openai") is None

    token_hash = hash_token(f"scoped-{uuid.uuid4().hex}", "pepper")
    tok = store.create_api_token(
        org_a, "osprey", token_hash, scopes=["classify"], description="Osprey"
    )
    assert tok["scopes"] == ["classify"]
    resolved = store.resolve_api_token(token_hash)
    assert resolved is not None
    assert resolved["scopes"] == ["classify"]
    store.touch_api_token(tok["id"])
    listed = {t["id"]: t for t in store.list_api_tokens(org_a)}
    assert listed[tok["id"]]["last_used_at"] is not None
