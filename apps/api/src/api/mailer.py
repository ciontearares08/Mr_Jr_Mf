"""Sends the app's emails through SMTP (S9-04).

On the cloud the app sends through Brevo's SMTP relay: smtp-relay.brevo.com on
port 587 with STARTTLS. Cloud Run blocks only port 25, so 587 works. The free
Brevo plan sends 300 emails per day, far more than the demo needs.

In Brevo, under SMTP & API, the SMTP tab shows the login (an address like
...@smtp-brevo.com) and makes the SMTP key, which is the password. The login
is not the sender: MAIL_FROM must be a sender that is verified in Brevo
(Senders, domains and dedicated IPs), or Brevo refuses the email.

Any other SMTP server works with SMTP_HOST and SMTP_PORT.

Sending is on only when SMTP_USERNAME is set. Without it (make api-dev, the
tests, CI) nothing is sent, and on a dev machine (APP_ENV=development) the
email goes to the log instead, so you can open the link from there.
"""

import logging
import os
import smtplib
import ssl
from email.message import EmailMessage

import certifi

logger = logging.getLogger(__name__)

SMTP_HOST = os.environ.get("SMTP_HOST", "smtp-relay.brevo.com").strip()
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USERNAME = os.environ.get("SMTP_USERNAME", "").strip()
SMTP_TIMEOUT_SECONDS = 15

EMAIL_ENABLED = bool(SMTP_USERNAME)

if EMAIL_ENABLED:
    # With sending on, both must be set. A KeyError at start is clearer than
    # emails that fail later.
    # Stripped like the others: a key stored with echo ends in a newline, and
    # Brevo then refuses the login.
    SMTP_PASSWORD = os.environ["SMTP_PASSWORD"].strip()
    # The sender the user sees, for example "Wheat app <name@example.com>".
    # It must be verified in Brevo.
    MAIL_FROM = os.environ["MAIL_FROM"].strip()
else:
    SMTP_PASSWORD = ""
    MAIL_FROM = ""
LOG_EMAILS = not EMAIL_ENABLED and os.environ.get("APP_ENV") == "development"


def send_email(to: str, subject: str, text: str) -> bool:
    """Send a plain text email. Return False when it was not sent.

    Never raises: a failed email must not fail the request that caused it. The
    user can ask for the email again (POST /auth/verify-email/resend).
    """
    if not EMAIL_ENABLED:
        if LOG_EMAILS:
            # A warning, because uvicorn only shows the app's warnings and
            # errors, and the developer needs the link from the log
            logger.warning(
                "Email not sent (no SMTP_USERNAME) to %s: %s\n%s", to, subject, text
            )
        else:
            logger.warning("Email not sent, SMTP_USERNAME is not set")
        return False

    try:
        # Inside the try: a bad header value, such as a newline pasted into
        # MAIL_FROM, raises ValueError here
        message = EmailMessage()
        message["From"] = MAIL_FROM
        message["To"] = to
        message["Subject"] = subject
        message.set_content(text)
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=SMTP_TIMEOUT_SECONDS) as smtp:
            # certifi's CA list, not the system one: the uv Python cannot find the
            # system list on some Linux setups (NixOS), and then every send fails
            smtp.starttls(context=ssl.create_default_context(cafile=certifi.where()))
            smtp.login(SMTP_USERNAME, SMTP_PASSWORD)
            smtp.send_message(message)
    except Exception as exc:  # noqa: BLE001 - send_email must never raise
        # Log the error type without the full traceback, which for
        # SMTPRecipientsRefused would include the recipient's email address
        logger.error("Could not send the email %r (%s)", subject, type(exc).__name__)
        return False
    return True
