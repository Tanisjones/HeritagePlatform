from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import APIException

from .ai_config import AIConfig, AIConfigError, load_ai_config


class CodedAPIException(APIException):
    """An APIException whose body is ``{detail, code}``: the SPA branches on the
    machine-readable code (DRF's default body carries only ``detail``)."""

    def __init__(self, detail=None, code=None):
        super().__init__(detail=detail, code=code)
        message = self.detail
        self.detail = {"detail": message, "code": code or self.default_code}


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


def require_ai_available() -> AIConfig:
    try:
        config = load_ai_config()
    except AIConfigError as exc:
        raise AIServiceUnavailable(str(exc)) from exc

    if not config.enabled:
        raise AIServiceUnavailable("AI is disabled by configuration.")

    return config
