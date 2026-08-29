"""Auth request/response schemas."""

from typing import Self

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.core.identities import normalize_email, normalize_phone
from app.schemas.common import SuccessEnvelope
from app.schemas.user import UserOut


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr | None = None
    phone: str | None = None
    password: str = Field(min_length=8, max_length=72)

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: EmailStr | None) -> EmailStr | None:
        if value is None:
            return None
        return normalize_email(str(value))

    @field_validator("phone")
    @classmethod
    def _normalize_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_phone(value)

    @model_validator(mode="after")
    def _identity_present(self) -> Self:
        if (self.email is None) == (self.phone is None):
            raise ValueError("必须且只能提供一种登录标识（email 或 phone）")
        return self


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account: str = Field(min_length=1)
    password: str


class TokenUser(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class AuthSuccessEnvelope(SuccessEnvelope[TokenUser]):
    pass
