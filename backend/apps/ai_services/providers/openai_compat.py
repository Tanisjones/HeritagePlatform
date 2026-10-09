from __future__ import annotations

import json
import time
from typing import Any

import httpx

from ..ai_config import AIConfig
from ..availability import (
    AIBlocked,
    AIInvalidOutput,
    AIOutputTruncated,
    AIProviderBusy,
    AIProviderError,
    AIServiceUnavailable,
    AITimeout,
    provider_http_error,
)
from ..ollama_client import _parse_json_lenient
from .base import ChatProvider, ChatResult, ProviderHealth, TokenUsage, sum_usage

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

# Below this many seconds left in the operation's budget, a corrective retry
# would only time out — fail with the invalid-output error instead.
_MIN_RETRY_SECONDS = 10

__all__ = ["OpenAICompatibleProvider", "AIProviderBusy"]


class OpenAICompatibleProvider(ChatProvider):
    """
    Any provider exposing the OpenAI Chat Completions API
    (``POST {base_url}/chat/completions``). The default deployment points it at
    Z.ai's GLM (base_url ``https://api.z.ai/api/paas/v4``), but the same adapter
    serves any compatible endpoint.

    ``request_timeout_seconds`` is the TOTAL budget of a call, corrective retry
    included, so an operation can't outlive the gunicorn worker timeout.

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
        deadline = time.monotonic() + self._config.request_timeout_seconds
        messages = [
            {"role": "system", "content": f"{system_prompt.strip()}\n\n{_JSON_INSTRUCTION}"},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ]

        text, usage = self._complete(key, messages, deadline=deadline)
        parsed = _parse_json(text)
        if parsed is None:
            # One corrective retry, like the Ollama client: models occasionally
            # wrap the JSON in prose despite JSON mode — if time allows.
            if deadline - time.monotonic() < _MIN_RETRY_SECONDS:
                raise AIInvalidOutput(usage=usage)
            messages += [
                {"role": "assistant", "content": text},
                {"role": "user", "content": _RETRY_INSTRUCTION},
            ]
            try:
                text, retry_usage = self._complete(key, messages, deadline=deadline)
            except AIServiceUnavailable as exc:
                # Both attempts are billed: carry the first one's usage too.
                exc.usage = sum_usage(usage, exc.usage)
                raise
            usage = sum_usage(usage, retry_usage)
            parsed = _parse_json(text)
            if parsed is None:
                raise AIInvalidOutput(usage=usage)

        return ChatResult(raw_text=text, parsed_json=parsed, usage=usage)

    def _complete(
        self, key: str, messages: list[dict[str, str]], *, deadline: float
    ) -> tuple[str, TokenUsage | None]:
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
                timeout=httpx.Timeout(max(1.0, deadline - time.monotonic())),
            )
        except httpx.TimeoutException as exc:
            raise AITimeout() from exc
        except httpx.RequestError as exc:
            raise AIServiceUnavailable(f"AI provider request failed: {exc}") from exc

        if resp.status_code >= 400:
            raise provider_http_error(resp.status_code)

        try:
            data = resp.json()
        except ValueError as exc:
            raise AIProviderError("AI provider returned non-JSON response.") from exc

        # Read usage first: a truncated or filtered answer is still billed.
        usage = _extract_usage(data)
        choice = _first_choice(data)
        finish_reason = choice.get("finish_reason") if choice else None
        if finish_reason == "length":
            raise AIOutputTruncated(usage=usage)
        if finish_reason in _BLOCKED_FINISH_REASONS:
            raise AIBlocked(f"AI answer was blocked by the provider ({finish_reason}).", usage=usage)

        message = choice.get("message") if choice else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise AIProviderError("AI provider response missing content.", usage=usage)

        return content.strip(), usage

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
