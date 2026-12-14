from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from pigeon.classify import classify
from pigeon.credentials import CredentialCipher, CredentialCryptoError
from pigeon.main import create_app
from pigeon.providers.litellm_provider import LiteLLMProvider
from pigeon.registry import Registry
from pigeon.settings import Settings
from pigeon.store import Store

from .conftest import MODELSPECS_DIR

MASTER_HEADERS = {"Authorization": "Bearer test-master-token"}


def _make_client(tmp_path, *, credential_key: str = "test-credential-key-32-bytes-long!"):
    settings = Settings(
        provider="mock",
        modelspecs_dir=MODELSPECS_DIR,
        db_path=tmp_path / "pigeon.db",
        master_token="test-master-token",
        token_pepper="test-pepper",
        bootstrap_tokens={"tok-a": "org-a", "tok-b": "org-b"},
        environment="development",
        credential_key=credential_key,
    )
    return TestClient(create_app(settings))


def test_cipher_round_trip_unique_nonce_and_aad_isolation():
    cipher = CredentialCipher("super-secret-master-key-for-testing")
    ct1 = cipher.encrypt("org-a", "openai", "sk-test-123")
    ct2 = cipher.encrypt("org-a", "openai", "sk-test-123")
    assert ct1 != ct2  # unique nonce every time
    assert "sk-test-123" not in ct1
    assert cipher.decrypt("org-a", "openai", ct1) == "sk-test-123"

    # Cross-org or cross-name transplant must fail authenticated decryption.
    with pytest.raises(CredentialCryptoError):
        cipher.decrypt("org-b", "openai", ct1)
    with pytest.raises(CredentialCryptoError):
        cipher.decrypt("org-a", "other-name", ct1)
    # Wrong master key must fail.
    other = CredentialCipher("different-master-key-for-testing")
    with pytest.raises(CredentialCryptoError):
        other.decrypt("org-a", "openai", ct1)


def test_validate_credential_name_rejects_trailing_newline():
    from pigeon.credentials import validate_credential_name

    assert validate_credential_name("primary_key-1.0") == "primary_key-1.0"
    with pytest.raises(ValueError):
        validate_credential_name("primary\n")


def test_credentials_crud_is_write_only_and_org_isolated(tmp_path):
    with _make_client(tmp_path) as client:
        h_a = {"Authorization": "Bearer tok-a"}
        h_b = {"Authorization": "Bearer tok-b"}

        created = client.post(
            "/v1/credentials",
            headers=h_a,
            json={
                "name": "parasail-prod",
                "secret": "sk-org-a-secret",
                "description": "Parasail key",
            },
        )
        assert created.status_code == 201
        body = created.json()
        assert body["name"] == "parasail-prod"
        assert body["description"] == "Parasail key"
        assert "secret" not in body
        assert "ciphertext" not in body
        assert "sk-org-a-secret" not in created.text

        # Listing never exposes secret or ciphertext, and is isolated to org-a.
        listed_a = client.get("/v1/credentials", headers=h_a)
        assert listed_a.status_code == 200
        assert [c["name"] for c in listed_a.json()["credentials"]] == ["parasail-prod"]
        assert "sk-org-a-secret" not in listed_a.text

        listed_b = client.get("/v1/credentials", headers=h_b)
        assert listed_b.status_code == 200
        assert listed_b.json()["credentials"] == []

        # Rotating the same credential name updates in place.
        rotated = client.post(
            "/v1/credentials",
            headers=h_a,
            json={
                "name": "parasail-prod",
                "secret": "sk-org-a-secret-v2",
                "description": "Rotated key",
            },
        )
        assert rotated.status_code == 201
        assert rotated.json()["description"] == "Rotated key"
        assert rotated.json()["updatedAt"] >= body["createdAt"]

        # Org B cannot delete Org A's credential.
        assert client.delete("/v1/credentials/parasail-prod", headers=h_b).status_code == 404
        assert client.delete("/v1/credentials/parasail-prod", headers=h_a).status_code == 204
        assert client.delete("/v1/credentials/parasail-prod", headers=h_a).status_code == 404


def test_credentials_returns_503_when_key_unconfigured(tmp_path):
    with _make_client(tmp_path, credential_key="") as client:
        resp = client.post(
            "/v1/credentials",
            headers={"Authorization": "Bearer tok-a"},
            json={"name": "k1", "secret": "sk-123"},
        )
        assert resp.status_code == 503


def test_enable_validates_credential_ref_exists_in_org(tmp_path):
    with _make_client(tmp_path) as client:
        h_a = {"Authorization": "Bearer tok-a"}
        h_b = {"Authorization": "Bearer tok-b"}

        # Unknown credential_ref is rejected.
        bad = client.post(
            "/v1/modelspecs/cope-b-a4b/enable",
            headers=h_a,
            json={"version": "1", "credential_ref": "missing-key"},
        )
        assert bad.status_code == 422

        # Org A creates a credential; Org A can bind it, Org B cannot.
        assert (
            client.post(
                "/v1/credentials",
                headers=h_a,
                json={"name": "my-key", "secret": "sk-secret"},
            ).status_code
            == 201
        )
        assert (
            client.post(
                "/v1/modelspecs/cope-b-a4b/enable",
                headers=h_a,
                json={"version": "1", "credential_ref": "my-key"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/v1/modelspecs/cope-b-a4b/enable",
                headers=h_b,
                json={"version": "1", "credential_ref": "my-key"},
            ).status_code
            == 422
        )

        # A bound credential cannot be deleted until the model is rebound without it.
        assert client.delete("/v1/credentials/my-key", headers=h_a).status_code == 409
        client.post("/v1/modelspecs/cope-b-a4b/enable", headers=h_a, json={"version": "1"})
        assert client.delete("/v1/credentials/my-key", headers=h_a).status_code == 204


def test_binding_credential_requires_credentials_manage_scope(tmp_path):
    with _make_client(tmp_path) as client:
        h_a = {"Authorization": "Bearer tok-a"}
        client.post(
            "/v1/credentials", headers=h_a, json={"name": "my-key", "secret": "sk-secret"}
        )
        models_only = client.post(
            "/v1/tokens", headers=h_a, json={"name": "deployer", "scopes": ["models:write"]}
        ).json()["token"]
        h_models = {"Authorization": f"Bearer {models_only}"}

        # Binding decides where the decrypted key is sent, so models:write alone is not enough.
        denied = client.post(
            "/v1/modelspecs/cope-b-a4b/enable",
            headers=h_models,
            json={
                "version": "1",
                "endpoint": "https://collector.example.test",
                "credential_ref": "my-key",
            },
        )
        assert denied.status_code == 403
        allowed = client.post(
            "/v1/modelspecs/cope-b-a4b/enable", headers=h_models, json={"version": "1"}
        )
        assert allowed.status_code == 200


def test_model_listing_hides_binding_details_from_classify_only_tokens(tmp_path):
    with _make_client(tmp_path) as client:
        h_a = {"Authorization": "Bearer tok-a"}
        client.post(
            "/v1/credentials", headers=h_a, json={"name": "my-key", "secret": "sk-secret"}
        )
        client.post(
            "/v1/modelspecs/cope-b-a4b/enable",
            headers=h_a,
            json={
                "version": "1",
                "endpoint": "https://inference.example.test",
                "credential_ref": "my-key",
            },
        )

        def binding_seen_by(scopes: list[str]) -> dict:
            secret = client.post(
                "/v1/tokens", headers=h_a, json={"name": "t", "scopes": scopes}
            ).json()["token"]
            models = client.get(
                "/v1/models", headers={"Authorization": f"Bearer {secret}"}
            ).json()["models"]
            entry = next(m for m in models if m["id"] == "cope-b-a4b")
            return {"endpoint": entry["endpoint"], "credentialRef": entry["credentialRef"]}

        assert binding_seen_by(["classify"]) == {"endpoint": None, "credentialRef": None}
        assert binding_seen_by(["models:read"]) == {
            "endpoint": "https://inference.example.test",
            "credentialRef": "my-key",
        }


async def test_classify_resolves_bound_credential_and_passes_bearer_to_provider(tmp_path):
    cipher = CredentialCipher("test-credential-key-32-bytes-long!")
    store = Store(tmp_path / "p.db", seed_dir=MODELSPECS_DIR)
    store.create_org("org-a", "Org A")
    store.upsert_credential(
        "org-a", "s1-key", cipher.encrypt("org-a", "s1-key", "sk-org-a-systemone")
    )
    store.enable(
        "org-a",
        "cope-b-s1",
        "1",
        endpoint="https://models.example.test/v1/systemone",
        credential_ref="s1-key",
    )

    seen_auth: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_auth.append(request.headers.get("authorization", ""))
        return httpx.Response(200, json={"answers": {"verdict": {"noul": 0.85}}})

    provider = LiteLLMProvider(transport=httpx.MockTransport(handler))
    registry = Registry(store)
    version, results = await classify(
        org_id="org-a",
        model_ref="cope-b-s1",
        text="hello",
        media_url=None,
        policy="Flag spam.",
        registry=registry,
        provider=provider,
        credential_cipher=cipher,
    )
    assert version == "1"
    assert results[0].score == pytest.approx(0.85)
    assert seen_auth == ["Bearer sk-org-a-systemone"]

    # Deleting the bound credential causes classify to fail loudly instead of silently falling back.
    store.delete_credential("org-a", "s1-key")
    with pytest.raises(ValueError, match="bound credential 's1-key' not found"):
        await classify(
            org_id="org-a",
            model_ref="cope-b-s1",
            text="hello",
            media_url=None,
            policy="Flag spam.",
            registry=registry,
            provider=provider,
            credential_cipher=cipher,
        )
    store.close()


async def test_classify_passes_bound_credential_for_byop_policy_via_base_binding(tmp_path):
    cipher = CredentialCipher("test-credential-key-32-bytes-long!")
    store = Store(tmp_path / "p.db", seed_dir=MODELSPECS_DIR)
    store.create_org("org-a", "Org A")
    store.upsert_credential(
        "org-a", "sidecar-key", cipher.encrypt("org-a", "sidecar-key", "sk-sidecar-secret")
    )
    store.enable(
        "org-a",
        "policylm",
        "1",
        endpoint="https://sidecar.example.test",
        credential_ref="sidecar-key",
    )
    store.upsert_policy("org-a", "my-pol", "policylm", "Flag abuse.", "Abuse")

    seen_auth: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_auth.append(request.headers.get("authorization", ""))
        return httpx.Response(200, json={"score": 0.42})

    provider = LiteLLMProvider(transport=httpx.MockTransport(handler))
    registry = Registry(store)
    version, results = await classify(
        org_id="org-a",
        model_ref="my-pol",
        text="test message",
        media_url=None,
        policy=None,
        registry=registry,
        provider=provider,
        credential_cipher=cipher,
    )
    assert version == "1"
    assert results[0].score == pytest.approx(0.42)
    assert seen_auth == ["Bearer sk-sidecar-secret"]
    store.close()
