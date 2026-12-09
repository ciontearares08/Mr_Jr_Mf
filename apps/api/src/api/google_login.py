"""Settings and the client for "Sign in with Google" (OpenID Connect).

Google sign-in is on only when GOOGLE_CLIENT_ID is set. Without it the Google
routes answer 404 and the frontend hides the button, so local dev and CI work
without any Google setup.

Authlib does the protocol: the state value (against CSRF), PKCE, the nonce,
fetching Google's keys and checking the ID token. It keeps those values
between the redirect to Google and the callback in a short-lived, signed
session cookie (Starlette's SessionMiddleware, added in main.py).
"""

import os
import secrets

from authlib.integrations.starlette_client import OAuth

# Google's discovery document: its endpoints and the keys it signs ID tokens with
GOOGLE_METADATA_URL = "https://accounts.google.com/.well-known/openid-configuration"

GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_ENABLED = bool(GOOGLE_CLIENT_ID)

if GOOGLE_ENABLED:
    # With Google on, every one of these must be set. A KeyError at start is
    # clearer than a sign-in that fails later.
    GOOGLE_CLIENT_SECRET = os.environ["GOOGLE_CLIENT_SECRET"]
    # Exactly as registered in the OAuth client in the Cloud console, e.g.
    # https://<site>/api/auth/google/callback on the cloud and
    # http://localhost:8000/auth/google/callback locally
    GOOGLE_REDIRECT_URI = os.environ["GOOGLE_REDIRECT_URI"]
    # Where the browser goes after the callback: the web app's address,
    # without a trailing slash (http://localhost:5173 locally)
    APP_URL = os.environ["APP_URL"].rstrip("/")
    # Signs the short-lived cookie that holds state, nonce and the PKCE
    # verifier. Must be the same on every instance, so not random.
    SESSION_SECRET_KEY = os.environ["SESSION_SECRET_KEY"]
else:
    GOOGLE_CLIENT_SECRET = ""
    GOOGLE_REDIRECT_URI = ""
    APP_URL = ""
    # Nothing is stored in the session without Google, so any key will do
    SESSION_SECRET_KEY = secrets.token_hex(32)

# The session cookie only lives for one sign-in
SESSION_MAX_AGE_SECONDS = 10 * 60
SESSION_COOKIE_NAME = "google_login"

oauth = OAuth()
if GOOGLE_ENABLED:
    oauth.register(
        name="google",
        server_metadata_url=GOOGLE_METADATA_URL,
        client_id=GOOGLE_CLIENT_ID,
        client_secret=GOOGLE_CLIENT_SECRET,
        client_kwargs={
            # Only who the user is: no access to their Google data
            "scope": "openid email profile",
            # PKCE, so a stolen authorization code is useless on its own
            "code_challenge_method": "S256",
        },
    )
