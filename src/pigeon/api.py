from __future__ import annotations

import hmac
import secrets
import time
from typing import Awaitable, Callable, Optional

import yaml
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse

from .auth import (
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    AuthContext,
    require_master,
    require_org,
)
from .classify import classify
from .credentials import CredentialCipher, CredentialCryptoError
from .providers.base import ProviderClient
from .providers.inference_calls import InferenceError
from .registry import Registry
from .schemas import (
    BindingCallConfig,
    BindingCallConfigImport,
    ClassifyRequest,
    ClassifyResponse,
    CredentialsResponse,
    CredentialSummary,
    CredentialUpsert,
    ModelSpecCreate,
    ModelSpecEnable,
    ModelSpecImport,
    ModelSpecsResponse,
    ModelsResponse,
    PolicyCreate,
    PolicyResponse,
    SessionCreate,
    SessionOrgSwitch,
    SessionResponse,
    TokenCreate,
    TokenCreatedResponse,
    TokenMeResponse,
    TokensResponse,
    TokenSummary,
)
from .store import DuplicateError
from .tokens import has_any_scope, hash_token, normalize_scopes, scopes_within

GetAuth = Callable[..., Awaitable[AuthContext]]


def _token_summary(row: dict) -> TokenSummary:
    return TokenSummary(
        id=row["id"],
        orgId=row["org_id"],
        name=row["name"],
        scopes=list(row["scopes"]),
        description=row.get("description"),
        createdAt=row["created_at"],
        expiresAt=row.get("expires_at"),
        lastUsedAt=row.get("last_used_at"),
        revokedAt=row.get("revoked_at"),
    )


def _credential_summary(row: dict) -> CredentialSummary:
    return CredentialSummary(
        name=row["name"],
        description=row.get("description"),
        createdAt=row["created_at"],
        updatedAt=row["updated_at"],
    )


def build_router(
    registry: Registry,
    provider: ProviderClient,
    get_auth: GetAuth,
    token_pepper: str,
    credential_cipher: Optional[CredentialCipher] = None,
    *,
    master_token: str = "",
    secure_cookies: bool = True,
) -> APIRouter:
    router = APIRouter()

    def require_scoped_org(*scopes: str):
        async def _dep(auth: AuthContext = Depends(get_auth)) -> str:
            return require_org(auth, *scopes)

        return _dep

    async def get_master(auth: AuthContext = Depends(get_auth)) -> None:
        require_master(auth)

    def _mint_org_token(org_id: str, body: TokenCreate) -> TokenCreatedResponse:
        secret = secrets.token_urlsafe(32)
        try:
            row = registry.store.create_api_token(
                org_id,
                body.name,
                hash_token(secret, token_pepper),
                scopes=body.scopes,
                description=body.description,
                expires_at=body.expiresAt,
            )
        except DuplicateError:
            raise HTTPException(status_code=409, detail="token could not be created")
        return TokenCreatedResponse(
            id=row["id"],
            orgId=org_id,
            name=row["name"],
            scopes=list(row["scopes"]),
            description=row.get("description"),
            createdAt=row["created_at"],
            expiresAt=row.get("expires_at"),
            token=secret,
        )

    @router.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

    # ---- Admin UI HttpOnly Cookie Session ----

    @router.post("/v1/session", response_model=SessionResponse)
    async def create_session(
        body: SessionCreate,
        request: Request,
        response: Response,
    ) -> SessionResponse:
        token = body.token.strip()
        if not token:
            raise HTTPException(status_code=401, detail="invalid token")

        if master_token and hmac.compare_digest(
            token.encode("utf-8"), master_token.encode("utf-8")
        ):
            kind = "master"
            org_id: Optional[str] = None
            stored_token_id: Optional[str] = hash_token(master_token, token_pepper)
            public_token_id: Optional[str] = None
            scopes: list[str] = []
        else:
            row = registry.store.resolve_api_token(hash_token(token, token_pepper))
            if row is None:
                raise HTTPException(status_code=401, detail="invalid token")
            registry.store.touch_api_token(row["id"])
            kind = "org"
            org_id = row["org_id"]
            stored_token_id = row["id"]
            public_token_id = row["id"]
            scopes = list(row.get("scopes") or [])

        session_secret = secrets.token_urlsafe(32)
        registry.store.create_ui_session(
            hash_token(session_secret, token_pepper),
            kind=kind,
            org_id=org_id,
            token_id=stored_token_id,
            expires_at=time.time() + SESSION_TTL_SECONDS,
        )

        # Invalidate any prior session cookie only after the new session is created.
        old_cookie = request.cookies.get(SESSION_COOKIE_NAME)
        if old_cookie:
            registry.store.delete_ui_session(hash_token(old_cookie, token_pepper))

        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=session_secret,
            max_age=SESSION_TTL_SECONDS,
            httponly=True,
            secure=secure_cookies,
            samesite="strict",
            path="/",
        )
        return SessionResponse(
            kind=kind, orgId=org_id, tokenId=public_token_id, scopes=scopes
        )

    @router.get("/v1/session", response_model=SessionResponse)
    async def get_session(auth: AuthContext = Depends(get_auth)) -> SessionResponse:
        return SessionResponse(
            kind=auth.kind,
            orgId=auth.org_id,
            tokenId=auth.token_id,
            scopes=list(auth.scopes),
        )

    @router.post("/v1/session/org", response_model=SessionResponse)
    async def switch_session_org(
        body: SessionOrgSwitch,
        request: Request,
        auth: AuthContext = Depends(get_auth),
    ) -> SessionResponse:
        require_master(auth)
        cookie_val = request.cookies.get(SESSION_COOKIE_NAME)
        if not cookie_val:
            raise HTTPException(
                status_code=400, detail="org switching requires a UI cookie session"
            )
        target_org = body.orgId.strip() if body.orgId else None
        if target_org is not None and registry.store.get_org(target_org) is None:
            raise HTTPException(
                status_code=404, detail=f"organization '{target_org}' not found"
            )
        updated = registry.store.set_ui_session_org(
            hash_token(cookie_val, token_pepper), target_org
        )
        if not updated:
            raise HTTPException(status_code=401, detail="session expired or invalid")
        return SessionResponse(
            kind="master",
            orgId=target_org,
            tokenId=None,
            scopes=["*"] if target_org else [],
        )

    @router.delete("/v1/session", status_code=204)
    async def delete_session(request: Request, response: Response) -> None:
        cookie_val = request.cookies.get(SESSION_COOKIE_NAME)
        if cookie_val:
            registry.store.delete_ui_session(hash_token(cookie_val, token_pepper))
        response.delete_cookie(
            key=SESSION_COOKIE_NAME,
            httponly=True,
            secure=secure_cookies,
            samesite="strict",
            path="/",
        )

    @router.get("/v1/modelspecs", response_model=ModelSpecsResponse)
    async def list_modelspecs(
        org: str = Depends(require_scoped_org("models:read", "classify")),
    ) -> ModelSpecsResponse:
        return ModelSpecsResponse(modelspecs=registry.list_signals(org))

    @router.get("/v1/models", response_model=ModelsResponse)
    async def list_models(auth: AuthContext = Depends(get_auth)) -> ModelsResponse:
        """List available model specs in the caller's org, including model-card links."""
        org = require_org(auth, "models:read", "classify")
        models = registry.list_models(org)
        # Binding details (endpoints, credentials, call limits) are for model
        # administrators; classify-only callers just need what they can call.
        if not has_any_scope(auth.scopes, ("models:read", "models:write")):
            models = [
                m.model_copy(update={"endpoint": None, "credentialRef": None, "callConfig": None})
                for m in models
            ]
        return ModelsResponse(models=models)

    @router.post("/v1/modelspecs", response_model=ModelSpecCreate, status_code=201)
    async def register_modelspec(
        body: ModelSpecCreate,
        org: str = Depends(require_scoped_org("models:write")),
    ) -> ModelSpecCreate:
        try:
            registry.store.register_modelspec(org, body)
        except DuplicateError:
            raise HTTPException(status_code=409, detail="model spec version already exists")
        return body

    @router.post("/v1/modelspecs/{name}/enable")
    async def enable_modelspec(
        name: str,
        body: ModelSpecEnable,
        auth: AuthContext = Depends(get_auth),
    ) -> dict:
        org = require_org(auth, "models:write")
        if body.credential_ref is not None:
            # Binding chooses where the decrypted secret is sent, so it needs the
            # same scope as managing the secret itself.
            require_org(auth, "credentials:manage")
            if registry.store.get_credential_ciphertext(org, body.credential_ref) is None:
                raise HTTPException(
                    status_code=422,
                    detail=f"unknown credential_ref '{body.credential_ref}'",
                )
        try:
            registry.store.enable(
                org, name, body.version, body.endpoint, body.credential_ref,
                call_config=body.call_config,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        return {"name": name, "version": body.version, "enabled": True}

    def save_binding_call_config(org: str, name: str, body: BindingCallConfig) -> None:
        if not registry.store.update_binding_call_config(org, name, body.call_config):
            raise HTTPException(status_code=404, detail="enabled model binding not found")

    @router.put("/v1/modelspecs/{name}/binding/call-config")
    async def set_binding_call_config(
        name: str,
        body: BindingCallConfig,
        org: str = Depends(require_scoped_org("models:write")),
    ) -> BindingCallConfig:
        save_binding_call_config(org, name, body)
        return body

    @router.post("/v1/modelspecs/{name}/binding/call-config/import")
    async def import_binding_call_config(
        name: str,
        body: BindingCallConfigImport,
        org: str = Depends(require_scoped_org("models:write")),
    ) -> BindingCallConfig:
        try:
            config = BindingCallConfig.model_validate(yaml.safe_load(body.text))
        except (yaml.YAMLError, ValueError, RecursionError):
            raise HTTPException(
                status_code=422,
                detail="invalid binding YAML: expected call_config with valid inference limits",
            ) from None
        if not body.dry_run:
            save_binding_call_config(org, name, config)
        elif registry.store.get_binding(org, name) is None:
            raise HTTPException(status_code=404, detail="enabled model binding not found")
        return config

    @router.post("/v1/modelspecs/import")
    async def import_modelspecs(
        body: ModelSpecImport,
        org: str = Depends(require_scoped_org("models:write")),
    ) -> dict:
        try:
            raw = yaml.safe_load(body.text)
            values = raw if isinstance(raw, list) else [raw]
            specs = [ModelSpecCreate.model_validate(value) for value in values]
        except (yaml.YAMLError, ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=f"invalid model spec: {exc}")
        if body.dry_run:
            return {"count": len(specs), "dry_run": True}
        for spec in specs:
            try:
                registry.store.register_modelspec(org, spec, source="import")
            except DuplicateError:
                raise HTTPException(status_code=409, detail=f"{spec.name}@{spec.version} exists")
        return {"count": len(specs), "dry_run": False}

    @router.get("/v1/modelspecs/{name}", response_model=ModelSpecCreate)
    async def get_modelspec(
        name: str,
        org: str = Depends(require_scoped_org("models:read")),
        version: str | None = None,
    ) -> ModelSpecCreate:
        binding = registry.store.get_binding(org, name)
        selected = version or (binding or {}).get("spec_version")
        spec = registry.store.get_modelspec(org, name, selected)
        if spec is None:
            raise HTTPException(status_code=404, detail="model spec version not found")
        return spec

    @router.get("/v1/modelspecs/{name}/export", response_class=PlainTextResponse)
    async def export_modelspec(
        name: str,
        org: str = Depends(require_scoped_org("models:read")),
        version: str | None = None,
    ):
        binding = registry.store.get_binding(org, name)
        selected = version or (binding or {}).get("spec_version")
        spec = registry.store.get_modelspec(org, name, selected)
        if spec is None:
            raise HTTPException(status_code=404, detail="model spec version not found")
        return yaml.safe_dump(spec.model_dump(mode="json"), sort_keys=False)

    @router.post("/v1/classify", response_model=ClassifyResponse)
    async def classify_endpoint(
        req: ClassifyRequest,
        org: str = Depends(require_scoped_org("classify")),
    ) -> ClassifyResponse:
        try:
            version, results = await classify(
                org_id=org,
                model_ref=req.model,
                text=req.input.text,
                media_url=req.input.mediaUrl,
                policy=req.policy,
                registry=registry,
                provider=provider,
                context=req.input.context,
                policies=req.policies,
                credential_cipher=credential_cipher,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except CredentialCryptoError:
            raise HTTPException(
                status_code=500,
                detail="configured credential could not be decrypted",
            )
        except InferenceError as exc:
            raise HTTPException(
                status_code=exc.status,
                detail={
                    502: "inference provider failed",
                    503: "inference provider temporarily unavailable",
                    504: "inference provider timed out",
                }[exc.status],
            ) from None
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        name = req.model.split("@", 1)[0]
        return ClassifyResponse(model=f"{name}@{version}", results=results)

    @router.get("/v1/policies")
    async def list_policies(
        org: str = Depends(require_scoped_org("policies:read")),
    ) -> dict:
        policies = [
            {
                "id": p["name"],
                "version": str(p["version"]),
                "base": p["base"],
                "display": p["display"],
                "policyText": p["policy_text"],
            }
            for p in registry.store.latest_policies(org)
        ]
        return {"policies": policies}

    @router.post("/v1/policies", response_model=PolicyResponse)
    async def create_policy(
        body: PolicyCreate,
        org: str = Depends(require_scoped_org("policies:write")),
    ) -> PolicyResponse:
        registry.store.ensure_org_catalog(org)
        base = registry.store.get_modelspec(org, body.base)
        if base is None or not base.policy_argument:
            raise HTTPException(
                status_code=422,
                detail=f"base '{body.base}' is not a policy-steerable (BYOP) model spec",
            )
        display = body.display or body.name
        version = registry.store.upsert_policy(
            org, body.name, body.base, body.policyText, display
        )
        return PolicyResponse(
            id=body.name, version=str(version), base=body.base, display=display
        )

    @router.delete("/v1/policies/{name}", status_code=204)
    async def delete_policy(
        name: str,
        org: str = Depends(require_scoped_org("policies:write")),
    ) -> None:
        if registry.store.get_policy(org, name) is None:
            raise HTTPException(status_code=404, detail="policy not found")
        registry.store.delete_policies(org, name)

    # ---- Org-scoped upstream credentials (write-only secrets) ----

    @router.post("/v1/credentials", response_model=CredentialSummary, status_code=201)
    async def upsert_credential(
        body: CredentialUpsert,
        org: str = Depends(require_scoped_org("credentials:manage")),
    ) -> CredentialSummary:
        if credential_cipher is None:
            raise HTTPException(
                status_code=503,
                detail="credential store is not configured (set PIGEON_CREDENTIAL_KEY)",
            )
        ciphertext = credential_cipher.encrypt(org, body.name, body.secret)
        row = registry.store.upsert_credential(
            org, body.name, ciphertext, description=body.description
        )
        return _credential_summary(row)

    @router.get("/v1/credentials", response_model=CredentialsResponse)
    async def list_credentials(
        org: str = Depends(require_scoped_org("credentials:manage")),
    ) -> CredentialsResponse:
        rows = registry.store.list_credentials(org)
        return CredentialsResponse(
            credentials=[_credential_summary(row) for row in rows]
        )

    @router.delete("/v1/credentials/{name}", status_code=204)
    async def delete_credential(
        name: str,
        org: str = Depends(require_scoped_org("credentials:manage")),
    ) -> None:
        bound = sorted(
            b["model_name"]
            for b in registry.store.enabled_bindings(org)
            if b.get("credential_ref") == name
        )
        if bound:
            raise HTTPException(
                status_code=409,
                detail=f"credential is bound to models: {', '.join(bound)}",
            )
        if not registry.store.delete_credential(org, name):
            raise HTTPException(status_code=404, detail="credential not found")

    # ---- Org-scoped self-service tokens & visibility ----

    @router.get("/v1/tokens/me", response_model=TokenMeResponse)
    async def token_me(auth: AuthContext = Depends(get_auth)) -> TokenMeResponse:
        org = require_org(auth)
        return TokenMeResponse(
            orgId=org,
            tokenId=auth.token_id or "",
            scopes=list(auth.scopes),
        )

    @router.post("/v1/tokens", response_model=TokenCreatedResponse, status_code=201)
    async def create_org_token(
        body: TokenCreate,
        auth: AuthContext = Depends(get_auth),
    ) -> TokenCreatedResponse:
        org = require_org(auth, "tokens:manage")
        if not scopes_within(auth.scopes, normalize_scopes(body.scopes)):
            raise HTTPException(
                status_code=403,
                detail="cannot grant scopes not held by the calling token",
            )
        if auth.expires_at is not None and (
            body.expiresAt is None or body.expiresAt > auth.expires_at
        ):
            raise HTTPException(
                status_code=403,
                detail="cannot mint a token that outlives the calling token",
            )
        return _mint_org_token(org, body)

    @router.get("/v1/tokens", response_model=TokensResponse)
    async def list_org_tokens(
        org: str = Depends(require_scoped_org("tokens:manage")),
    ) -> TokensResponse:
        return TokensResponse(
            tokens=[_token_summary(row) for row in registry.store.list_api_tokens(org)]
        )

    @router.delete("/v1/tokens/{token_id}", status_code=204)
    async def revoke_org_token(
        token_id: str,
        auth: AuthContext = Depends(get_auth),
    ) -> None:
        org = require_org(auth, "tokens:manage")
        target = next(
            (t for t in registry.store.list_api_tokens(org) if t["id"] == token_id),
            None,
        )
        if target is not None and not scopes_within(auth.scopes, target["scopes"]):
            raise HTTPException(
                status_code=403,
                detail="cannot revoke a token with scopes not held by the calling token",
            )
        if not registry.store.revoke_api_token(org, token_id):
            raise HTTPException(status_code=404, detail="token not found")

    # ---- Master admin APIs ----

    @router.post("/v1/admin/orgs", status_code=201)
    async def create_org(body: dict, _: None = Depends(get_master)) -> dict:
        org_id = body.get("id")
        display_name = body.get("displayName")
        if not isinstance(org_id, str) or not org_id or not isinstance(display_name, str) or not display_name:
            raise HTTPException(status_code=422, detail="id and displayName are required")
        try:
            row = registry.store.create_org(org_id, display_name)
        except DuplicateError:
            raise HTTPException(status_code=409, detail="organization already exists")
        return {"id": row["id"], "displayName": row["display_name"], "createdAt": row["created_at"]}

    @router.get("/v1/admin/orgs")
    async def list_orgs(_: None = Depends(get_master)) -> dict:
        return {
            "orgs": [
                {"id": row["id"], "displayName": row["display_name"], "createdAt": row["created_at"]}
                for row in registry.store.list_orgs()
            ]
        }

    @router.post(
        "/v1/admin/orgs/{org_id}/tokens",
        response_model=TokenCreatedResponse,
        status_code=201,
    )
    async def create_token(
        org_id: str,
        body: TokenCreate,
        _: None = Depends(get_master),
    ) -> TokenCreatedResponse:
        if registry.store.get_org(org_id) is None:
            raise HTTPException(status_code=404, detail="organization not found")
        return _mint_org_token(org_id, body)

    @router.get("/v1/admin/orgs/{org_id}/tokens", response_model=TokensResponse)
    async def list_tokens(
        org_id: str,
        _: None = Depends(get_master),
    ) -> TokensResponse:
        if registry.store.get_org(org_id) is None:
            raise HTTPException(status_code=404, detail="organization not found")
        return TokensResponse(
            tokens=[
                _token_summary(row) for row in registry.store.list_api_tokens(org_id)
            ]
        )

    @router.delete("/v1/admin/orgs/{org_id}/tokens/{token_id}", status_code=204)
    async def revoke_token(org_id: str, token_id: str, _: None = Depends(get_master)) -> None:
        if not registry.store.revoke_api_token(org_id, token_id):
            raise HTTPException(status_code=404, detail="token not found")

    return router
