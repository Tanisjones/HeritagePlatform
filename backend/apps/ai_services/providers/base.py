from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True)
class TokenUsage:
    """Token counts reported by a provider for a single completion.

    All optional because not every provider/response reports them; the AI-economy
    layer records whatever is present and prices it when possible.
    """

    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None


def sum_usage(a: TokenUsage | None, b: TokenUsage | None) -> TokenUsage | None:
    """Combine two calls' usage (a retried call is billed for both attempts)."""
    if a is None or b is None:
        return a or b

    def _add(x: int | None, y: int | None) -> int | None:
        return None if x is None and y is None else (x or 0) + (y or 0)

    return TokenUsage(
        input_tokens=_add(a.input_tokens, b.input_tokens),
        output_tokens=_add(a.output_tokens, b.output_tokens),
        total_tokens=_add(a.total_tokens, b.total_tokens),
    )


@dataclass(frozen=True)
class ChatResult:
    """Provider-agnostic result of a JSON chat completion."""

    raw_text: str
    parsed_json: Any
    usage: TokenUsage | None = None


@dataclass(frozen=True)
class ProviderHealth:
    """Result of a provider availability probe (for GET /ai/status/)."""

    available: bool
    reason: str | None = None


@runtime_checkable
class ChatProvider(Protocol):
    """
    Common interface every AI provider (Ollama, Gemini, …) implements.

    `chat_json` takes a system prompt plus a JSON-serialisable user payload and
    returns parsed JSON; `health` reports whether the provider is reachable and
    configured so the UI can enable/disable AI affordances.
    """

    def chat_json(self, *, system_prompt: str, user_payload: dict[str, Any]) -> ChatResult: ...

    def health(self) -> ProviderHealth: ...
