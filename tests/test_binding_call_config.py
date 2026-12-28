from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from pigeon.main import create_app

MODEL = "cope-b-a4b"
BINDING = f"/v1/modelspecs/{MODEL}/binding/call-config"
IMPORT = f"{BINDING}/import"
UI = {"X-Pigeon-UI": "1"}
CONFIG = {"timeout_s": 12, "max_retries": 0, "max_concurrency": 3}
YAML = "call_config:\n  timeout_s: 12\n  max_retries: 0\n  max_concurrency: 3\n"


def _catalog_model(client, headers=None):
    models = client.get("/v1/models", headers=headers).json()["models"]
    return next(model for model in models if model["id"] == MODEL)


def test_yaml_preview_import_and_json_edit_preserve_binding(settings, auth):
    settings = replace(
        settings,
        credential_key="test-key-not-for-production",
        bootstrap_tokens={**settings.bootstrap_tokens, "test-other-token": "test-other-org"},
    )
    with TestClient(create_app(settings)) as client:
        # Seed the other org's binding for the same model to check isolation.
        other = {"Authorization": "Bearer test-other-token"}
        assert _catalog_model(client, other)["callConfig"] is None
        assert client.post(
            "/v1/credentials", headers=auth,
            json={"name": "test-credential", "secret": "test-provider-key"},
        ).status_code == 201
        binding_url = f"/v1/modelspecs/{MODEL}/enable"
        assert client.post(binding_url, headers=auth, json={
            "version": "1", "endpoint": "https://inference.example.test",
            "credential_ref": "test-credential",
        }).status_code == 200
        limited = client.post("/v1/tokens", headers=auth, json={
            "name": "test-writer", "scopes": ["models:write"],
        })
        assert limited.status_code == 201
        writer = {"Authorization": f"Bearer {limited.json()['token']}"}

        assert client.post(IMPORT, headers=writer, json={
            "text": YAML, "dry_run": True,
        }).json() == {"call_config": CONFIG}
        assert _catalog_model(client, auth)["callConfig"] is None
        assert client.post(IMPORT, headers=writer, json={"text": YAML}).status_code == 200
        model = _catalog_model(client, auth)
        assert model["callConfig"] == CONFIG
        assert model["version"] == "1"
        assert model["endpoint"] == "https://inference.example.test"
        assert model["credentialRef"] == "test-credential"
        assert _catalog_model(client, other)["callConfig"] is None

        assert client.put(BINDING, headers=writer, json={"call_config": {}}).status_code == 200
        assert _catalog_model(client, auth)["callConfig"] is None
        exported = client.get(f"/v1/modelspecs/{MODEL}/export", headers=auth)
        assert "call_config" not in exported.text
        assert client.post("/v1/modelspecs/import", headers=auth, json={
            "text": f"{exported.text}\n{YAML}", "dry_run": True,
        }).status_code == 422


@pytest.mark.parametrize("text", [
    "call_config: [",
    "call_config: {max_retries: true}",
    "call_config: {max_retries: 1}\nendpoint: https://inference.example.test",
])
def test_binding_yaml_rejects_invalid_or_unrelated_settings(client, auth, text):
    _catalog_model(client, auth)
    assert client.post(IMPORT, headers=auth, json={"text": text}).status_code == 422
    assert _catalog_model(client, auth)["callConfig"] is None


def test_binding_call_settings_require_enabled_model_and_write_scope(client, auth):
    path = "/v1/modelspecs/nonexistent/binding/call-config"
    assert client.put(path, headers=auth, json={"call_config": CONFIG}).status_code == 404
    assert client.post(f"{path}/import", headers=auth, json={"text": YAML}).status_code == 404
    _catalog_model(client, auth)
    assert client.put(BINDING, headers=auth, json={"call_config": CONFIG}).status_code == 200

    limited = client.post("/v1/tokens", headers=auth, json={
        "name": "test-reader", "scopes": ["classify"],
    }).json()["token"]
    reader = {"Authorization": f"Bearer {limited}"}
    assert client.put(BINDING, headers=reader, json={"call_config": {}}).status_code == 403
    assert client.post(IMPORT, headers=reader, json={"text": YAML}).status_code == 403
    assert _catalog_model(client, reader)["callConfig"] is None


def test_admin_ui_session_can_preview_and_save_call_settings(client):
    assert client.post("/v1/session", json={"token": "dev-token"}).status_code == 200
    assert _catalog_model(client)["enabled"]
    assert client.post(IMPORT, json={"text": YAML, "dry_run": True}).status_code == 403
    assert client.put(BINDING, json={"call_config": CONFIG}).status_code == 403
    preview = client.post(IMPORT, headers=UI, json={"text": YAML, "dry_run": True})
    assert preview.status_code == 200
    assert _catalog_model(client)["callConfig"] is None
    assert client.put(BINDING, headers=UI, json=preview.json()).status_code == 200
    assert _catalog_model(client)["callConfig"] == CONFIG
