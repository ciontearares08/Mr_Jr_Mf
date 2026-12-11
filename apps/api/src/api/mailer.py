"""Sends the app's emails through SMTP (S9-04).

On the cloud the app sends through a Gmail account made for the project:
smtp.gmail.com on port 587 with STARTTLS, and an app password of that account
(Google account > Security > 2-Step Verification > App passwords). Cloud Run
blocks only port 25, so 587 works. A normal Gmail account can send to about
500 recipients per day, far more than the demo needs.

Sending is on only when SMTP_USERNAME is set. Without it (make api-dev, the
tests, CI) nothing is sent, and on a dev machine (APP_ENV=development) the
email goes to the log instead, so you can open the link from there.
"""

import logging
import os
import smtplib
import ssl
from email.message import EmailMessage

logger = logging.getLogger(__name__)

SMTP_HOST = os.environ.get("SMTP_HOST", "smtp.gmail.com").strip()
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USERNAME = os.environ.get("SMTP_USERNAME", "").strip()
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
# The sender the user sees. Gmail only allows its own address or an alias of it.
MAIL_FROM = os.environ.get("MAIL_FROM", "").strip() or SMTP_USERNAME
SMTP_TIMEOUT_SECONDS = 15

EMAIL_ENABLED = bool(SMTP_USERNAME)
LOG_EMAILS = not EMAIL_ENABLED and os.environ.get("APP_ENV") == "development"


def send_email(to: str, subject: str, text: str) -> bool:
    """Send a plain text email. Return False when it was not sent.

    Never raises: a failed email must not fail the request that caused it. The
    user can ask for the email again (POST /auth/verify-email/resend).
    """
    if not EMAIL_ENABLED:
        if LOG_EMAILS:
            logger.info(
                "Email not sent (no SMTP_USERNAME) to %s: %s\n%s", to, subject, text
            )
        else:
            logger.warning("Email not sent, SMTP_USERNAME is not set")
        return False

    message = EmailMessage()
    message["From"] = MAIL_FROM
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=SMTP_TIMEOUT_SECONDS) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(SMTP_USERNAME, SMTP_PASSWORD)
            smtp.send_message(message)
    except (smtplib.SMTPException, OSError):
        logger.exception("Could not send the email %r", subject)
        return False
    return True
