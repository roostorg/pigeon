from __future__ import annotations

from pathlib import Path
from typing import Optional, Protocol

from ..inference_config import InferenceConfig
from ..modelspecs import ModelSpec


class StoreProtocol(Protocol):
    """Persistence seam used by registry, auth, and the HTTP API."""

    def close(self) -> None: ...

    def create_org(self, org_id: str, display_name: str) -> dict: ...

    def list_orgs(self) -> list[dict]: ...

    def get_org(self, org_id: str) -> Optional[dict]: ...

    def create_api_token(
        self,
        org_id: str,
        name: str,
        token_hash: str,
        *,
        scopes: Optional[list[str]] = None,
        description: Optional[str] = None,
        expires_at: Optional[float] = None,
    ) -> dict: ...

    def list_api_tokens(self, org_id: Optional[str] = None) -> list[dict]: ...

    def revoke_api_token(self, org_id: str, token_id: str) -> bool: ...

    def resolve_api_token(self, token_hash: str) -> Optional[dict]: ...

    def touch_api_token(self, token_id: str) -> None: ...

    def seed_tokens_from_map(self, tokens: dict[str, str], pepper: str = "") -> int: ...

    def upsert_credential(
        self,
        org_id: str,
        name: str,
        ciphertext: str,
        *,
        description: Optional[str] = None,
    ) -> dict: ...

    def list_credentials(self, org_id: str) -> list[dict]: ...

    def get_credential_ciphertext(self, org_id: str, name: str) -> Optional[str]: ...

    def delete_credential(self, org_id: str, name: str) -> bool: ...

    def create_ui_session(
        self,
        session_hash: str,
        *,
        kind: str,
        org_id: Optional[str] = None,
        token_id: Optional[str] = None,
        expires_at: float,
    ) -> dict: ...

    def resolve_ui_session(self, session_hash: str) -> Optional[dict]: ...

    def set_ui_session_org(self, session_hash: str, org_id: Optional[str]) -> bool: ...

    def delete_ui_session(self, session_hash: str) -> bool: ...

    def latest_policies(self, org_id: str) -> list[dict]: ...

    def get_policy(
        self, org_id: str, name: str, version: Optional[int] = None
    ) -> Optional[dict]: ...

    def ensure_org_catalog(self, org_id: str) -> None: ...

    def seed_from_directory(self, directory: Path, org_id: str) -> int: ...

    def register_modelspec(
        self,
        org_id: str,
        spec: ModelSpec,
        source: str = "api",
        ignore_duplicate: bool = False,
    ) -> bool: ...

    def modelspec_versions(
        self, org_id: str, name: Optional[str] = None
    ) -> list[dict]: ...

    def get_modelspec(
        self, org_id: str, name: str, version: Optional[str] = None
    ) -> Optional[ModelSpec]: ...

    def enable(
        self,
        org_id: str,
        modelspec: str,
        version: Optional[str] = None,
        endpoint: Optional[str] = None,
        credential_ref: Optional[str] = None,
        *,
        call_config: InferenceConfig | None = None,
    ) -> None: ...

    def enabled_bindings(self, org_id: str) -> list[dict]: ...

    def get_binding(self, org_id: str, name: str) -> Optional[dict]: ...

    def update_binding_call_config(
        self, org_id: str, name: str, call_config: InferenceConfig
    ) -> bool: ...

    def upsert_policy(
        self, org_id: str, name: str, base: str, policy_text: str, display: str
    ) -> int: ...

    def delete_policies(self, org_id: str, name: str) -> None: ...
