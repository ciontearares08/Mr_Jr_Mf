from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, ConfigDict, Field, field_validator

Password = Annotated[str, Field(min_length=12, max_length=256)]


class EmailInput(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def check_email(cls, raw_email: str) -> str:
        try:
            return normalize_email(raw_email)
        except EmailNotValidError as e:
            raise ValueError(f"Invalid email address: {e}") from e


class UserCreate(EmailInput):
    password: Password


class PasswordChange(BaseModel):
    current_password: str
    new_password: Password


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    is_presenter: bool = Field(
        description="Only a presenter can move the demo date (PUT /settings/demo-date)"
    )
    created_at: datetime
    # False for a user who only signs in with Google, so the web app can hide
    # the forms that ask for the current password
    has_password: bool
    # False until the user opened the link in the confirmation email (S9-04)
    email_verified: bool


class AuthProviders(BaseModel):
    """The other ways to sign in that are on (GET /auth/providers)."""

    google: bool


class Token(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int  # seconds until access_token expires


def normalize_email(raw_email: str) -> str:
    result = validate_email(
        raw_email.strip(),
        check_deliverability=False,
    )
    return result.normalized.casefold()


class VerifyEmailRequest(BaseModel):
    # The token from the link in the confirmation email
    token: str


class VerifyEmailResult(BaseModel):
    # ok, or why the link did not confirm the address
    result: Literal["ok", "expired", "invalid"]
