from __future__ import annotations

import json
import time
from typing import Any

from rest_framework import permissions, status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.serializers import Serializer

from .ai_config import AIConfig
from .availability import AIInputTooLarge, AIInvalidOutput, AIServiceUnavailable, require_ai_available
from .assist_serializers import (
    ContributionDraftAssistRequestSerializer,
    ContributionDraftAssistResponseSerializer,
    ContributionMetadataAssistRequestSerializer,
    ContributionMetadataAssistResponseSerializer,
    CuratorReviewAssistRequestSerializer,
    CuratorReviewAssistResponseSerializer,
    EducationalMetadataAssistRequestSerializer,
    EducationalMetadataAssistResponseSerializer,
    RouteMetadataAssistRequestSerializer,
    RouteMetadataAssistResponseSerializer,
    TranslateAssistRequestSerializer,
    TranslateAssistResponseSerializer,
    LessonPlanDraftAssistRequestSerializer,
    LessonPlanDraftAssistResponseSerializer,
)
from .providers import get_provider, is_supported_provider
from .rate_limit import AIRateLimited, enforce_user_rate_limit
from apps.moderation.permissions import IsTeacher
from apps.users.permissions import is_city_curator, is_curator_anywhere
from .budget import AIBudgetExceeded, enforce_budget
from .models import AIUsageRecord
from apps.cities.request import get_request_city

from .usage import record_ai_usage


class IsCuratorAnywhere(permissions.BasePermission):
    """Curator of at least one city (or staff); per-city checks happen against
    the target object in the view."""

    def has_permission(self, request, view) -> bool:  # noqa: ANN001
        return is_curator_anywhere(request.user)


# Bounds the JSON the client sends (not the prompt). The models in use take far
# larger contexts; this only stops runaway payloads.
MAX_INPUT_CHARS = 40000


def _render_prompt(template: str, *, variables: dict[str, Any]) -> str:
    rendered = template
    for key, value in variables.items():
        placeholder = "{{" + key + "}}"
        if placeholder not in rendered:
            continue

        if value is None:
            rendered = rendered.replace(placeholder, "")
        elif isinstance(value, (dict, list)):
            rendered = rendered.replace(placeholder, json.dumps(value, ensure_ascii=False))
        else:
            rendered = rendered.replace(placeholder, str(value))
    return rendered


def _require_operation_allowed(config: AIConfig, operation: str) -> None:
    if operation not in config.allowed_operations:
        raise AIServiceUnavailable("AI operation is not allowed by configuration.")


def _require_supported_provider(config: AIConfig) -> None:
    if not is_supported_provider(config.provider):
        raise AIServiceUnavailable(f"Unsupported AI provider: {config.provider}")


def _enforce_input_size(payload: dict[str, Any]) -> None:
    # Measure the actual content (JSON), not the dict repr — repr noise
    # (OrderedDict([...]) wrappers, escaped quotes) would distort the bound,
    # especially for operations with nested payloads like translate.
    try:
        raw = json.dumps(payload, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        raw = str(payload)
    if len(raw) > MAX_INPUT_CHARS:
        raise AIInputTooLarge()


class BaseAssistView(APIView):
    """
    Shared pipeline for every AI assist endpoint:
      require AI available -> operation allow-listed -> supported provider ->
      validate request -> bound input size -> per-user rate limit -> budget ->
      render prompt -> call provider (with the operation's overrides) ->
      validate response (strict) -> 200.

    Malformed requests are rejected before the rate limit / budget so they
    don't burn the user's quota.

    Subclasses declare the operation, the request/response serializers, the
    rate limit, the permission classes, and (optionally) the prompt variables.
    """

    operation: str = ""
    request_serializer: type[Serializer] = Serializer
    response_serializer: type[Serializer] = Serializer
    rate_limit_per_minute: int | None = None
    permission_classes = [permissions.IsAuthenticated]

    def city_prompt_variables(self) -> dict[str, Any]:
        """{{city}}/{{country}} for prompt templates, from the request city.
        Falls back to the founding city's identity so output stays stable for
        pre-multi-city clients that send no city context."""
        city = get_request_city(self.request)
        if city is None:
            return {"city": "Riobamba", "country": "Ecuador"}
        return {"city": city.name, "country": city.country_name}

    def prepare(self, data: dict[str, Any]) -> dict[str, Any]:
        """Hook after request validation: authorise against the validated data
        and return the payload sent to the model. Default: unchanged."""
        return data

    def prompt_variables(self, data: dict[str, Any]) -> dict[str, Any]:
        """Variables substituted into the prompt template. Override as needed."""
        return {"language": data.get("language", "es"), **self.city_prompt_variables()}

    def post(self, request):  # noqa: ANN001
        config = require_ai_available()
        _require_operation_allowed(config, self.operation)
        _require_supported_provider(config)

        serializer = self.request_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = self.prepare(serializer.validated_data)
        _enforce_input_size(data)

        # The operation's model/tokens/reasoning overrides apply from here on —
        # including usage pricing, which must use the model actually called.
        config = config.for_operation(self.operation)

        # Every attempt past this point is recorded for the AI-economy dashboard
        # (success, provider error, or rate-limit). Recording never breaks the
        # request — see record_ai_usage.
        user_id = request.user.id
        city = get_request_city(request)
        rate_kwargs = {}
        if self.rate_limit_per_minute is not None:
            rate_kwargs["limit_per_minute"] = self.rate_limit_per_minute
        try:
            enforce_user_rate_limit(user_id=user_id, operation=self.operation, **rate_kwargs)
        except AIRateLimited:
            record_ai_usage(
                user_id=user_id, city=city, operation=self.operation, config=config, usage=None,
                duration_ms=None, status=AIUsageRecord.STATUS_RATE_LIMITED,
            )
            raise

        # Monthly spend/usage caps (G.6). Blocks before the provider round-trip.
        # Recorded like a rate-limit but tagged so the dashboard can tell them apart.
        try:
            enforce_budget(user_id=user_id, config=config)
        except AIBudgetExceeded:
            record_ai_usage(
                user_id=user_id, city=city, operation=self.operation, config=config, usage=None,
                duration_ms=None, status=AIUsageRecord.STATUS_RATE_LIMITED,
                error_type="budget_exceeded",
            )
            raise

        prompt = _render_prompt(config.prompts[self.operation], variables=self.prompt_variables(data))
        client = get_provider(config)

        t0 = time.monotonic()
        try:
            result = client.chat_json(system_prompt=prompt, user_payload=data)
        except AIServiceUnavailable as exc:
            # A failed call can still be billed (truncation bills the full
            # output budget): record what it consumed so budgets see it.
            record_ai_usage(
                user_id=user_id, city=city, operation=self.operation, config=config, usage=exc.usage,
                duration_ms=int((time.monotonic() - t0) * 1000),
                status=AIUsageRecord.STATUS_ERROR, error_type=type(exc).__name__,
            )
            raise

        record_ai_usage(
            user_id=user_id, city=city, operation=self.operation, config=config, usage=result.usage,
            duration_ms=int((time.monotonic() - t0) * 1000), status=AIUsageRecord.STATUS_OK,
        )

        # A schema mismatch is the model's fault, not the client's: answer 502
        # ai_invalid_output (not a 400 the UI would blame on the user's input).
        out = self.response_serializer(data=result.parsed_json)
        if not out.is_valid():
            raise AIInvalidOutput()
        return Response(out.validated_data, status=status.HTTP_200_OK)


class ContributionDraftAssistView(BaseAssistView):
    operation = "contribution_draft"
    request_serializer = ContributionDraftAssistRequestSerializer
    response_serializer = ContributionDraftAssistResponseSerializer


class ContributionMetadataAssistView(BaseAssistView):
    operation = "contribution_metadata"
    request_serializer = ContributionMetadataAssistRequestSerializer
    response_serializer = ContributionMetadataAssistResponseSerializer


class CuratorReviewAssistView(BaseAssistView):
    operation = "curator_review_assist"
    request_serializer = CuratorReviewAssistRequestSerializer
    response_serializer = CuratorReviewAssistResponseSerializer
    rate_limit_per_minute = 20
    # Same gate as the review screen it serves (route meta requiresCurator):
    # curators, not only staff. Which city is checked in prepare(): the
    # reviewed item's own — the browsing city says nothing about which item
    # is open (cf. IsCurator's targeted-action rule).
    permission_classes = [IsCuratorAnywhere]

    def prepare(self, data: dict[str, Any]) -> dict[str, Any]:
        from apps.heritage.models import HeritageItem

        data = dict(data)
        item_id = data.pop("heritage_item", None)
        self.item_city = None
        if item_id is not None:
            item = HeritageItem.objects.select_related("city").filter(pk=item_id).first()
            if item is None:
                raise NotFound()
            if not is_city_curator(self.request.user, item.city_id):
                raise PermissionDenied()
            self.item_city = item.city
        return data

    def city_prompt_variables(self) -> dict[str, Any]:
        city = getattr(self, "item_city", None)
        if city is not None:
            return {"city": city.name, "country": city.country_name}
        return super().city_prompt_variables()


class EducationalMetadataAssistView(BaseAssistView):
    operation = "educational_metadata"
    request_serializer = EducationalMetadataAssistRequestSerializer
    response_serializer = EducationalMetadataAssistResponseSerializer


class RouteMetadataAssistView(BaseAssistView):
    operation = "route_metadata"
    request_serializer = RouteMetadataAssistRequestSerializer
    response_serializer = RouteMetadataAssistResponseSerializer


class TranslateAssistView(BaseAssistView):
    operation = "translate"
    request_serializer = TranslateAssistRequestSerializer
    response_serializer = TranslateAssistResponseSerializer

    def prompt_variables(self, data: dict[str, Any]) -> dict[str, Any]:
        return {
            "source_lang": data.get("source_lang", ""),
            "target_lang": data.get("target_lang", ""),
        }


class LessonPlanDraftAssistView(BaseAssistView):
    """P.3 — propose a structured lesson-plan DRAFT (objectives + activity
    sequence) that fills the editor. Teacher-gated; response is never persisted."""

    operation = "lesson_plan_draft"
    request_serializer = LessonPlanDraftAssistRequestSerializer
    response_serializer = LessonPlanDraftAssistResponseSerializer
    permission_classes = [IsTeacher]

    # The teacher's title/subject/objectives/hints reach the model in the user
    # message (the validated payload) — never interpolated into the system
    # prompt, where free text could override the instructions.
