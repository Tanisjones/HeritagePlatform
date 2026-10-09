from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import APIException, ErrorDetail

from .ai_config import AIConfig, AIConfigError, load_ai_config


class CodedAPIException(APIException):
    """An APIException whose body is ``{detail, code}``: the SPA branches on the
    machine-readable code (DRF's default body carries only ``detail``).

    ``usage`` carries the tokens a failed provider call still consumed (a
    truncated answer is billed in full), so it is recorded and budgeted too.
    """

    usage = None

    def __init__(self, detail=None, code=None, *, usage=None):
        super().__init__(detail=detail, code=code)
        code = code or self.default_code
        # Both values are ErrorDetail so DRF helpers (get_full_details, Sentry's
        # DRF integration) can walk the body like any other error.
        self.detail = {"detail": self.detail, "code": ErrorDetail(code, code)}
        if usage is not None:
            self.usage = usage

    def __str__(self):
        return str(self.detail["detail"])


class AIServiceUnavailable(CodedAPIException):
    """Base AI error. As-is it means a real outage/misconfiguration (503): the
    SPA reacts by disabling AI affordances app-wide. The subclasses below are
    per-request failures that must NOT do that, so they carry their own status
    and code."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_code = "ai_unavailable"
    default_detail = "AI is unavailable."


class AIInputTooLarge(AIServiceUnavailable):
    status_code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    default_code = "ai_input_too_large"
    default_detail = "AI input too large."


class AIOutputTruncated(AIServiceUnavailable):
    """The model hit its output-token limit before finishing the JSON."""

    status_code = status.HTTP_502_BAD_GATEWAY
    default_code = "ai_output_truncated"
    default_detail = "The AI answer was cut off before it finished."


class AIInvalidOutput(AIServiceUnavailable):
    """The model answered, but not with JSON matching the operation's schema."""

    status_code = status.HTTP_502_BAD_GATEWAY
    default_code = "ai_invalid_output"
    default_detail = "AI returned invalid JSON."


class AIBlocked(AIServiceUnavailable):
    """The provider's safety/content filter refused the request."""

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    default_code = "ai_blocked"
    default_detail = "The AI provider declined this request."


class AIProviderBusy(AIServiceUnavailable):
    """The upstream provider rate-limited us (its own HTTP 429). Transient."""

    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    default_code = "ai_provider_busy"
    default_detail = "The AI provider is busy. Please try again shortly."


class AIProviderError(AIServiceUnavailable):
    """The provider failed THIS request (5xx, or a 4xx such as an over-long
    context or an unsupported parameter). Not an outage: other requests may
    well succeed, so the SPA must not switch AI off."""

    status_code = status.HTTP_502_BAD_GATEWAY
    default_code = "ai_provider_error"
    default_detail = "The AI provider could not complete this request."


class AITimeout(AIServiceUnavailable):
    """The provider did not answer within the operation's time budget."""

    status_code = status.HTTP_504_GATEWAY_TIMEOUT
    default_code = "ai_timeout"
    default_detail = "The AI took too long to answer. Please try again."


class AIStreamBusy(AIServiceUnavailable):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    default_code = "ai_stream_busy"
    default_detail = "You already have an assistant answer in progress."


class AICapacity(AIServiceUnavailable):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    default_code = "ai_capacity"
    default_detail = "The assistants are busy right now. Please try again in a minute."


class AIStreamCancelled(AIServiceUnavailable):
    """The client went away mid-stream; carries the usage estimated so far."""

    status_code = 499
    default_code = "ai_cancelled"
    default_detail = "Cancelled by the client."


def provider_http_error(status_code: int) -> AIServiceUnavailable:
    """Map a provider HTTP error to the right AI error.

    401/403 mean our key/config is wrong — a real outage until fixed (503).
    429 is provider back-pressure; everything else is a per-request failure.
    """
    if status_code in (401, 403):
        return AIServiceUnavailable(f"AI provider rejected our credentials: HTTP {status_code}")
    if status_code == 429:
        return AIProviderBusy()
    return AIProviderError(f"AI provider error: HTTP {status_code}")


def require_ai_available() -> AIConfig:
    try:
        config = load_ai_config()
    except AIConfigError as exc:
        raise AIServiceUnavailable(str(exc)) from exc

    if not config.enabled:
        raise AIServiceUnavailable("AI is disabled by configuration.")

    return config
