from __future__ import annotations

from dataclasses import dataclass
import hmac
from typing import Awaitable, Callable, Literal, Optional

from fastapi import Header, HTTPException, Request

from .settings import Settings
from .store import StoreProtocol
from .tokens import has_any_scope, hash_token

SESSION_COOKIE_NAME = "pigeon_session"
UI_CSRF_HEADER = "x-pigeon-ui"
SESSION_TTL_SECONDS = 12 * 60 * 60
_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


@dataclass(frozen=True)
class AuthContext:
    kind: Literal["master", "org"]
    org_id: Optional[str] = None
    token_id: Optional[str] = None
    scopes: tuple[str, ...] = ()
    expires_at: Optional[float] = None


def make_auth(
    settings: Settings, store: StoreProtocol
) -> Callable[..., Awaitable[AuthContext]]:
    async def get_auth(
        request: Request,
        authorization: str = Header(default=""),
    ) -> AuthContext:
        if authorization:
            scheme, _, token = authorization.partition(" ")
            if scheme.lower() != "bearer" or not token.strip():
                raise HTTPException(
                    status_code=401, detail="invalid or missing bearer token"
                )
            token = token.strip()
            if hmac.compare_digest(
                token.encode("utf-8"), settings.master_token.encode("utf-8")
            ):
                return AuthContext(kind="master")
            row = store.resolve_api_token(hash_token(token, settings.token_pepper))
            if row is None:
                raise HTTPException(
                    status_code=401, detail="invalid or missing bearer token"
                )
            store.touch_api_token(row["id"])
            return AuthContext(
                kind="org",
                org_id=row["org_id"],
                token_id=row["id"],
                scopes=tuple(row.get("scopes") or ()),
                expires_at=row.get("expires_at"),
            )

        session_cookie = request.cookies.get(SESSION_COOKIE_NAME)
        if not session_cookie:
            raise HTTPException(
                status_code=401, detail="invalid or missing bearer token"
            )
        if request.method.upper() in _MUTATING_METHODS:
            if request.headers.get(UI_CSRF_HEADER) != "1":
                raise HTTPException(
                    status_code=403, detail="missing UI CSRF header"
                )
        sess = store.resolve_ui_session(
            hash_token(session_cookie, settings.token_pepper)
        )
        if sess is None:
            raise HTTPException(
                status_code=401, detail="session expired or invalid"
            )
        if sess["kind"] == "master":
            expected_master_hash = hash_token(
                settings.master_token, settings.token_pepper
            )
            stored_master_hash = sess.get("token_id") or ""
            if not hmac.compare_digest(stored_master_hash, expected_master_hash):
                raise HTTPException(
                    status_code=401, detail="session expired or invalid"
                )
            active_org = sess.get("org_id")
            return AuthContext(
                kind="master",
                org_id=active_org,
                scopes=("*",) if active_org else (),
            )
        if sess.get("token_id"):
            store.touch_api_token(sess["token_id"])
        return AuthContext(
            kind="org",
            org_id=sess["org_id"],
            token_id=sess["token_id"],
            scopes=tuple(sess.get("scopes") or ()),
            expires_at=sess.get("token_expires_at"),
        )

    return get_auth


def require_org(auth: AuthContext, *required_scopes: str) -> str:
    if not auth.org_id:
        raise HTTPException(
            status_code=403, detail="master token is for admin APIs only"
        )
    if required_scopes and not has_any_scope(auth.scopes, required_scopes):
        needed = " or ".join(required_scopes)
        raise HTTPException(
            status_code=403, detail=f"token lacks required scope ({needed})"
        )
    return auth.org_id


def require_master(auth: AuthContext) -> None:
    if auth.kind != "master":
        raise HTTPException(status_code=403, detail="master token required")
