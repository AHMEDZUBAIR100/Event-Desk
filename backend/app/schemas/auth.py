from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.security import validate_password_strength
from app.models.user import UserRole
from app.schemas.users import UserRead


class RegisterRequest(BaseModel):
    """Payload for public self-registration."""

    email: EmailStr
    password: str = Field(
        ...,
        description=(
            "Plaintext password (10-128 characters with uppercase, lowercase, digit, and symbol)"
        ),
    )
    full_name: str = Field(
        ...,
        min_length=1,
        max_length=255,
        description="Display name",
    )
    role: UserRole = UserRole.ATTENDEE

    @field_validator("password")
    @classmethod
    def check_password_strength(cls, value: str) -> str:
        return validate_password_strength(value)

    @field_validator("full_name")
    @classmethod
    def check_full_name_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Full name cannot be blank.")
        return stripped


class LoginRequest(BaseModel):
    """Payload for credential-based login."""

    email: EmailStr
    password: str = Field(
        ...,
        min_length=1,
        max_length=128,
        description="Plaintext password",
    )


class RefreshRequest(BaseModel):
    """Payload for refreshing an access token."""

    refresh_token: str = Field(
        ...,
        min_length=1,
        description="Opaque refresh token issued at login or on the previous refresh",
    )


class LogoutRequest(BaseModel):
    """Payload for revoking the current refresh token."""

    refresh_token: str = Field(
        ...,
        min_length=1,
        description="Opaque refresh token to revoke",
    )


class TokenPair(BaseModel):
    """Access/refresh token pair returned by the API."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = Field(
        ...,
        description="Access-token lifetime in seconds",
    )


class AuthResponse(TokenPair):
    """Token pair plus the authenticated user's public profile."""

    user: UserRead
