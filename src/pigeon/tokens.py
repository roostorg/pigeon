from __future__ import annotations

import hashlib
import hmac
import json
from typing import Iterable, Optional

WILDCARD_SCOPE = "*"

VALID_SCOPES = frozenset(
    {
        WILDCARD_SCOPE,
        "classify",
        "models:read",
        "models:write",
        "policies:read",
        "policies:write",
        "credentials:manage",
        "tokens:manage",
    }
)


def hash_token(secret: str, pepper: str) -> str:
    return hmac.new(pepper.encode(), secret.encode(), hashlib.sha256).hexdigest()


def token_hash_matches(secret: str, pepper: str, expected: str) -> bool:
    return hmac.compare_digest(hash_token(secret, pepper), expected)


def normalize_scopes(scopes: Optional[list[str]]) -> list[str]:
    """Validate and normalize a token's scope list.

    None defaults to full org access (['*']) for backwards compatibility.
    """
    if scopes is None:
        return [WILDCARD_SCOPE]
    if not isinstance(scopes, list) or not scopes:
        raise ValueError("scopes must be a non-empty list of scope names")
    cleaned: set[str] = set()
    for item in scopes:
        if not isinstance(item, str) or item not in VALID_SCOPES:
            allowed = ", ".join(sorted(VALID_SCOPES))
            raise ValueError(f"unknown scope '{item}'; allowed scopes: {allowed}")
        cleaned.add(item)
    if WILDCARD_SCOPE in cleaned:
        return [WILDCARD_SCOPE]
    return sorted(cleaned)


def parse_stored_scopes(raw: Optional[str]) -> list[str]:
    """Decode stored JSON scopes (NULL on legacy rows means full org access)."""
    if raw is None:
        return [WILDCARD_SCOPE]
    try:
        data = json.loads(raw)
    except ValueError:
        return []
    if not isinstance(data, list) or not all(isinstance(s, str) for s in data):
        return []
    return list(data)


def has_any_scope(granted: Iterable[str], required: Iterable[str]) -> bool:
    granted_set = set(granted)
    if WILDCARD_SCOPE in granted_set:
        return True
    return any(scope in granted_set for scope in required)


def scopes_within(granted: Iterable[str], requested: Iterable[str]) -> bool:
    """True when every requested scope is held by `granted` (wildcard covers all)."""
    granted_set = set(granted)
    if WILDCARD_SCOPE in granted_set:
        return True
    requested_set = set(requested)
    return WILDCARD_SCOPE not in requested_set and requested_set <= granted_set
