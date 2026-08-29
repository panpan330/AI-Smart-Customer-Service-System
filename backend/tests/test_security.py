"""Argon2id hasher and JWT service tests (no external services)."""

import time
import uuid

import jwt as pyjwt
import pytest

from app.core.config import Settings
from app.core.security import JWTService, PasswordHasher, jwt_config_valid


def _low_cost_settings(**kwargs) -> Settings:
    base = dict(
        argon2_time_cost=2,
        argon2_memory_cost_kib=1024,
        argon2_parallelism=2,
        argon2_hash_length=32,
        argon2_salt_length=16,
        jwt_secret_key="s" * 40,
    )
    base.update(kwargs)
    return Settings(**base)


def _secret(settings: Settings) -> str:
    return settings.jwt_secret_key.get_secret_value()


class TestPasswordHasher:
    def test_hash_and_verify_success(self):
        hasher = PasswordHasher(_low_cost_settings())
        password = "ExamplePass123!"
        digest = hasher.hash_password(password)
        assert digest != password
        assert hasher.verify_password(password, digest) is True

    def test_verify_wrong_password_returns_false(self):
        hasher = PasswordHasher(_low_cost_settings())
        digest = hasher.hash_password("right-password")
        assert hasher.verify_password("wrong-password", digest) is False

    def test_verify_invalid_hash_returns_false(self):
        hasher = PasswordHasher(_low_cost_settings())
        assert hasher.verify_password("whatever", "not-an-argon2-hash") is False

    def test_hash_is_argon2id(self):
        hasher = PasswordHasher(_low_cost_settings())
        digest = hasher.hash_password("ExamplePass123!")
        assert digest.startswith("$argon2id$")

    def test_needs_rehash_with_older_parameters(self):
        # 用不同（更弱）参数生成的 hash 应被 check_needs_rehash 标记
        weak = PasswordHasher(_low_cost_settings(argon2_time_cost=1, argon2_memory_cost_kib=512))
        current = PasswordHasher(_low_cost_settings())
        digest = weak.hash_password("password")
        assert current.needs_rehash(digest) is True
        fresh = current.hash_password("password")
        assert current.needs_rehash(fresh) is False

    def test_dummy_hash_is_cached_per_instance(self):
        hasher = PasswordHasher(_low_cost_settings())
        first = hasher.dummy_hash()
        second = hasher.dummy_hash()
        assert first == second
        assert first.startswith("$argon2id$")

    def test_dummy_verify_runs_but_never_matches(self):
        hasher = PasswordHasher(_low_cost_settings())
        # 虚拟校验不抛错，但任意密码都不应匹配随机虚拟哈希
        assert hasher.verify_password("any-password", hasher.dummy_hash()) is False

    def test_plaintext_or_hash_never_in_str(self):
        hasher = PasswordHasher(_low_cost_settings())
        password = "SuperSecret123!"
        digest = hasher.hash_password(password)
        assert password not in str(hasher)
        assert digest not in str(hasher)


class TestJwtConfigValidity:
    def test_valid_secret_and_algorithm(self):
        assert jwt_config_valid(_low_cost_settings()) is True

    def test_secret_too_short_is_invalid(self):
        assert jwt_config_valid(_low_cost_settings(jwt_secret_key="short")) is False

    def test_placeholder_secret_is_invalid(self):
        settings = _low_cost_settings(jwt_secret_key="replace_with_secret" * 3)
        assert jwt_config_valid(settings) is False

    def test_empty_secret_is_invalid(self):
        assert jwt_config_valid(_low_cost_settings(jwt_secret_key="")) is False

    def test_non_hs256_algorithm_is_invalid(self):
        assert jwt_config_valid(_low_cost_settings(jwt_algorithm="RS256")) is False


class TestJwtService:
    def _service(self, settings: Settings | None = None) -> JWTService:
        return JWTService(settings or _low_cost_settings())

    def test_create_and_decode_roundtrip(self):
        service = self._service()
        user_id = str(uuid.uuid4())
        token = service.create_token(user_id, role="USER")
        claims = service.decode_token(token)
        assert claims["sub"] == user_id
        assert claims["role"] == "USER"
        assert set(["sub", "jti", "iat", "nbf", "exp", "iss", "aud"]).issubset(claims)
        assert claims["iss"] == "ai-customer-service"
        assert claims["aud"] == "ai-customer-service-web"
        assert uuid.UUID(claims["jti"])

    def test_expired_token_rejected(self):
        service = self._service()
        now = int(time.time())
        expired = pyjwt.encode(
            {
                "sub": str(uuid.uuid4()),
                "jti": str(uuid.uuid4()),
                "iat": now - 200,
                "nbf": now - 200,
                "exp": now - 100,  # 超过 leeway
                "iss": "ai-customer-service",
                "aud": "ai-customer-service-web",
            },
            _secret(_low_cost_settings()),
            algorithm="HS256",
        )
        with pytest.raises(pyjwt.ExpiredSignatureError):
            service.decode_token(expired)

    def test_future_nbf_rejected(self):
        service = self._service()
        now = int(time.time())
        future = pyjwt.encode(
            {
                "sub": str(uuid.uuid4()),
                "jti": str(uuid.uuid4()),
                "iat": now,
                "nbf": now + 100,  # 尚未生效，超过 leeway
                "exp": now + 3600,
                "iss": "ai-customer-service",
                "aud": "ai-customer-service-web",
            },
            _secret(_low_cost_settings()),
            algorithm="HS256",
        )
        with pytest.raises(pyjwt.ImmatureSignatureError):
            service.decode_token(future)

    def test_wrong_issuer_rejected(self):
        service = self._service()
        now = int(time.time())
        wrong_iss = pyjwt.encode(
            {
                "sub": str(uuid.uuid4()),
                "jti": str(uuid.uuid4()),
                "iat": now,
                "nbf": now,
                "exp": now + 3600,
                "iss": "evil-issuer",
                "aud": "ai-customer-service-web",
            },
            _secret(_low_cost_settings()),
            algorithm="HS256",
        )
        with pytest.raises(pyjwt.InvalidIssuerError):
            service.decode_token(wrong_iss)

    def test_wrong_audience_rejected(self):
        service = self._service()
        now = int(time.time())
        wrong_aud = pyjwt.encode(
            {
                "sub": str(uuid.uuid4()),
                "jti": str(uuid.uuid4()),
                "iat": now,
                "nbf": now,
                "exp": now + 3600,
                "iss": "ai-customer-service",
                "aud": "evil-web",
            },
            _secret(_low_cost_settings()),
            algorithm="HS256",
        )
        with pytest.raises(pyjwt.InvalidAudienceError):
            service.decode_token(wrong_aud)

    def test_algorithm_fixed_to_hs256(self):
        # 篡改 header alg 为 none 或 HS384 必须被拒绝，不接受 header 决定算法
        service = self._service()
        now = int(time.time())
        payload = {
            "sub": str(uuid.uuid4()),
            "jti": str(uuid.uuid4()),
            "iat": now,
            "nbf": now,
            "exp": now + 3600,
            "iss": "ai-customer-service",
            "aud": "ai-customer-service-web",
        }
        unsigned = pyjwt.encode(payload, _secret(_low_cost_settings()), algorithm="HS256")
        header_alg_none = unsigned.split(".")[0]  # 篡改 header 后签名不匹配
        header = pyjwt.utils.base64url_decode(header_alg_none + "==").decode()
        import json

        tampered_header = pyjwt.utils.base64url_encode(
            json.dumps(json.loads(header) | {"alg": "none"}).encode()
        ).decode().rstrip("=")
        parts = unsigned.split(".")
        tampered = f"{tampered_header}.{parts[1]}.{parts[2]}"
        with pytest.raises(pyjwt.InvalidTokenError):
            service.decode_token(tampered)

    def test_missing_required_claim_rejected(self):
        service = self._service()
        now = int(time.time())
        missing_sub = pyjwt.encode(
            {
                "jti": str(uuid.uuid4()),
                "iat": now,
                "nbf": now,
                "exp": now + 3600,
                "iss": "ai-customer-service",
                "aud": "ai-customer-service-web",
            },
            _secret(_low_cost_settings()),
            algorithm="HS256",
        )
        with pytest.raises(pyjwt.InvalidTokenError):
            service.decode_token(missing_sub)

    def test_garbage_token_rejected(self):
        service = self._service()
        with pytest.raises(pyjwt.InvalidTokenError):
            service.decode_token("not.a.jwt")

    def test_secret_never_in_error_or_repr(self):
        service = self._service()
        token = service.create_token(str(uuid.uuid4()), role="USER")
        assert _secret(_low_cost_settings()) not in str(service)
        assert token not in str(service)
