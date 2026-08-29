"""Password hashing (Argon2id) and JWT access-token services.

Hashing/verifying is CPU/memory intensive; async callers must offload these
methods via `anyio.to_thread.run_sync` — see services/auth_service.py.
"""

import os
import time
import uuid
from typing import Any

import jwt as pyjwt
from argon2 import PasswordHasher as Argon2PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.checks import is_missing_or_placeholder
from app.core.config import Settings

_HS256 = "HS256"


def jwt_config_valid(settings: Settings) -> bool:
    """True when JWT auth can be used (non-empty, non-placeholder, >=32-byte secret, HS256)."""
    secret = settings.jwt_secret_key.get_secret_value().strip()
    if len(secret.encode("utf-8")) < 32:
        return False
    if is_missing_or_placeholder(secret):
        return False
    if settings.jwt_algorithm != _HS256:
        return False
    return True


class PasswordHasher:
    """Argon2id hashing with a process-cached dummy hash for timing equalization."""

    def __init__(self, settings: Settings) -> None:
        self._hasher = Argon2PasswordHasher(
            time_cost=settings.argon2_time_cost,
            memory_cost=settings.argon2_memory_cost_kib,
            parallelism=settings.argon2_parallelism,
            hash_len=settings.argon2_hash_length,
            salt_len=settings.argon2_salt_length,
        )
        self._dummy_hash: str | None = None

    def hash_password(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify_password(self, password: str, password_hash: str) -> bool:
        try:
            return self._hasher.verify(password_hash, password)
        except (VerificationError, InvalidHashError):
            return False

    def needs_rehash(self, password_hash: str) -> bool:
        try:
            return self._hasher.check_needs_rehash(password_hash)
        except InvalidHashError:
            return False

    def dummy_hash(self) -> str:
        """A real Argon2id hash of a random in-process value, generated once."""
        if self._dummy_hash is None:
            self._dummy_hash = self._hasher.hash(os.urandom(16).hex())
        return self._dummy_hash

    def verify_dummy(self, password: str) -> None:
        """Run a verification against the dummy hash (result is discarded)."""
        self.verify_password(password, self.dummy_hash())


class JWTService:
    def __init__(self, settings: Settings) -> None:
        self._secret = settings.jwt_secret_key.get_secret_value().strip()
        self._algorithm = settings.jwt_algorithm
        self._expire_seconds = settings.jwt_access_token_expire_seconds
        self._issuer = settings.jwt_issuer
        self._audience = settings.jwt_audience
        self._clock_skew = settings.jwt_clock_skew_seconds

    def create_token(self, user_id: str, role: str) -> str:
        now = int(time.time())
        payload: dict[str, Any] = {
            "sub": user_id,
            "jti": str(uuid.uuid4()),
            "iat": now,
            "nbf": now,
            "exp": now + self._expire_seconds,
            "iss": self._issuer,
            "aud": self._audience,
            "role": role,
        }
        return pyjwt.encode(payload, self._secret, algorithm=_HS256)

    def decode_token(self, token: str) -> dict[str, Any]:
        """Decode and validate a token. Raises pyjwt.InvalidTokenError on any issue."""
        return pyjwt.decode(
            token,
            self._secret,
            algorithms=[_HS256],
            issuer=self._issuer,
            audience=self._audience,
            leeway=self._clock_skew,
            options={
                "require": ["sub", "jti", "iat", "nbf", "exp", "iss", "aud"],
            },
        )
