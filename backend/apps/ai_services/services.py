from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def get_ai_suggestions(heritage_item):
    """
    Generate reviewable AI suggestions for a freshly created heritage item.

    Calls the configured AI provider (Ollama/Gemini) for structured metadata and
    maps the result to a list of suggestion dicts:
        {suggester, suggestion_type, content, confidence}
    that the caller persists as AISuggestion rows for a curator to approve.

    Resilient by design: if AI is disabled, misconfigured, or unreachable, this
    returns an empty list so contribution creation never fails because of AI.
    """
    # Import here to avoid import cycles and so a missing AI config can't break
    # the heritage app at import time.
    import time

    from .ai_config import load_ai_config
    from .assist_views import _render_prompt
    from .availability import AIServiceUnavailable
    from .budget import AIBudgetExceeded, enforce_budget
    from .models import AIUsageRecord
    from .providers import get_provider, is_supported_provider
    from .usage import record_ai_usage

    try:
        config = load_ai_config()
    except Exception:  # noqa: BLE001 — config errors must not break item creation
        logger.exception("AI suggestions skipped: failed to load AI config")
        return []

    # Off by default: only attempt the (synchronous) provider call when an
    # operator has explicitly opted in AND the provider/operation are usable.
    if not config.auto_suggest_on_create:
        return []
    if not config.enabled or not is_supported_provider(config.provider):
        return []
    if "contribution_metadata" not in config.allowed_operations:
        return []

    # Same governance as the interactive assist endpoints: the operation's
    # overrides, the item city's language/identity in the prompt, the monthly
    # budget, and an AIUsageRecord attributed to the contributor.
    operation = "contribution_metadata"
    config = config.for_operation(operation)
    city = heritage_item.city
    user_id = heritage_item.contributor_id
    language = getattr(city, "default_language", None) or "es"
    t0 = None
    try:
        enforce_budget(user_id=user_id, config=config)
        provider = get_provider(config)
        prompt = _render_prompt(
            config.prompts[operation],
            variables={
                "language": language,
                "city": getattr(city, "name", ""),
                "country": getattr(city, "country_name", ""),
            },
        )
        payload = {
            "language": language,
            "title": heritage_item.title or "",
            "description": heritage_item.description or "",
        }
        t0 = time.monotonic()
        result = provider.chat_json(system_prompt=prompt, user_payload=payload)
    except AIBudgetExceeded:
        logger.info("AI suggestions skipped: monthly AI budget reached")
        record_ai_usage(
            user_id=user_id, city=city, operation=operation, config=config, usage=None,
            duration_ms=None, status=AIUsageRecord.STATUS_RATE_LIMITED,
            error_type="budget_exceeded",
        )
        return []
    except AIServiceUnavailable as exc:
        # Expected when the provider is down/misconfigured — info, not an error.
        logger.info("AI suggestions skipped (unavailable): %s", exc)
        if t0 is not None:
            record_ai_usage(
                user_id=user_id, city=city, operation=operation, config=config,
                usage=getattr(exc, "usage", None),
                duration_ms=int((time.monotonic() - t0) * 1000),
                status=AIUsageRecord.STATUS_ERROR, error_type=type(exc).__name__,
            )
        return []
    except Exception:  # noqa: BLE001 — never let AI break item creation
        # Unexpected: log with traceback at ERROR so real bugs are visible,
        # but still return [] so the contribution is created.
        logger.exception("AI suggestion generation failed unexpectedly")
        return []

    record_ai_usage(
        user_id=user_id, city=city, operation=operation, config=config, usage=result.usage,
        duration_ms=int((time.monotonic() - t0) * 1000), status=AIUsageRecord.STATUS_OK,
    )

    data = result.parsed_json if isinstance(result.parsed_json, dict) else {}
    suggestions = []

    keywords = data.get("keywords")
    if isinstance(keywords, list):
        cleaned = [str(k).strip() for k in keywords if str(k).strip()]
        if cleaned:
            suggestions.append({
                "suggester": config.provider,
                "suggestion_type": "keyword",
                "content": cleaned,
                "confidence": None,
            })

    # Only a concrete, valid period is worth a curator's click: "unknown" or an
    # off-list value would just fail on approval.
    from apps.heritage.models import HeritageItem

    valid_periods = {value for value, _label in HeritageItem.HISTORICAL_PERIOD_CHOICES} - {"unknown"}
    period = data.get("historical_period")
    if isinstance(period, str) and period.strip() in valid_periods:
        suggestions.append({
            "suggester": config.provider,
            "suggestion_type": "historical_period",
            "content": period.strip(),
            "confidence": None,
        })

    return suggestions


def create_ai_suggestions(heritage_item):
    """
    Generate AND persist AI suggestions for a heritage item. Shared by the
    contribution create path and the draft→pending submit action so a draft
    saved without suggestions still gets them when it actually enters the
    moderation queue.
    """
    from .models import AISuggestion

    for suggestion in get_ai_suggestions(heritage_item):
        AISuggestion.objects.create(
            heritage_item=heritage_item,
            suggester=suggestion['suggester'],
            suggestion_type=suggestion['suggestion_type'],
            content=suggestion['content'],
            confidence=suggestion['confidence'],
        )
