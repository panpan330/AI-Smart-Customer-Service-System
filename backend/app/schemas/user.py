"""User response schema (API output uses lowercase enum values, RFC3339 UTC)."""

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict

from app.db.models.user import User


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str | None
    phone: str | None
    role: str
    status: str
    created_at: datetime

    @classmethod
    def from_user(cls, user: User) -> "UserOut":
        return cls(
            id=user.id,
            email=user.email,
            phone=user.phone,
            role=user.role.lower(),
            status=user.status.lower(),
            created_at=user.created_at.replace(tzinfo=UTC),
        )
