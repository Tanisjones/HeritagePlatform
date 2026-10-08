from __future__ import annotations

import json
from typing import Any

import httpx
from rest_framework import status

from ..ai_config import AIConfig
from ..availability import AIBlocked, AIInvalidOutput, AIOutputTruncated, AIServiceUnavailable
from ..ollama_client import _parse_json_lenient
from .base import ChatProvider, ChatResult, ProviderHealth, TokenUsage

_JSON_INSTRUCTION = (
    "Return ONLY valid JSON (no markdown, no code fences, no commentary). "
    "Do NOT invent authoritative sources or URLs; use null when unknown."
)

_RETRY_INSTRUCTION = (
    "Your previous answer was not valid JSON. Answer again with ONLY the JSON "
    "object for the requested schema."
)

# finish_reason values that mean the provider's content filter stopped the
# answer: "content_filter" (OpenAI convention), "sensitive" (Z.ai / GLM).
_BLOCKED_FINISH_REASONS = frozenset({"content_filter", "sensitive"})


class AIProviderBusy(AIServiceUnavailable):
    """The upstream provider rate-limited us (its own HTTP 429). Transient: it
    must not read as an outage that disables AI app-wide."""

    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    default_code = "ai_provider_busy"
    default_detail = "The AI provider is busy. Please try again shortly."


class OpenAICompatibleProvider(ChatProvider):
    """
    Any provider exposing the OpenAI Chat Completions API
    (``POST {base_url}/chat/completions``). The default deployment points it at
    Z.ai's GLM (base_url ``https://api.z.ai/api/paas/v4``), but the same adapter
    serves any compatible endpoint.

    The API key is resolved from the env var named in ``api_key_env``; it is
    never stored in ai.yaml.
    """

    def __init__(self, config: AIConfig) -> None:
        self._config = config

    def _require_key(self) -> str:
        key = self._config.api_key
        if not key:
            raise AIServiceUnavailable(
                "AI provider API key not configured "
                f"(set {self._config.api_key_env or 'the API key env var'})."
            )
        return key

    def chat_json(self, *, system_prompt: str, user_payload: dict[str, Any]) -> ChatResult:
        key = self._require_key()
        messages = [
            {"role": "system", "content": f"{system_prompt.strip()}\n\n{_JSON_INSTRUCTION}"},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ]

        text, usage = self._complete(key, messages)
        parsed = _parse_json(text)
        if parsed is None:
            # One corrective retry, like the Ollama client: weaker/faster models
            # occasionally wrap the JSON in prose despite JSON mode.
            messages += [
                {"role": "assistant", "content": text},
                {"role": "user", "content": _RETRY_INSTRUCTION},
            ]
            text, retry_usage = self._complete(key, messages)
            usage = _sum_usage(usage, retry_usage)
            parsed = _parse_json(text)
            if parsed is None:
                raise AIInvalidOutput()

        return ChatResult(raw_text=text, parsed_json=parsed, usage=usage)

    def _complete(self, key: str, messages: list[dict[str, str]]) -> tuple[str, TokenUsage | None]:
        config = self._config
        body: dict[str, Any] = {
            "model": config.model,
            "messages": messages,
            "temperature": config.temperature,
            "max_tokens": config.max_output_tokens,
            "stream": False,
        }
        if config.json_mode:
            body["response_format"] = {"type": "json_object"}
        if config.reasoning_effort:
            body["reasoning_effort"] = config.reasoning_effort

        try:
            resp = httpx.post(
                f"{config.base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json=body,
                timeout=httpx.Timeout(config.request_timeout_seconds),
            )
        except httpx.RequestError as exc:
            raise AIServiceUnavailable(f"AI provider request failed: {exc}") from exc

        if resp.status_code == 429:
            raise AIProviderBusy()
        if resp.status_code >= 400:
            raise AIServiceUnavailable(f"AI provider error: HTTP {resp.status_code}")

        try:
            data = resp.json()
        except ValueError as exc:
            raise AIServiceUnavailable("AI provider returned non-JSON response.") from exc

        choice = _first_choice(data)
        finish_reason = choice.get("finish_reason") if choice else None
        if finish_reason == "length":
            raise AIOutputTruncated()
        if finish_reason in _BLOCKED_FINISH_REASONS:
            raise AIBlocked(f"AI answer was blocked by the provider ({finish_reason}).")

        message = choice.get("message") if choice else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise AIServiceUnavailable("AI provider response missing content.")

        return content.strip(), _extract_usage(data)

    def health(self) -> ProviderHealth:
        # Configuration check only — no outbound call. /ai/status/ is public and
        # hit on every page mount; probing a paid API from it would cost money
        # and leak availability timing. Real failures surface per request.
        if not self._config.api_key:
            return ProviderHealth(
                available=False,
                reason=(
                    "AI provider API key not configured "
                    f"(set {self._config.api_key_env or 'the API key env var'})."
                ),
            )
        if not self._config.base_url:
            return ProviderHealth(available=False, reason="AI provider base_url not configured.")
        return ProviderHealth(available=True)


def _parse_json(text: str) -> Any | None:
    try:
        return json.loads(text)
    except ValueError:
        return _parse_json_lenient(text)


def _first_choice(data: Any) -> dict[str, Any] | None:
    choices = data.get("choices") if isinstance(data, dict) else None
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        return choices[0]
    return None


def _extract_usage(data: Any) -> TokenUsage | None:
    """OpenAI-style usage{prompt_tokens, completion_tokens, total_tokens}.
    For reasoning models completion_tokens includes the hidden reasoning, which
    is what the provider bills — so it is what we price."""
    usage = data.get("usage") if isinstance(data, dict) else None
    if not isinstance(usage, dict):
        return None

    def _int(key: str) -> int | None:
        value = usage.get(key)
        return value if isinstance(value, int) else None

    return TokenUsage(
        input_tokens=_int("prompt_tokens"),
        output_tokens=_int("completion_tokens"),
        total_tokens=_int("total_tokens"),
    )


def _sum_usage(a: TokenUsage | None, b: TokenUsage | None) -> TokenUsage | None:
    """Both attempts of a retried call are billed, so both are recorded."""
    if a is None or b is None:
        return a or b

    def _add(x: int | None, y: int | None) -> int | None:
        return None if x is None and y is None else (x or 0) + (y or 0)

    return TokenUsage(
        input_tokens=_add(a.input_tokens, b.input_tokens),
        output_tokens=_add(a.output_tokens, b.output_tokens),
        total_tokens=_add(a.total_tokens, b.total_tokens),
    )


__all__ = ["OpenAICompatibleProvider", "AIProviderBusy"]
