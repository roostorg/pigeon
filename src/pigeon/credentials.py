"""Authenticated encryption (AES-256-GCM) for org-scoped upstream credentials."""

from __future__ import annotations

import base64
import os
import re

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

_FORMAT_VERSION = "v1"
_NONCE_BYTES = 12
_KEY_BYTES = 32
_HKDF_SALT = b"pigeon-credential-store-v1"
_HKDF_INFO = b"org-credential-aead-aes256gcm"

# Credential names: alphanumeric start, then alphanumeric/._- up to 64 chars.
CREDENTIAL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
MAX_SECRET_LENGTH = 8192


class CredentialCryptoError(ValueError):
    """Raised when a stored credential cannot be decrypted or validated."""


def validate_credential_name(name: str) -> str:
    if not isinstance(name, str) or not CREDENTIAL_NAME_RE.fullmatch(name):
        raise ValueError(
            "credential name must be 1-64 characters (letters, digits, '.', '_', '-') "
            "starting with a letter or digit"
        )
    return name


def validate_credential_secret(secret: str) -> str:
    if not isinstance(secret, str) or not secret or "\x00" in secret:
        raise ValueError("credential secret must be a non-empty string without null bytes")
    if len(secret) > MAX_SECRET_LENGTH:
        raise ValueError(f"credential secret exceeds maximum length of {MAX_SECRET_LENGTH}")
    return secret


class CredentialCipher:
    """Encrypts and decrypts org-scoped credentials bound to (org_id, name)."""

    def __init__(self, master_key: str) -> None:
        if not master_key:
            raise ValueError("credential master key must be non-empty")
        derived = HKDF(
            algorithm=hashes.SHA256(),
            length=_KEY_BYTES,
            salt=_HKDF_SALT,
            info=_HKDF_INFO,
        ).derive(master_key.encode("utf-8"))
        self._aead = AESGCM(derived)

    @staticmethod
    def _aad(org_id: str, name: str) -> bytes:
        return f"{org_id}\x00{name}".encode("utf-8")

    def encrypt(self, org_id: str, name: str, plaintext: str) -> str:
        nonce = os.urandom(_NONCE_BYTES)
        ct = self._aead.encrypt(nonce, plaintext.encode("utf-8"), self._aad(org_id, name))
        encoded = base64.urlsafe_b64encode(nonce + ct).decode("ascii")
        return f"{_FORMAT_VERSION}:{encoded}"

    def decrypt(self, org_id: str, name: str, token: str) -> str:
        prefix, sep, payload = token.partition(":")
        if sep != ":" or prefix != _FORMAT_VERSION or not payload:
            raise CredentialCryptoError("credential could not be decrypted")
        try:
            raw = base64.urlsafe_b64decode(payload.encode("ascii"))
        except Exception as exc:
            raise CredentialCryptoError("credential could not be decrypted") from exc
        if len(raw) <= _NONCE_BYTES:
            raise CredentialCryptoError("credential could not be decrypted")
        nonce, ct = raw[:_NONCE_BYTES], raw[_NONCE_BYTES:]
        try:
            pt = self._aead.decrypt(nonce, ct, self._aad(org_id, name))
        except InvalidTag as exc:
            raise CredentialCryptoError("credential could not be decrypted") from exc
        return pt.decode("utf-8")
