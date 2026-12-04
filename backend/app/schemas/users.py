import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.core.security import validate_password_strength
from app.models.user import UserRole


class UserRead(BaseModel):
    """Public/API user representation schema."""

    id: uuid.UUID
    email: EmailStr
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class UserUpdatePassword(BaseModel):
    """Schema for authenticated user password change."""

    old_password: str = Field(
        ...,
        min_length=1,
        max_length=128,
        description="Current plaintext password",
    )
    new_password: str = Field(
        ...,
        description=(
            "New plaintext password (10-128 characters with uppercase, lowercase, digit, and symbol)"
        ),
    )

    @field_validator("new_password")
    @classmethod
    def check_new_password_strength(cls, value: str) -> str:
        return validate_password_strength(value)


class UserUpdateMe(BaseModel):
    """Schema for authenticated user profile and/or password update."""

    full_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
        description="Updated display name",
    )
    old_password: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        description="Current plaintext password (required when changing password)",
    )
    new_password: str | None = Field(
        default=None,
        description=(
            "New plaintext password (10-128 characters with uppercase, lowercase, digit, and symbol)"
        ),
    )

    @field_validator("full_name")
    @classmethod
    def check_full_name_not_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Full name cannot be blank.")
        return stripped

    @field_validator("new_password")
    @classmethod
    def check_new_password_strength(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_password_strength(value)

    @model_validator(mode="after")
    def check_update_fields(self) -> "UserUpdateMe":
        has_old = self.old_password is not None
        has_new = self.new_password is not None
        if has_old != has_new:
            raise ValueError("Both old_password and new_password are required to change password.")
        if self.full_name is None and not has_new:
            raise ValueError("Provide at least full_name or a password change.")
        return self


class AdminUserUpdate(BaseModel):
    """Schema for administrator updates to user accounts."""

    role: UserRole | None = None
    is_active: bool | None = None
    deleted_at: datetime | None = None
    is_deleted: bool | None = None

    model_config = ConfigDict(extra="ignore")

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "AdminUserUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided.")
        return self


class AdminUserListResponse(BaseModel):
    """Paginated list of users returned to administrators."""

    items: list[UserRead]
    total: int
    limit: int
    offset: int
