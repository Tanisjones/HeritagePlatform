"""
V3 Fase 2 assistants: the streaming unit designer, quiz generation,
level/language summaries, contribution-from-photo, and background jobs.

All of them share the same governance as the JSON assists (allow-list,
per-minute limit, monthly budget, usage recorded even on failure) and the
same grounding rule: the model only ever sees PUBLISHED content of the
request city, and never a participant's personal data.
"""

from __future__ import annotations

import json
import time

from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, permissions, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.cities.request import get_request_city_or_default
from apps.education.serializers import ActivityQuestionSerializer
from apps.heritage.models import HeritageItem, ItemSummary, MediaFile
from apps.users.permissions import can_author_education, is_city_curator

from . import catalog, designer
from .assist_views import _render_prompt
from .availability import AIInvalidOutput, AIServiceUnavailable, CodedAPIException, require_ai_available
from .governance import begin
from .llm import LLMClient, image_part
from .models import AIJob


def _config_for(operation):
    config = require_ai_available()
    if operation not in config.allowed_operations:
        raise AIServiceUnavailable('AI operation is not allowed by configuration.')
    return config.for_operation(operation)


class IsEducationAuthor(permissions.BasePermission):
    def has_permission(self, request, view):
        return can_author_education(request.user)


def _sse(event: str, data) -> str:
    return f'event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n'


# ---------------------------------------------------------------------------
# Unit designer (streaming chat)
# ---------------------------------------------------------------------------

class UnitDesignerChatView(APIView):
    """POST /ai/chat/unit-designer/ {messages: [{role, content}], language}
    → text/event-stream: `delta` (text), `status` (tool use), `proposal`
    ({unit, warnings} — validated against the city's published catalogue),
    `error` ({detail, code}), `done` ({usage}). The proposal is NOT saved:
    the teacher accepts it with POST /ai/unit-designer/create/."""

    permission_classes = [IsEducationAuthor]
    operation = 'unit_designer'

    def post(self, request):
        config = _config_for(self.operation)
        history = designer.clean_history(request.data.get('messages'))
        city = get_request_city_or_default(request)
        language = str(request.data.get('language') or getattr(city, 'default_language', 'es') or 'es')[:10]
        call = begin(user_id=request.user.id, city=city, operation=self.operation, config=config,
                     rate_limit_per_minute=6)

        def events():
            try:
                for event in designer.run(config, city=city, language=language, history=history, call=call):
                    kind = event.pop('type')
                    yield _sse(kind, event)
            except CodedAPIException as exc:
                call.failed(exc)
                yield _sse('error', exc.detail)
                return
            except Exception as exc:  # noqa: BLE001 — the stream must end cleanly
                call.failed(exc)
                yield _sse('error', {'detail': 'The assistant failed.', 'code': 'ai_provider_error'})
                return
            call.ok()
            usage = call.usage
            yield _sse('done', {'input_tokens': getattr(usage, 'input_tokens', None),
                                'output_tokens': getattr(usage, 'output_tokens', None)})

        response = StreamingHttpResponse(events(), content_type='text/event-stream; charset=utf-8')
        response['Cache-Control'] = 'no-cache, no-store'
        response['X-Accel-Buffering'] = 'no'  # nginx (inner and edge) must not buffer the stream
        return response


class UnitDesignerCreateView(APIView):
    """POST /ai/unit-designer/create/ {unit} → a DRAFT lesson plan owned by
    the teacher (re-validated: the client can't smuggle unpublished items)."""

    permission_classes = [IsEducationAuthor]

    def post(self, request):
        city = get_request_city_or_default(request)
        try:
            unit, warnings = designer.validate_unit(request.data.get('unit'), city)
        except AIInvalidOutput as exc:
            raise ValidationError({'unit': str(exc.detail['detail'])}) from exc
        plan = designer.create_plan(unit, city=city, author=request.user)
        return Response({'id': str(plan.id), 'warnings': warnings}, status=status.HTTP_201_CREATED)


# ---------------------------------------------------------------------------
# JSON assistants grounded on server-side data
# ---------------------------------------------------------------------------

def _json_call(request, operation, system_vars, user_content, *, images=None):
    """One governed JSON completion: system prompt from ai.yaml, user content
    built by the server (plus optional images)."""
    config = _config_for(operation)
    city = get_request_city_or_default(request)
    call = begin(user_id=request.user.id, city=city, operation=operation, config=config)
    content = [{'type': 'text', 'text': json.dumps(user_content, ensure_ascii=False, default=str)}]
    content += list(images or [])
    messages = [
        {'role': 'system', 'content': _render_prompt(config.prompts[operation], variables=system_vars)
         + '\n\nReturn ONLY valid JSON. Do not invent facts that are not in the data.'},
        {'role': 'user', 'content': content if images else content[0]['text']},
    ]
    try:
        completion = LLMClient(config).complete(messages, json_mode=True)
        call.add(completion.usage)
        try:
            data = json.loads(completion.content)
        except ValueError as exc:
            raise AIInvalidOutput() from exc
    except CodedAPIException as exc:
        call.failed(exc)
        raise
    call.ok()
    return data, config


def _vars(request, language):
    city = get_request_city_or_default(request)
    return {'city': city.name, 'country': city.country_name, 'language': language}


class QuizGenerateView(APIView):
    """POST /ai/assist/quiz-generate/ {heritage_items: [ids], count, types, language}
    → {questions: [...]} in ActivityQuestion shape (validated, not saved)."""

    permission_classes = [IsEducationAuthor]

    class Input(serializers.Serializer):
        heritage_items = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=10)
        count = serializers.IntegerField(min_value=1, max_value=15, default=5)
        types = serializers.ListField(child=serializers.ChoiceField(
            choices=['single_choice', 'multiple_choice', 'true_false', 'short_answer']), required=False)
        language = serializers.CharField(max_length=10, default='es')

    def post(self, request):
        data = self.Input(data=request.data)
        data.is_valid(raise_exception=True)
        city = get_request_city_or_default(request)
        items = list(catalog.published_items(city).filter(pk__in=data.validated_data['heritage_items']))
        if not items:
            raise ValidationError({'heritage_items': 'No published items of this city.'})
        result, _config = _json_call(request, 'quiz_generate', _vars(request, data.validated_data['language']), {
            'items': [catalog.item_detail(i) for i in items], 'count': data.validated_data['count'],
            'types': data.validated_data.get('types') or ['single_choice', 'true_false', 'short_answer'],
        })
        questions = []
        for index, raw in enumerate((result or {}).get('questions') or []):
            serializer = ActivityQuestionSerializer(data={**(raw if isinstance(raw, dict) else {}), 'order': index})
            if serializer.is_valid():
                clean = dict(serializer.validated_data)
                clean.pop('id', None)
                questions.append(clean)
        if not questions:
            raise AIInvalidOutput()
        return Response({'questions': questions[:data.validated_data['count']]})


class ItemSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = ItemSummary
        fields = ['id', 'heritage_item', 'level', 'language', 'text', 'status', 'ai_model', 'created_at', 'updated_at']
        read_only_fields = ['heritage_item', 'level', 'language', 'status', 'ai_model', 'created_at', 'updated_at']


class ItemSummaryViewSet(mixins.ListModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """/heritage-summaries/?heritage_item=<id> — approved summaries for
    everyone; drafts for education authors. POST generate/ drafts one with
    the AI; POST {id}/approve/ (curator of the item's city) publishes it.
    PATCH edits the text (editors), which sends it back to draft."""

    serializer_class = ItemSummarySerializer

    def get_permissions(self):
        if self.action == 'list':
            return [permissions.AllowAny()]
        return [IsEducationAuthor()]

    def get_queryset(self):
        qs = ItemSummary.objects.filter(heritage_item__status='published').select_related('heritage_item')
        if not can_author_education(self.request.user):
            qs = qs.filter(status=ItemSummary.STATUS_APPROVED)
        item = self.request.query_params.get('heritage_item')
        return qs.filter(heritage_item_id=item) if item else qs

    def perform_update(self, serializer):
        serializer.save(status=ItemSummary.STATUS_DRAFT, approved_by=None)

    @action(detail=False, methods=['post'])
    def generate(self, request):
        item = get_object_or_404(HeritageItem, pk=request.data.get('heritage_item'), status='published')
        level = request.data.get('level')
        if level not in dict(ItemSummary.LEVEL_CHOICES):
            raise ValidationError({'level': 'easy, general or advanced.'})
        language = str(request.data.get('language') or 'es')[:10]
        result, config = _json_call(request, 'item_summary', {**_vars(request, language), 'level': level},
                                    {'item': catalog.item_detail(item, max_chars=8000), 'level': level})
        text = str((result or {}).get('text') or '').strip()
        if not text:
            raise AIInvalidOutput()
        summary, _ = ItemSummary.objects.update_or_create(
            heritage_item=item, level=level, language=language,
            defaults={'text': text[:6000], 'status': ItemSummary.STATUS_DRAFT, 'ai_model': config.model,
                      'created_by': request.user, 'approved_by': None},
        )
        return Response(ItemSummarySerializer(summary).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        summary = self.get_object()
        if not is_city_curator(request.user, summary.heritage_item.city_id):
            raise PermissionDenied('Only a curator of the item\'s city can publish summaries.')
        summary.status, summary.approved_by = ItemSummary.STATUS_APPROVED, request.user
        summary.save(update_fields=['status', 'approved_by', 'updated_at'])
        return Response(ItemSummarySerializer(summary).data)


class ContributionFromPhotoView(APIView):
    """POST /ai/assist/contribution-from-photo/ {media: [own image ids], notes, language}
    → {title, description, historical_period, keywords} proposed from the
    pictures (vision). Only the caller's own, not-yet-public uploads."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        ids = request.data.get('media') or []
        if not isinstance(ids, list) or not 1 <= len(ids) <= 4:
            raise ValidationError({'media': 'Between 1 and 4 images.'})
        media = list(MediaFile.objects.filter(pk__in=ids, uploaded_by=request.user, file_type='image'))
        if len(media) != len(set(map(str, ids))):
            raise ValidationError({'media': 'Only your own image uploads.'})
        images = []
        for m in media:
            with m.file.open('rb') as fh:
                images.append(image_part(fh.read()))
        language = str(request.data.get('language') or 'es')[:10]
        result, _config = _json_call(request, 'contribution_from_photo', _vars(request, language),
                                     {'notes': str(request.data.get('notes') or '')[:2000]}, images=images)
        result = result if isinstance(result, dict) else {}
        periods = {'pre-columbian', 'colonial', 'republican', 'contemporary', 'unknown'}
        return Response({
            'title': str(result.get('title') or '')[:200],
            'description': str(result.get('description') or '')[:5000],
            'historical_period': result.get('historical_period') if result.get('historical_period') in periods else None,
            'keywords': [str(k)[:60] for k in result.get('keywords') or [] if str(k).strip()][:10],
        })


# ---------------------------------------------------------------------------
# Background jobs (transcription)
# ---------------------------------------------------------------------------

class AIJobSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIJob
        fields = ['id', 'kind', 'status', 'params', 'result', 'error', 'created_at', 'started_at', 'finished_at']
        read_only_fields = fields


class AIJobViewSet(mixins.CreateModelMixin, mixins.RetrieveModelMixin, mixins.ListModelMixin,
                   viewsets.GenericViewSet):
    """POST /ai/jobs/ {kind: 'transcribe', media: <id>} queues work for the
    `run_ai_worker` process; GET /ai/jobs/{id}/ polls it. Media must be the
    caller's own upload, or one they curate in its item's city."""

    serializer_class = AIJobSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return AIJob.objects.filter(user=self.request.user)

    def create(self, request, *args, **kwargs):
        if request.data.get('kind') != AIJob.KIND_TRANSCRIBE:
            raise ValidationError({'kind': 'transcribe'})
        _config_for('transcript_summary')
        media = get_object_or_404(MediaFile, pk=request.data.get('media'), file_type__in=('audio', 'video'))
        allowed = media.uploaded_by_id == request.user.id or request.user.is_staff or any(
            is_city_curator(request.user, item.city_id)
            for item in list(media.heritage_items_as_audio.all()) + list(media.heritage_items_as_video.all())
        )
        if not allowed:
            raise PermissionDenied('Not your media.')
        if AIJob.objects.filter(user=request.user, status__in=(AIJob.STATUS_QUEUED, AIJob.STATUS_RUNNING)).count() >= 3:
            raise ValidationError('Too many jobs in progress.')
        city = get_request_city_or_default(request)
        job = AIJob.objects.create(kind=AIJob.KIND_TRANSCRIBE, user=request.user, city=city,
                                   params={'media': str(media.pk), 'language': str(request.data.get('language') or '')[:10]})
        return Response(AIJobSerializer(job).data, status=status.HTTP_202_ACCEPTED)
