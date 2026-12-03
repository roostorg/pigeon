from __future__ import annotations

import pytest

from pigeon.registry import Registry
from pigeon.store import Store

from .conftest import MODELSPECS_DIR


@pytest.fixture
def registry(tmp_path) -> Registry:
    store = Store(tmp_path / "pigeon.db", seed_dir=MODELSPECS_DIR)
    store.create_org("org-a", "Org A")
    store.create_org("org-b", "Org B")
    return Registry(store)


def test_list_signals_exposes_classifiers_not_byop_bases(registry: Registry):
    summaries = registry.list_signals("org-a")
    ids = {item.id for item in summaries}
    assert "shieldgemma-2b" in ids
    assert "cope-b-a4b" not in ids
    assert "shieldstral" not in ids


def test_list_models_includes_bases_and_model_card_urls(registry: Registry):
    models = registry.list_models("org-a")
    by_id = {item.id: item for item in models}
    assert set(by_id) >= {"shieldgemma-2b", "cope-b-a4b", "shieldstral"}
    gemma = by_id["shieldgemma-2b"]
    assert gemma.modelId == "google/shieldgemma-2b"
    assert gemma.modelCardUrl == "https://huggingface.co/google/shieldgemma-2b"
    assert gemma.enabled is True
    assert by_id["cope-b-a4b"].kind == "byop"
    assert by_id["cope-b-a4b"].modelId == "zentropi-ai/cope-b-a4b"
    assert by_id["cope-b-a4b"].modelCardUrl == "https://huggingface.co/zentropi-ai/cope-b-a4b"


def test_list_signals_includes_bound_policies(registry: Registry):
    registry.store.upsert_policy("org-a", "harass", "cope-b-a4b", "Flag it.", "Harassment")
    summaries = registry.list_signals("org-a")
    custom = next(item for item in summaries if item.id == "harass")
    assert custom.kind == "byop"
    assert custom.base == "cope-b-a4b"
    assert custom.modelId == "zentropi-ai/cope-b-a4b"


def test_resolve_unknown_version_raises(registry: Registry):
    registry.list_signals("org-a")
    with pytest.raises(KeyError, match="unknown model"):
        registry.resolve("org-a", "shieldgemma-2b@99")


def test_resolve_unversioned_uses_binding_pin(registry: Registry):
    registry.list_signals("org-a")
    resolved = registry.resolve("org-a", "shieldgemma-2b")
    assert resolved.version == "3"
    assert resolved.bound_policy is None


def test_resolve_overlays_org_endpoint(registry: Registry):
    registry.store.enable(
        "org-a", "shieldgemma-2b", "3", endpoint="https://org-a.example/infer"
    )
    resolved = registry.resolve("org-a", "shieldgemma-2b")
    assert resolved.modelspec.model.endpoint == "https://org-a.example/infer"
    other = registry.resolve("org-b", "shieldgemma-2b")
    assert other.modelspec.model.endpoint != "https://org-a.example/infer"


def test_register_stays_in_caller_org(registry: Registry):
    from pigeon.modelspecs import ModelSpec

    spec = ModelSpec.model_validate(
        {
            "name": "only-a",
            "version": "1",
            "model": {"id": "x/y", "runtime": "endpoint"},
            "format": "classifier",
            "labels": ["x"],
        }
    )
    registry.store.register_modelspec("org-a", spec)
    registry.store.enable("org-a", "only-a", "1")
    ids_a = {item.id for item in registry.list_signals("org-a")}
    ids_b = {item.id for item in registry.list_signals("org-b")}
    assert "only-a" in ids_a
    assert "only-a" not in ids_b
