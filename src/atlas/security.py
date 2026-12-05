"""Password hashing and opaque token helpers."""

from __future__ import annotations

import hashlib
import secrets
from hmac import compare_digest

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from atlas.config import Settings


class Security:
    """Argon2id password hashing plus opaque session/CSRF tokens."""

    def __init__(self, settings: Settings) -> None:
        self._hasher = PasswordHasher(
            time_cost=settings.argon2_time_cost,
            memory_cost=settings.argon2_memory_cost,
            parallelism=settings.argon2_parallelism,
        )
        # Verifying an unknown username against a real hash keeps the failure
        # path from becoming an obvious timing oracle.
        self._dummy_hash = self._hasher.hash(secrets.token_urlsafe(24))

    def hash_password(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify_password(self, password_hash: str, password: str) -> bool:
        try:
            return self._hasher.verify(password_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def verify_dummy_password(self, password: str) -> None:
        self.verify_password(self._dummy_hash, password)

    @staticmethod
    def new_token() -> str:
        return secrets.token_urlsafe(32)

    @staticmethod
    def token_hash(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @staticmethod
    def tokens_equal(left: str, right: str) -> bool:
        # compare_digest rejects non-ASCII str values; compare UTF-8 bytes so a
        # malformed header becomes a normal CSRF rejection, not a 500.
        return compare_digest(left.encode("utf-8"), right.encode("utf-8"))
