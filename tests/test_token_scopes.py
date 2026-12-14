from __future__ import annotations

import time
from fastapi.testclient import TestClient

from pigeon.main import create_app
from pigeon.settings import Settings

from .conftest import MODELSPECS_DIR

MASTER_HEADERS = {"Authorization": "Bearer test-master-token"}


def _make_client(tmp_path):
    settings = Settings(
        provider="mock",
        modelspecs_dir=MODELSPECS_DIR,
        db_path=tmp_path / "pigeon.db",
        master_token="test-master-token",
        token_pepper="test-pepper",
        bootstrap_tokens={"admin-a": "org-a", "admin-b": "org-b"},
        environment="development",
        credential_key="test-credential-key-32-bytes-long!",
    )
    return TestClient(create_app(settings))


def test_scoped_tokens_isolate_per_system_capabilities(tmp_path):
    with _make_client(tmp_path) as client:
        h_admin_a = {"Authorization": "Bearer admin-a"}

        # Mint a classify-only token for Osprey.
        osprey = client.post(
            "/v1/tokens",
            headers=h_admin_a,
            json={
                "name": "osprey-prod",
                "description": "Osprey rules runtime",
                "scopes": ["classify"],
            },
        )
        assert osprey.status_code == 201
        osprey_body = osprey.json()
        assert osprey_body["scopes"] == ["classify"]
        assert osprey_body["description"] == "Osprey rules runtime"
        h_osprey = {"Authorization": f"Bearer {osprey_body['token']}"}

        # Osprey can discover models and classify, and inspect its own metadata.
        assert client.get("/v1/modelspecs", headers=h_osprey).status_code == 200
        assert client.get("/v1/models", headers=h_osprey).status_code == 200
        assert (
            client.post(
                "/v1/classify",
                headers=h_osprey,
                json={"model": "shieldgemma-2b", "input": {"text": "hello"}},
            ).status_code
            == 200
        )
        me = client.get("/v1/tokens/me", headers=h_osprey)
        assert me.status_code == 200
        assert me.json() == {
            "orgId": "org-a",
            "tokenId": osprey_body["id"],
            "scopes": ["classify"],
        }

        # Osprey cannot manage policies, credentials, or tokens.
        assert client.get("/v1/policies", headers=h_osprey).status_code == 403
        assert (
            client.post(
                "/v1/policies",
                headers=h_osprey,
                json={"name": "p1", "base": "cope-b-a4b", "policyText": "Flag."},
            ).status_code
            == 403
        )
        assert client.get("/v1/credentials", headers=h_osprey).status_code == 403
        assert client.get("/v1/tokens", headers=h_osprey).status_code == 403

        # Listing tokens shows visibility metadata (including lastUsedAt) and never plaintext.
        listed = client.get("/v1/tokens", headers=h_admin_a)
        assert listed.status_code == 200
        assert osprey_body["token"] not in listed.text
        by_id = {t["id"]: t for t in listed.json()["tokens"]}
        osprey_meta = by_id[osprey_body["id"]]
        assert osprey_meta["scopes"] == ["classify"]
        assert osprey_meta["description"] == "Osprey rules runtime"
        assert osprey_meta["lastUsedAt"] is not None


def test_tokens_manage_prevents_privilege_escalation_and_cross_org_revoke(tmp_path):
    with _make_client(tmp_path) as client:
        h_admin_a = {"Authorization": "Bearer admin-a"}
        h_admin_b = {"Authorization": "Bearer admin-b"}

        # Mint a delegated token manager that only holds tokens:manage + classify.
        mgr = client.post(
            "/v1/tokens",
            headers=h_admin_a,
            json={"name": "token-mgr", "scopes": ["tokens:manage", "classify"]},
        )
        assert mgr.status_code == 201
        h_mgr = {"Authorization": f"Bearer {mgr.json()['token']}"}

        # Can mint a classify token (subset of its own scopes).
        ok = client.post(
            "/v1/tokens",
            headers=h_mgr,
            json={"name": "worker", "scopes": ["classify"]},
        )
        assert ok.status_code == 201

        # Cannot escalate to wildcard or credentials:manage.
        assert (
            client.post(
                "/v1/tokens",
                headers=h_mgr,
                json={"name": "escalated", "scopes": ["credentials:manage"]},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/v1/tokens",
                headers=h_mgr,
                json={"name": "wildcard"},
            ).status_code
            == 403
        )

        # Cannot revoke a token holding scopes it lacks (the org's wildcard admin token).
        tokens = client.get("/v1/tokens", headers=h_admin_a).json()["tokens"]
        admin_id = next(t["id"] for t in tokens if t["scopes"] == ["*"])
        assert client.delete(f"/v1/tokens/{admin_id}", headers=h_mgr).status_code == 403

        # Org B cannot revoke Org A's token.
        worker_id = ok.json()["id"]
        assert client.delete(f"/v1/tokens/{worker_id}", headers=h_admin_b).status_code == 404
        assert client.delete(f"/v1/tokens/{worker_id}", headers=h_admin_a).status_code == 204


def test_delegated_tokens_cannot_outlive_the_minting_token(tmp_path):
    with _make_client(tmp_path) as client:
        expires = time.time() + 3600
        mgr = client.post(
            "/v1/tokens",
            headers={"Authorization": "Bearer admin-a"},
            json={"name": "mgr", "scopes": ["tokens:manage", "classify"], "expiresAt": expires},
        ).json()["token"]
        h_mgr = {"Authorization": f"Bearer {mgr}"}

        for expires_at in (None, expires + 60):
            denied = client.post(
                "/v1/tokens",
                headers=h_mgr,
                json={"name": "w", "scopes": ["classify"], "expiresAt": expires_at},
            )
            assert denied.status_code == 403
        allowed = client.post(
            "/v1/tokens",
            headers=h_mgr,
            json={"name": "w", "scopes": ["classify"], "expiresAt": expires - 60},
        )
        assert allowed.status_code == 201


def test_expired_token_is_rejected(tmp_path):
    with _make_client(tmp_path) as client:
        created = client.post(
            "/v1/admin/orgs/org-a/tokens",
            headers=MASTER_HEADERS,
            json={
                "name": "already-expired",
                "scopes": ["classify"],
                "expiresAt": time.time() - 10,
            },
        )
        assert created.status_code == 201
        token = created.json()["token"]
        assert (
            client.get("/v1/modelspecs", headers={"Authorization": f"Bearer {token}"}).status_code
            == 401
        )
