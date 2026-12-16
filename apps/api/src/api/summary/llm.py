"""Ask the summary LLM for one text (S6-13).

The LLM is any server with the OpenAI chat completions API, for example
llama-server with a GGUF file. These environment variables choose it:

    SUMMARY_LLM_MODEL     the model name that the server knows, for example
                          qwen. Empty: no LLM, the page shows the template.
    SUMMARY_LLM_URL       the server's base URL, without /v1
    SUMMARY_LLM_API_KEY   sent as a bearer token, if set
    SUMMARY_LLM_ID_TOKEN  true on Cloud Run: sign in to the private LLM
                          service with an ID token, as the worker does for the
                          sim service

The API needs only SUMMARY_LLM_MODEL (api.summary.store). The worker needs the
others too.
"""

import logging
import os

import httpx

from api.summary.prompt import SYSTEM_PROMPT

logger = logging.getLogger(__name__)

LLM_MODEL = os.getenv("SUMMARY_LLM_MODEL", "").strip()
LLM_URL = os.getenv("SUMMARY_LLM_URL", "").strip().rstrip("/")
LLM_API_KEY = os.getenv("SUMMARY_LLM_API_KEY", "").strip()
LLM_ID_TOKEN = os.getenv("SUMMARY_LLM_ID_TOKEN", "").strip().lower() in {
    "1",
    "true",
    "yes",
}
METADATA_IDENTITY_URL = (
    "http://metadata.google.internal/computeMetadata/v1/"
    "instance/service-accounts/default/identity"
)

# The same settings as the benchmark (scripts/summary_bench)
TEMPERATURE = 0.3
# LFM writes a draft and the final text, about 170 tokens at most
MAX_TOKENS = 512
# A CPU-only server can need a minute to load the model after a cold start
TIMEOUT_S = 180


class TemporarySummaryError(Exception):
    """The LLM server is down, loading or busy. Try the request again later."""


class CutOffSummaryError(Exception):
    """The LLM stopped at MAX_TOKENS, so the text ends in the middle."""


def enabled() -> bool:
    return bool(LLM_MODEL)


def auth_headers() -> dict[str, str]:
    if LLM_API_KEY:
        return {"Authorization": f"Bearer {LLM_API_KEY}"}
    if not LLM_ID_TOKEN:
        return {}
    try:
        response = httpx.get(
            METADATA_IDENTITY_URL,
            params={"audience": LLM_URL},
            headers={"Metadata-Flavor": "Google"},
            timeout=10,
        )
        response.raise_for_status()
    except httpx.HTTPError as error:
        raise TemporarySummaryError(f"No ID token for the LLM: {error}") from error
    return {"Authorization": f"Bearer {response.text.strip()}"}


def strip_thinking(text: str) -> str:
    """Drop a draft or <think> block before </think>.

    LFM writes a draft, then </think>, then the final text, even when thinking
    is off.
    """
    if "</think>" in text:
        text = text.rsplit("</think>", 1)[1]
    elif text.lstrip().startswith("<think>"):
        # A draft that never ended has no final text
        return ""
    return text.strip()


def complete(user: str) -> str:
    """Send the system prompt and one user message, and return the text."""
    if not LLM_URL:
        raise RuntimeError("SUMMARY_LLM_URL is not set.")
    body = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user},
        ],
        "temperature": TEMPERATURE,
        "max_tokens": MAX_TOKENS,
    }
    try:
        response = httpx.post(
            f"{LLM_URL}/v1/chat/completions",
            json=body,
            headers=auth_headers(),
            timeout=TIMEOUT_S,
        )
    except httpx.TransportError as error:
        raise TemporarySummaryError(f"The LLM did not answer: {error}") from error
    # 429 and 5xx: the server is busy, loading the model or restarting
    if response.status_code == 429 or response.status_code >= 500:
        raise TemporarySummaryError(f"The LLM answered {response.status_code}.")
    response.raise_for_status()
    choice = response.json()["choices"][0]
    if choice.get("finish_reason") == "length":
        raise CutOffSummaryError(f"The LLM stopped at {MAX_TOKENS} tokens.")
    return strip_thinking(choice["message"].get("content") or "")
