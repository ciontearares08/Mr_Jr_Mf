"""Periodic cleanup of expired personal data (GDPR Art. 5(1)(e) storage limitation).

Removes rows that are no longer needed for any active feature:
- Unverified user accounts older than 30 days (they cannot own or join fields).
- Unused field_allowed_emails older than 30 days (third-party invitee emails).
- Revoked field_join_codes older than 30 days.
- Expired auth_sessions.

The background worker runs this once per hour. It can also be run by hand:
    python -m api.retention
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from api.db.models.auth_session import AuthSession
from api.db.models.field_allowed_email import FieldAllowedEmail
from api.db.models.field_join_code import FieldJoinCode
from api.db.models.field_member import FieldMember
from api.db.models.user import User

logger = logging.getLogger(__name__)

UNVERIFIED_ACCOUNT_RETENTION = timedelta(days=30)
UNUSED_ALLOWED_EMAIL_RETENTION = timedelta(days=30)
REVOKED_JOIN_CODE_RETENTION = timedelta(days=30)


@dataclass(frozen=True)
class RetentionSummary:
    unverified_users: int
    unused_allowed_emails: int
    revoked_join_codes: int
    expired_sessions: int

    @property
    def total(self) -> int:
        return (
            self.unverified_users
            + self.unused_allowed_emails
            + self.revoked_join_codes
            + self.expired_sessions
        )


def purge_expired_data(db: Session, now: datetime | None = None) -> RetentionSummary:
    """Delete expired rows and commit. Safe to run repeatedly."""
    now = now or datetime.now(UTC)

    unverified_cutoff = now - UNVERIFIED_ACCOUNT_RETENTION
    # Extra safety guard: only delete unverified accounts that have no field
    # memberships (for example a user who changed their email and has not yet
    # confirmed the new address must NOT be deleted).
    has_membership = select(FieldMember.user_id).where(FieldMember.user_id == User.id)
    unverified_result = db.execute(
        delete(User).where(
            User.email_verified_at.is_(None),
            User.created_at < unverified_cutoff,
            ~has_membership.exists(),
        )
    )

    allowed_cutoff = now - UNUSED_ALLOWED_EMAIL_RETENTION
    allowed_result = db.execute(
        delete(FieldAllowedEmail).where(
            FieldAllowedEmail.used_at.is_(None),
            FieldAllowedEmail.created_at < allowed_cutoff,
        )
    )

    code_cutoff = now - REVOKED_JOIN_CODE_RETENTION
    code_result = db.execute(
        delete(FieldJoinCode).where(
            FieldJoinCode.revoked_at.is_not(None),
            FieldJoinCode.revoked_at < code_cutoff,
        )
    )

    session_result = db.execute(delete(AuthSession).where(AuthSession.expires_at < now))

    db.commit()
    summary = RetentionSummary(
        unverified_users=unverified_result.rowcount or 0,
        unused_allowed_emails=allowed_result.rowcount or 0,
        revoked_join_codes=code_result.rowcount or 0,
        expired_sessions=session_result.rowcount or 0,
    )
    if summary.total > 0:
        logger.info("Retention cleanup removed %s", summary)
    return summary


def main() -> None:
    from api.db.session import session_local

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    with session_local() as db:
        summary = purge_expired_data(db)
    logger.info("Retention cleanup finished: %s", summary)


if __name__ == "__main__":
    main()
