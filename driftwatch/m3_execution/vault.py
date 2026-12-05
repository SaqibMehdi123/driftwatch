"""BYOK key vault (M3). Model keys are encrypted at rest.

- ``FernetVault``: production. Key material comes from DW_SECRET_KEY (or a
  dedicated DW_VAULT_KEY env when set); keys are never logged or returned.
- ``InMemoryVault``: tests and local dev.
"""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from ..config import get_settings


class VaultError(RuntimeError):
    pass


class FernetVault:
    def __init__(self, secret: str | None = None):
        material = secret or get_settings().secret_key.get_secret_value()
        digest = hashlib.sha256(material.encode()).digest()
        self._fernet = Fernet(base64.urlsafe_b64encode(digest))

    def encrypt(self, plaintext: str) -> str:
        if not plaintext:
            raise VaultError("cannot encrypt empty plaintext")
        return self._fernet.encrypt(plaintext.encode()).decode()

    def decrypt(self, ciphertext: str) -> str:
        try:
            return self._fernet.decrypt(ciphertext.encode()).decode()
        except InvalidToken as e:
            raise VaultError("vault decrypt failed (wrong key or tampered)") from e


class InMemoryVault:
    """Reversible stand-in for tests; NOT for production."""

    def __init__(self) -> None:
        self._store: dict[str, str] = {}
        self._n = 0

    def encrypt(self, plaintext: str) -> str:
        self._n += 1
        token = f"mem_{self._n:08d}"
        self._store[token] = plaintext
        return token

    def decrypt(self, ciphertext: str) -> str:
        if ciphertext not in self._store:
            raise VaultError("in-memory vault decrypt failed")
        return self._store[ciphertext]


def make_vault() -> FernetVault | InMemoryVault:
    settings = get_settings()
    if settings.env == "production":
        return FernetVault()
    if settings.env == "local" or settings.model_backend == "mock":
        # tests/demos: keep determinism; production always Fernet
        return InMemoryVault()
    return FernetVault()
