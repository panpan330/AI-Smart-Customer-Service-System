"""Auth request/response schema tests (validation and normalization)."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.schemas.auth import LoginRequest, RegisterRequest, TokenUser
from app.schemas.user import UserOut


class TestRegisterRequest:
    def test_email_only(self):
        body = RegisterRequest(
            email="  Alice@Example.COM  ", password="ExamplePass123!"
        )
        assert body.email == "alice@example.com"  # 去空白 + 小写
        assert body.phone is None
        assert body.password == "ExamplePass123!"  # 密码不 trim

    def test_phone_local_cn_normalized_to_e164(self):
        body = RegisterRequest(phone="13812345678", password="ExamplePass123!")
        assert body.phone == "+8613812345678"

    def test_phone_with_country_code(self):
        body = RegisterRequest(phone="+86 138 1234 5678", password="ExamplePass123!")
        assert body.phone == "+8613812345678"

    def test_both_email_and_phone_rejected(self):
        with pytest.raises(ValidationError):
            RegisterRequest(
                email="a@b.com", phone="13812345678", password="ExamplePass123!"
            )

    def test_neither_identity_rejected(self):
        with pytest.raises(ValidationError):
            RegisterRequest(password="ExamplePass123!")

    def test_invalid_email_rejected(self):
        with pytest.raises(ValidationError):
            RegisterRequest(email="not-an-email", password="ExamplePass123!")

    def test_invalid_phone_rejected(self):
        with pytest.raises(ValidationError):
            RegisterRequest(phone="12345", password="ExamplePass123!")

    def test_phone_with_extension_rejected(self):
        with pytest.raises(ValidationError):
            RegisterRequest(phone="13812345678 ext. 123", password="ExamplePass123!")

    def test_password_length_boundaries(self):
        RegisterRequest(email="a@b.com", password="12345678")  # 8 通过
        RegisterRequest(
            email="a@b.com", password="x" * 72
        )  # 72 通过
        with pytest.raises(ValidationError):
            RegisterRequest(email="a@b.com", password="1234567")  # 7 失败
        with pytest.raises(ValidationError):
            RegisterRequest(email="a@b.com", password="x" * 73)  # 73 失败

    def test_password_whitespace_is_not_trimmed(self):
        body = RegisterRequest(email="a@b.com", password="  123456  ")
        assert body.password == "  123456  "

    def test_unknown_field_rejected(self):
        with pytest.raises(ValidationError):
            RegisterRequest(
                email="a@b.com",
                password="ExamplePass123!",
                unexpected_field="x",
            )


class TestLoginRequest:
    def test_account_and_password(self):
        body = LoginRequest(account="alice@example.com", password="ExamplePass123!")
        assert body.account == "alice@example.com"

    def test_unknown_field_rejected(self):
        with pytest.raises(ValidationError):
            LoginRequest(account="a@b.com", password="x", extra="y")


class TestUserOut:
    def test_from_user_maps_role_status_to_lowercase(self):
        user = UserOut(
            id="uuid-1",
            email="alice@example.com",
            phone=None,
            role="user",
            status="active",
            created_at=datetime(2026, 8, 28, 2, 30, 15, 123000, tzinfo=UTC),
        )
        data = user.model_dump(mode="json")
        assert data["role"] == "user"
        assert data["status"] == "active"
        assert data["created_at"].endswith("Z") or "+00:00" in data["created_at"]


class TestTokenUser:
    def test_token_user_shape(self):
        user = UserOut(
            id="uuid-1",
            email="a@b.com",
            phone=None,
            role="user",
            status="active",
            created_at=datetime(2026, 8, 28, tzinfo=UTC),
        )
        token = TokenUser(
            access_token="jwt-token",
            token_type="bearer",
            expires_in=86400,
            user=user,
        )
        assert token.token_type == "bearer"
        assert token.expires_in == 86400
