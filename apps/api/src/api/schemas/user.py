from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, ConfigDict, Field, field_validator

from api.schemas.common import GeoJSONPolygon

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


class EmailChange(EmailInput):
    """Change the account's email address (GDPR Art. 16 rectification)."""

    current_password: str


class AccountDeleteRequest(BaseModel):
    """Delete the account and any sole-owned fields (GDPR Art. 17 erasure)."""

    current_password: str | None = None
    confirm: Literal[True]


class SoleOwnedField(BaseModel):
    id: int
    name: str


class AccountDeletionPreview(BaseModel):
    """Fields where the current user is the only owner and that deleting the
    account will also delete."""

    sole_owned_fields: list[SoleOwnedField]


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


class ExportedOAuthAccount(BaseModel):
    provider: str
    created_at: datetime


class ExportedSession(BaseModel):
    id: UUID
    created_at: datetime
    refreshed_at: datetime | None
    expires_at: datetime


class ExportedAllowedEmail(BaseModel):
    email: str
    role: str
    created_at: datetime
    used_at: datetime | None


class ExportedField(BaseModel):
    id: int
    name: str
    role: str
    joined_at: datetime
    area_ha: float
    geometry: GeoJSONPolygon
    sowing_date: date | None
    sowing_window_start: date | None
    sowing_window_end: date | None
    created_at: datetime
    allowed_emails: list[ExportedAllowedEmail] | None = None


class ExportedFieldEvent(BaseModel):
    id: int
    field_id: int
    type: str
    date: date
    amount: float
    unit: str
    created_at: datetime


class UserDataExport(BaseModel):
    """Portable copy of the user's personal data (GDPR Art. 15 & Art. 20)."""

    exported_at: datetime
    user: UserRead
    oauth_accounts: list[ExportedOAuthAccount]
    sessions: list[ExportedSession]
    fields: list[ExportedField]
    events: list[ExportedFieldEvent] = Field(default_factory=list)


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
