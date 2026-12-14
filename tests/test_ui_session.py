from __future__ import annotations

from fastapi.testclient import TestClient

from pigeon.main import create_app
from pigeon.settings import Settings

from .conftest import MODELSPECS_DIR

UI_CSRF = {"X-Pigeon-UI": "1"}


def _make_client(tmp_path, *, environment="development"):
    settings = Settings(
        provider="mock",
        modelspecs_dir=MODELSPECS_DIR,
        db_path=tmp_path / "pigeon.db",
        master_token="test-master-token",
        token_pepper="test-pepper",
        bootstrap_tokens={"org-a-token": "org-a"},
        environment=environment,
        credential_key="test-credential-key-32-bytes-long!",
    )
    return TestClient(create_app(settings))


def test_org_session_lifecycle_and_csrf(tmp_path):
    with _make_client(tmp_path) as client:
        # Invalid token is rejected.
        bad = client.post("/v1/session", json={"token": "nope"})
        assert bad.status_code == 401

        # Valid org token sets HttpOnly SameSite=strict cookie.
        login = client.post("/v1/session", json={"token": "org-a-token"})
        assert login.status_code == 200
        body = login.json()
        assert body["kind"] == "org"
        assert body["orgId"] == "org-a"
        assert body["scopes"] == ["*"]
        assert body["tokenId"]
        set_cookie = login.headers.get("set-cookie", "")
        assert "pigeon_session=" in set_cookie
        assert "HttpOnly" in set_cookie
        assert "SameSite=strict" in set_cookie

        # Security headers are present.
        assert login.headers.get("x-content-type-options") == "nosniff"
        assert login.headers.get("x-frame-options") == "DENY"
        assert login.headers.get("referrer-policy") == "no-referrer"

        # GET /v1/session returns current session info.
        me = client.get("/v1/session")
        assert me.status_code == 200
        assert me.json()["orgId"] == "org-a"

        # Cookie-authenticated GET works without CSRF header.
        policies = client.get("/v1/policies")
        assert policies.status_code == 200

        # Cookie-authenticated mutating request WITHOUT X-Pigeon-UI header is rejected (CSRF).
        no_csrf = client.post(
            "/v1/policies",
            json={
                "name": "hate",
                "base": "cope-b-a4b",
                "policyText": "Detect hate speech.",
            },
        )
        assert no_csrf.status_code == 403

        # With X-Pigeon-UI: 1, mutating request succeeds.
        with_csrf = client.post(
            "/v1/policies",
            headers=UI_CSRF,
            json={
                "name": "hate",
                "base": "cope-b-a4b",
                "policyText": "Detect hate speech.",
            },
        )
        assert with_csrf.status_code == 200

        # Save cookie value before logout to verify server-side revocation.
        old_cookie = client.cookies.get("pigeon_session")
        assert old_cookie

        # Logout deletes server-side session and clears cookie.
        logout = client.delete("/v1/session", headers=UI_CSRF)
        assert logout.status_code == 204
        assert client.get("/v1/session").status_code == 401

        # Replaying old cookie after logout fails.
        client.cookies.set("pigeon_session", old_cookie)
        assert client.get("/v1/session").status_code == 401
        assert client.get("/v1/policies").status_code == 401


def test_session_regeneration_invalidates_previous_session(tmp_path):
    with _make_client(tmp_path) as client:
        first = client.post("/v1/session", json={"token": "org-a-token"})
        assert first.status_code == 200
        first_cookie = client.cookies.get("pigeon_session")
        assert first_cookie

        second = client.post("/v1/session", json={"token": "org-a-token"})
        assert second.status_code == 200
        second_cookie = client.cookies.get("pigeon_session")
        assert second_cookie and second_cookie != first_cookie

        # Old session cookie is invalidated server-side.
        client.cookies.set("pigeon_session", first_cookie)
        assert client.get("/v1/session").status_code == 401

        # New session cookie still works.
        client.cookies.set("pigeon_session", second_cookie)
        assert client.get("/v1/session").status_code == 200


def test_revoking_underlying_token_invalidates_ui_session(tmp_path):
    with _make_client(tmp_path) as client:
        # Mint a secondary token via Bearer auth (no CSRF header needed for Bearer).
        minted = client.post(
            "/v1/tokens",
            headers={"Authorization": "Bearer org-a-token"},
            json={"name": "temp-ui", "scopes": ["policies:read"]},
        )
        assert minted.status_code == 201
        tok_id = minted.json()["id"]
        tok_secret = minted.json()["token"]

        # Sign in with the scoped token.
        login = client.post("/v1/session", json={"token": tok_secret})
        assert login.status_code == 200
        assert login.json()["scopes"] == ["policies:read"]
        assert client.get("/v1/policies").status_code == 200
        # Scope enforcement still applies via cookie session.
        assert client.get("/v1/credentials").status_code == 403

        # Revoke the underlying token using the admin bearer token.
        rev = client.delete(
            f"/v1/tokens/{tok_id}",
            headers={"Authorization": "Bearer org-a-token"},
        )
        assert rev.status_code == 204

        # Existing UI session cookie is now immediately rejected.
        assert client.get("/v1/session").status_code == 401
        assert client.get("/v1/policies").status_code == 401


def test_master_session_can_manage_orgs(tmp_path):
    with _make_client(tmp_path) as client:
        login = client.post("/v1/session", json={"token": "test-master-token"})
        assert login.status_code == 200
        assert login.json()["kind"] == "master"

        orgs = client.get("/v1/admin/orgs")
        assert orgs.status_code == 200

        # Cookie mutation to /v1/admin/orgs requires CSRF header.
        no_csrf = client.post(
            "/v1/admin/orgs",
            json={"id": "new-org", "displayName": "New Org"},
        )
        assert no_csrf.status_code == 403

        ok = client.post(
            "/v1/admin/orgs",
            headers=UI_CSRF,
            json={"id": "new-org", "displayName": "New Org"},
        )
        assert ok.status_code == 201


def test_spa_static_serving_and_api_404_preservation(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text("<html><body>Pigeon UI</body></html>")
    (assets / "app.js").write_text("console.log('ok');")
    monkeypatch.setenv("PIGEON_UI_DIST_DIR", str(dist))

    with _make_client(tmp_path) as client:
        root = client.get("/")
        assert root.status_code == 200
        assert "Pigeon UI" in root.text
        assert "script-src 'self'" in root.headers["content-security-policy"]

        spa_route = client.get("/policies/123")
        assert spa_route.status_code == 200
        assert "Pigeon UI" in spa_route.text

        asset = client.get("/assets/app.js")
        assert asset.status_code == 200
        assert "console.log" in asset.text

        # Unknown /v1/* paths must still return JSON 404, not index.html.
        api_404 = client.get("/v1/does-not-exist")
        assert api_404.status_code == 404
        assert "Pigeon UI" not in api_404.text


def test_failed_login_preserves_existing_session_and_handles_unicode(tmp_path):
    with _make_client(tmp_path) as client:
        login = client.post("/v1/session", json={"token": "org-a-token"})
        assert login.status_code == 200

        # Non-ASCII token should return 401 cleanly (not 500 TypeError).
        bad_unicode = client.post("/v1/session", json={"token": "tökén-🔑"})
        assert bad_unicode.status_code == 401

        # Existing valid session is still intact after failed login.
        assert client.get("/v1/session").status_code == 200


def test_master_token_rotation_invalidates_existing_master_session(tmp_path):
    db_path = tmp_path / "pigeon.db"
    settings_v1 = Settings(
        provider="mock",
        modelspecs_dir=MODELSPECS_DIR,
        db_path=db_path,
        master_token="master-v1",
        token_pepper="same-pepper",
        bootstrap_tokens={"org-a-token": "org-a"},
        environment="development",
        credential_key="test-credential-key-32-bytes-long!",
    )
    with TestClient(create_app(settings_v1)) as client1:
        login = client1.post("/v1/session", json={"token": "master-v1"})
        assert login.status_code == 200
        assert login.json()["tokenId"] is None
        cookie = client1.cookies.get("pigeon_session")
        assert cookie

    # Rotate master_token while keeping the same DB and token_pepper.
    settings_v2 = Settings(
        provider="mock",
        modelspecs_dir=MODELSPECS_DIR,
        db_path=db_path,
        master_token="master-v2",
        token_pepper="same-pepper",
        bootstrap_tokens={"org-a-token": "org-a"},
        environment="development",
        credential_key="test-credential-key-32-bytes-long!",
    )
    with TestClient(create_app(settings_v2)) as client2:
        client2.cookies.set("pigeon_session", cookie)
        assert client2.get("/v1/session").status_code == 401
        assert client2.get("/v1/admin/orgs").status_code == 401


def test_master_session_can_switch_active_org(tmp_path):
    with _make_client(tmp_path) as client:
        # Org sessions cannot call /v1/session/org.
        assert client.post("/v1/session", json={"token": "org-a-token"}).status_code == 200
        assert (
            client.post("/v1/session/org", headers=UI_CSRF, json={"orgId": "org-a"}).status_code
            == 403
        )

        # Sign in as master: initially cannot access org routes directly.
        assert client.post("/v1/session", json={"token": "test-master-token"}).status_code == 200
        assert client.get("/v1/models").status_code == 403

        # Switching to unknown org returns 404.
        assert (
            client.post(
                "/v1/session/org", headers=UI_CSRF, json={"orgId": "does-not-exist"}
            ).status_code
            == 404
        )

        # Switch to org-a: now both admin and org routes work.
        switched = client.post(
            "/v1/session/org", headers=UI_CSRF, json={"orgId": "org-a"}
        )
        assert switched.status_code == 200
        assert switched.json() == {
            "kind": "master",
            "orgId": "org-a",
            "tokenId": None,
            "scopes": ["*"],
        }
        assert client.get("/v1/models").status_code == 200
        assert client.get("/v1/policies").status_code == 200
        assert client.get("/v1/admin/orgs").status_code == 200

        # Clearing orgId returns to master-only view.
        cleared = client.post(
            "/v1/session/org", headers=UI_CSRF, json={"orgId": None}
        )
        assert cleared.status_code == 200
        assert cleared.json()["orgId"] is None
        assert client.get("/v1/models").status_code == 403


