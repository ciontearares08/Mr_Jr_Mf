"""Send one summary request to a model, whoever hosts it.

A model is named provider:model, for example ollama:qwen3:4b or
anthropic:claude-haiku-5-5. The provider "template" is the current template
text (api.alerts.texts.field_summary), the baseline that an LLM must beat.

Anthropic models go through the anthropic SDK. The other providers all speak
the OpenAI chat completions API, so one plain HTTP call serves them.
"""

import os
import time
from dataclasses import dataclass

import httpx

from api.alerts.texts import field_summary
from api.schemas.overview import Overview

# provider: (base URL, the environment variable with the API key)
OPENAI_COMPATIBLE = {
    "ollama": (os.environ.get("OLLAMA_URL", "http://localhost:11434") + "/v1", None),
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    "gemini": (
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "GEMINI_API_KEY",
    ),
    "mistral": ("https://api.mistral.ai/v1", "MISTRAL_API_KEY"),
    # Any other OpenAI-compatible server, for example vLLM or LM Studio
    "custom": (os.environ.get("CUSTOM_LLM_URL", ""), "CUSTOM_LLM_API_KEY"),
}
PROVIDERS = ("template", "facts-template", "anthropic", *OPENAI_COMPATIBLE)

TIMEOUT_S = 120
MAX_TOKENS = 1024


# The user message, or the whole chat (for example a made-up example turn first)
User = str | list[dict[str, str]]


def chat(user: User) -> list[dict[str, str]]:
    return user if isinstance(user, list) else [{"role": "user", "content": user}]


@dataclass
class Settings:
    temperature: float | None = None
    # Anthropic only: low, medium, high. None sends no effort.
    effort: str | None = None


@dataclass
class Reply:
    text: str
    seconds: float
    input_tokens: int | None = None
    output_tokens: int | None = None


def split_name(name: str) -> tuple[str, str]:
    provider, _, model = name.partition(":")
    if provider not in PROVIDERS:
        raise SystemExit(f"Unknown provider {provider!r}. Use one of {PROVIDERS}.")
    if provider not in ("template", "facts-template") and not model:
        raise SystemExit(f"{name!r} has no model. Write it as {provider}:<model>.")
    return provider, model


def ask(
    name: str, system: str, user: User, overview: Overview, settings: Settings
) -> Reply:
    provider, model = split_name(name)
    start = time.perf_counter()
    if provider == "template":
        return Reply(field_summary(overview), time.perf_counter() - start)
    if provider == "facts-template":
        # The facts of the facts2 variant joined with no LLM: what the LLM must beat
        from variants import key_points2

        return Reply(" ".join(key_points2(overview)), time.perf_counter() - start)
    if provider == "anthropic":
        return ask_anthropic(model, system, user, settings, start)
    return ask_openai_compatible(provider, model, system, user, settings, start)


def ask_anthropic(
    model: str, system: str, user: User, settings: Settings, start: float
) -> Reply:
    # Imported here, so the other providers work without the bench group
    import anthropic

    extra = {"output_config": {"effort": settings.effort}} if settings.effort else {}
    # No fallbacks: a refusal counts as a failure of this model, it is not
    # hidden by an answer from another model.
    response = anthropic.Anthropic(timeout=TIMEOUT_S).messages.create(
        model=model,
        max_tokens=MAX_TOKENS,
        system=system,
        messages=chat(user),
        **extra,
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("The model refused.")
    text = "".join(b.text for b in response.content if b.type == "text")
    return Reply(
        text.strip(),
        time.perf_counter() - start,
        response.usage.input_tokens,
        response.usage.output_tokens,
    )


def ask_openai_compatible(
    provider: str,
    model: str,
    system: str,
    user: User,
    settings: Settings,
    start: float,
) -> Reply:
    base_url, key_name = OPENAI_COMPATIBLE[provider]
    if not base_url:
        raise SystemExit("Set CUSTOM_LLM_URL for the custom provider.")
    headers = {}
    if key_name:
        key = os.environ.get(key_name)
        if not key:
            raise SystemExit(f"Set {key_name} for {provider}.")
        headers["Authorization"] = f"Bearer {key}"

    body: dict = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            *chat(user),
        ],
    }
    if settings.temperature is not None:
        body["temperature"] = settings.temperature

    response = httpx.post(
        f"{base_url}/chat/completions", json=body, headers=headers, timeout=TIMEOUT_S
    )
    response.raise_for_status()
    data = response.json()
    text = data["choices"][0]["message"].get("content") or ""
    usage = data.get("usage") or {}
    return Reply(
        strip_thinking(text),
        time.perf_counter() - start,
        usage.get("prompt_tokens"),
        usage.get("completion_tokens"),
    )


def strip_thinking(text: str) -> str:
    """Drop the <think> block that some small open models write first."""
    if "</think>" in text:
        text = text.split("</think>", 1)[1]
    return text.strip()
