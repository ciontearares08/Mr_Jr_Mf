import datetime
import uuid

from sqlalchemy import Boolean, DateTime, String, false, func
from sqlalchemy.orm import Mapped, mapped_column

from api.db.base import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, nullable=False
    )
    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        nullable=False,
    )
    # None for users singing in with OAuth (see OAuthAccount)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    # The presenter moves the demo date (S5-33). Only the demo seed or the
    # database sets it: no route can make a user a presenter.
    is_presenter: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    # When the user opened the link in the confirmation email (S9-04), or
    # signed in with Google, which has checked the address. None until then.
    email_verified_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True)
    )

    @property
    def has_password(self) -> bool:
        """False for a user who only signs in with Google."""
        return self.password_hash is not None

    @property
    def email_verified(self) -> bool:
        return self.email_verified_at is not None
