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
import queue
import threading
import time
import uuid

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, permissions, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.cities.request import get_request_city_or_default
from apps.education.serializers import ActivityQuestionSerializer
from apps.heritage.models import HeritageItem, ItemSummary, MediaFile
from apps.users.permissions import can_author_education, is_city_curator

from . import catalog, designer
from .assist_views import _render_prompt
from .availability import AIInvalidOutput, AIServiceUnavailable, CodedAPIException, require_ai_available
from .governance import acquire_stream_slot, begin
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

class EventStreamRenderer(BaseRenderer):
    """Lets DRF accept `Accept: text/event-stream` (browsers' EventSource and
    our fetch reader send it; JSON-only renderers answered 406). The stream
    itself is a StreamingHttpResponse; this only renders early errors."""

    media_type = 'text/event-stream'
    format = 'event-stream'
    charset = 'utf-8'

    def render(self, data, accepted_media_type=None, renderer_context=None):
        return json.dumps(data, ensure_ascii=False, default=str).encode()


HEARTBEAT_SECONDS = 15


class StreamingAssistantView(APIView):
    """SSE plumbing shared by the conversational assistants: early errors as
    JSON, one stream per caller and a few site-wide (429 ai_stream_busy /
    ai_capacity), a producer thread so `: ping` heartbeats flow every 15 s
    while the provider is silent, and cancellation on client disconnect with
    the tokens spent so far still billed. Subclasses implement events()."""

    renderer_classes = [JSONRenderer, EventStreamRenderer]
    operation = ''
    rate_limit_per_minute = 6

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        if isinstance(response, Response):
            # Errors before the stream starts are plain JSON whatever the Accept.
            response.accepted_renderer = JSONRenderer()
            response.accepted_media_type = 'application/json'
            response['Content-Type'] = 'application/json'
        return response

    def stream_owner(self, request):
        """Key for the per-caller stream slot."""
        return request.user.id

    def prepare(self, request, config):
        """Validate the request; return the kwargs passed to events()."""
        raise NotImplementedError

    def events(self, config, *, call, cancel, **kwargs):
        raise NotImplementedError

    def post(self, request):
        config = _config_for(self.operation)
        kwargs = self.prepare(request, config)
        user_id = request.user.id if request.user.is_authenticated else None
        owner = self.stream_owner(request)
        call = begin(user_id=user_id, city=kwargs['city'], operation=self.operation, config=config,
                     rate_limit_per_minute=self.rate_limit_per_minute, rate_owner=owner)
        release = acquire_stream_slot(owner)
        events_queue: queue.Queue = queue.Queue()
        cancel = threading.Event()

        def produce():
            # Runs in its own thread so the response can send heartbeats while
            # the provider is silent. It alone records usage (ok/failed/
            # cancelled), so a disconnect never skips billing.
            from django.db import connection
            try:
                for event in self.events(config, call=call, cancel=cancel, **kwargs):
                    events_queue.put(('event', event))
                call.ok()
                usage = call.usage
                events_queue.put(('done', {'input_tokens': getattr(usage, 'input_tokens', None),
                                           'output_tokens': getattr(usage, 'output_tokens', None)}))
            except CodedAPIException as exc:
                call.failed(exc)
                events_queue.put(('error', exc.detail))
            except Exception as exc:  # noqa: BLE001 — the stream must end cleanly
                call.failed(exc)
                events_queue.put(('error', {'detail': 'The assistant failed.', 'code': 'ai_provider_error'}))
            finally:
                release()
                if threading.current_thread() is worker:
                    connection.close()  # this thread's own DB connection

        worker = threading.Thread(target=produce, daemon=True, name=f'{self.operation}-stream')

        def stream():
            worker.start()
            try:
                while True:
                    try:
                        kind, payload = events_queue.get(timeout=HEARTBEAT_SECONDS)
                    except queue.Empty:
                        yield ': ping\n\n'
                        continue
                    if kind == 'event':
                        event_type = payload.pop('type')
                        yield _sse(event_type, payload)
                    else:
                        yield _sse(kind, payload)
                        return
            finally:
                # Normal end or client disconnect (GeneratorExit): stop the
                # provider read at its next chunk.
                cancel.set()

        response = StreamingHttpResponse(stream(), content_type='text/event-stream; charset=utf-8')
        response['Cache-Control'] = 'no-cache, no-store'
        response['X-Accel-Buffering'] = 'no'  # nginx (inner and edge) must not buffer the stream
        return response


class UnitDesignerChatView(StreamingAssistantView):
    """POST /ai/chat/unit-designer/ {messages: [{role, content}], language}
    → text/event-stream: `delta` (text), `status` (tool use), `proposal`
    ({unit, warnings, proposal_token} — validated against the city's
    published catalogue), `error` ({detail, code}), `done` ({usage}), plus
    `: ping` comments every 15 s. The proposal is NOT saved: the teacher
    accepts it with POST /ai/unit-designer/create/."""

    permission_classes = [IsEducationAuthor]
    operation = 'unit_designer'

    def prepare(self, request, config):
        history = designer.clean_history(request.data.get('messages'))
        city = get_request_city_or_default(request)
        language = str(request.data.get('language') or getattr(city, 'default_language', 'es') or 'es')[:10]
        return {'city': city, 'language': language, 'history': history, 'user_id': request.user.id}

    def events(self, config, *, call, cancel, city, language, history, user_id):
        return designer.run(config, city=city, language=language, history=history, call=call,
                            user_id=user_id, cancel=cancel)


class AskHeritageChatView(StreamingAssistantView):
    """POST /ai/chat/ask-heritage/ {messages, language} — "Pregúntale al
    patrimonio": a guide grounded ONLY on the city's published items. Events
    as the designer's, plus `citations` ({items: [{id, title}]}: the cited
    items, verified as published items of the city). Signed-in users by
    default; AI_ASK_HERITAGE_ANONYMOUS=true opens it to visitors (one stream
    per IP, per-IP throttle)."""

    operation = 'ask_heritage'
    throttle_scope = 'ask_heritage'

    def get_permissions(self):
        from django.conf import settings
        if getattr(settings, 'AI_ASK_HERITAGE_ANONYMOUS', False):
            return [permissions.AllowAny()]
        return [permissions.IsAuthenticated()]

    def stream_owner(self, request):
        if request.user.is_authenticated:
            return request.user.id
        # The client's address as DRF derives it behind our proxies
        # (NUM_PROXIES), not REMOTE_ADDR — that is the nginx container.
        from rest_framework.throttling import BaseThrottle
        return 'ip:' + BaseThrottle().get_ident(request)

    def prepare(self, request, config):
        history = designer.clean_history(request.data.get('messages'))
        city = get_request_city_or_default(request)
        language = str(request.data.get('language') or getattr(city, 'default_language', 'es') or 'es')[:10]
        return {'city': city, 'language': language, 'history': history,
                'user_id': request.user.id if request.user.is_authenticated else None}

    def events(self, config, *, call, cancel, city, language, history, user_id):
        from .heritage_chat import run
        return run(config, city=city, language=language, history=history, call=call, user_id=user_id,
                   cancel=cancel)


class UnitDesignerCreateView(APIView):
    """POST /ai/unit-designer/create/ {unit, proposal_token} → a DRAFT lesson
    plan owned by the teacher. The token (issued with the proposal, bound to
    this user and city) is required; the unit may have been edited and is
    re-validated strictly (published content of this city, size limits)."""

    permission_classes = [IsEducationAuthor]

    def post(self, request):
        city = get_request_city_or_default(request)
        prompts = designer.read_proposal_token(request.data.get('proposal_token'), user_id=request.user.id,
                                               city_id=city.pk)
        try:
            unit, warnings = designer.validate_unit(request.data.get('unit'), city, strict=True)
        except AIInvalidOutput as exc:
            raise ValidationError({'unit': str(exc.detail['detail'])}) from exc
        plan = designer.create_plan(unit, city=city, author=request.user, ai_prompts=prompts)
        return Response({'id': str(plan.id), 'warnings': warnings}, status=status.HTTP_201_CREATED)


# ---------------------------------------------------------------------------
# JSON assistants grounded on server-side data
# ---------------------------------------------------------------------------

def _uuid(value, field):
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValidationError({field: 'A valid id is required.'}) from exc


def _json_call(request, operation, system_vars, user_content, *, images=None, city=None):
    """One governed JSON completion: system prompt from ai.yaml, user content
    built by the server (plus optional images). Usage is charged to `city`
    (the content's city) when given."""
    config = _config_for(operation)
    city = city or get_request_city_or_default(request)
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


def _vars(request, language, city=None):
    city = city or get_request_city_or_default(request)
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


class CurriculumAlignView(APIView):
    """POST /ai/assist/curriculum-align/ {lesson, language} → {suggestions:
    [{id, code, subject, description, reason}]}: standards of the plan's
    country that fit it, chosen by the model from the real catalogue (codes
    not in the catalogue are dropped). Nothing is saved: the teacher picks.

    A code repeated in two frameworks of the same country is written
    ``FRAMEWORK:CODE`` in the catalogue sent to the model (and matched back
    by (framework, code)), so two standards can never collide. The unit's
    text sent to the provider is bounded (see the MAX_* limits)."""

    permission_classes = [IsEducationAuthor]
    MAX_CANDIDATES = 400
    MAX_UNIT_TEXT = 4000        # summary + objectives, characters
    MAX_SUMMARY = 2000
    MAX_OBJECTIVE = 500
    MAX_ACTIVITIES = 20
    MAX_INSTRUCTIONS = 600      # per activity
    MAX_ACTIVITY_TEXT = 6000    # all activities' instructions together

    @classmethod
    def _unit_text(cls, plan):
        """(summary, objectives) capped at MAX_UNIT_TEXT characters together."""
        summary = str(plan.summary or '')[:cls.MAX_SUMMARY]
        budget = cls.MAX_UNIT_TEXT - len(summary)
        objectives = []
        for objective in plan.objectives if isinstance(plan.objectives, list) else []:
            text = str(objective or '')[:cls.MAX_OBJECTIVE]
            if budget <= 0:
                break
            objectives.append(text[:budget])
            budget -= len(objectives[-1])
        return summary, objectives

    def post(self, request):
        import re
        from collections import Counter

        from apps.education.models import CurriculumStandard, LessonPlan
        from apps.education.serializers import can_edit_plan

        if not isinstance(request.data, dict):
            raise ValidationError({'detail': 'A JSON object is required.'})
        plan = get_object_or_404(LessonPlan.objects.select_related('city'),
                                 pk=_uuid(request.data.get('lesson'), 'lesson'))
        if not can_edit_plan(request.user, plan):
            raise PermissionDenied('Only the plan\'s editors can align it.')
        candidates = list(CurriculumStandard.objects.filter(country=plan.city.country)
                          .order_by('framework', 'subject', 'code')[:self.MAX_CANDIDATES])
        if not candidates:
            raise ValidationError({'lesson': 'No curriculum catalogue for this country yet.'})
        repeated = {code for code, n in Counter(c.code for c in candidates).items() if n > 1}

        def token(standard):
            return f'{standard.framework}:{standard.code}' if standard.code in repeated else standard.code

        by_key = {(c.framework, c.code): c for c in candidates}
        by_token = {token(c): c for c in candidates}
        activities, activity_budget = [], self.MAX_ACTIVITY_TEXT
        for a in plan.activities.order_by('order')[:self.MAX_ACTIVITIES]:
            text = re.sub(r'<[^>]+>', ' ', a.instructions or '')[:min(self.MAX_INSTRUCTIONS, max(activity_budget, 0))]
            activity_budget -= len(text)
            activities.append({'title': a.title[:200], 'type': a.activity_type, 'kind': a.kind,
                               'instructions': text})
        summary, objectives = self._unit_text(plan)
        language = str(request.data.get('language') or 'es')[:10]
        result, _config = _json_call(
            request, 'curriculum_align', _vars(request, language, city=plan.city),
            {'unit': {'title': plan.title, 'summary': summary, 'subject': plan.subject,
                      'grade_level': plan.grade_level, 'objectives': objectives, 'activities': activities},
             'catalogue': [f'{token(c)} | {c.framework} | {c.subject} | {c.grade_level} | {c.description}'
                           for c in candidates]},
            city=plan.city,
        )
        suggestions, seen = [], set()
        raw = result.get('suggestions') if isinstance(result, dict) else None
        for entry in raw if isinstance(raw, list) else []:
            if not isinstance(entry, dict):
                continue
            code = str(entry.get('code') or '').strip()
            framework = str(entry.get('framework') or '').strip()
            standard = by_key.get((framework, code)) if framework else None
            if standard is None:
                standard = by_token.get(code)  # unique code, or FRAMEWORK:CODE
            if standard is None or standard.pk in seen:
                continue
            seen.add(standard.pk)
            suggestions.append({'id': str(standard.id), 'code': standard.code, 'subject': standard.subject,
                                'description': standard.description,
                                'reason': str(entry.get('reason') or '')[:400]})
        return Response({'suggestions': suggestions[:8]})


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

    @staticmethod
    def _require_can_change(user, summary):
        """An APPROVED summary is public content: only a curator of the item's
        city changes it (edit, regenerate). Drafts: their author or curators."""
        city_id = summary.heritage_item.city_id
        if is_city_curator(user, city_id):
            return
        if summary.status == ItemSummary.STATUS_APPROVED or summary.created_by_id != user.id:
            raise PermissionDenied("Only a curator of the item's city can change this summary.")

    def perform_update(self, serializer):
        self._require_can_change(self.request.user, serializer.instance)
        serializer.save(status=ItemSummary.STATUS_DRAFT, approved_by=None)

    @action(detail=False, methods=['post'])
    def generate(self, request):
        item = get_object_or_404(HeritageItem, pk=_uuid(request.data.get('heritage_item'), 'heritage_item'),
                                 status='published')
        level = request.data.get('level')
        if level not in dict(ItemSummary.LEVEL_CHOICES):
            raise ValidationError({'level': 'easy, general or advanced.'})
        language = str(request.data.get('language') or 'es')[:10]
        existing = ItemSummary.objects.filter(heritage_item=item, level=level, language=language).first()
        if existing is not None:
            self._require_can_change(request.user, existing)
        result, config = _json_call(request, 'item_summary',
                                    {**_vars(request, language, city=item.city), 'level': level},
                                    {'item': catalog.item_detail(item, max_chars=8000), 'level': level},
                                    city=item.city)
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
        ids = {_uuid(i, 'media') for i in ids}
        # Only the caller's own, not-yet-published uploads (a draft being
        # documented): never published media, never research evidence.
        media = list(
            MediaFile.objects.filter(pk__in=ids, uploaded_by=request.user, file_type='image')
            .exclude(heritage_items_main__status='published')
            .exclude(heritage_items_as_image__status='published')
            .exclude(field_evidence__isnull=False).distinct()
        )
        if len(media) != len(ids):
            raise ValidationError({'media': 'Only your own, not yet published image uploads.'})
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
# Inquiry assistants (Fase 3): question → visualization spec, interpretation
# ---------------------------------------------------------------------------

class IsInquiryAuthor(permissions.BasePermission):
    """The AI inquiry helpers cost provider tokens: teachers, curators and
    researchers (citizens build visualizations by hand)."""

    def has_permission(self, request, view):
        from apps.research.permissions import is_researcher
        return can_author_education(request.user) or is_researcher(request.user)


class ResearchAssistView(APIView):
    """POST /ai/assist/research-visualization/ {question, language} →
    {title, spec, rationale, data}: the spec is validated against the
    inquiry catalogue (no SQL) and run, so what comes back is real data.
    Public sources only — study data never goes to the provider here."""

    permission_classes = [IsInquiryAuthor]

    def post(self, request):
        from apps.cities.models import City
        from apps.inquiry import engine
        from apps.inquiry.views import filter_values

        question = str(request.data.get('question') or '').strip()
        if not 5 <= len(question) <= 1000:
            raise ValidationError({'question': 'Between 5 and 1000 characters.'})
        city = get_request_city_or_default(request)
        language = str(request.data.get('language') or 'es')[:10]
        public_catalogue = engine.catalogue()
        public_catalogue['sources'] = {k: v for k, v in public_catalogue['sources'].items() if not v['study']}
        public_catalogue['values'] = filter_values(city)
        cities = ', '.join(f'{c.slug} ({c.name})' for c in City.objects.all()[:20])
        result, config = _json_call(
            request, 'research_assistant',
            {**_vars(request, language, city=city),
             'catalogue': json.dumps(public_catalogue, ensure_ascii=False), 'cities': cities},
            {'question': question}, city=city,
        )
        if not isinstance(result, dict):
            raise AIInvalidOutput('The assistant did not return a proposal.')
        spec = result.get('spec')
        rationale = str(result.get('rationale') or '')[:2000]
        if not spec:
            return Response({'title': '', 'spec': None, 'rationale': rationale, 'data': None})
        if isinstance(spec, dict) and spec.get('source') in ('field_evidence', 'instrument_responses'):
            raise AIInvalidOutput('The assistant proposed study data; only public data is available here.')
        try:
            spec = engine.validate_spec(spec)
            data = engine.run(spec, city=city)
        except DjangoValidationError as exc:
            raise AIInvalidOutput(f'The proposed chart is not valid: {exc.messages[0]}') from exc
        from apps.inquiry.serializers import ai_token
        return Response({'title': str(result.get('title') or question)[:200], 'spec': spec,
                         'rationale': rationale, 'data': data, 'ai_token': ai_token(request.user.id, spec)})


class InterpretVisualizationView(APIView):
    """POST /ai/assist/interpret-visualization/ {visualization, language} →
    {reading, caveats}. The data is recomputed server-side (never taken from
    the client) and only aggregates are sent. Study visualizations: only for
    the study's data team, and only if the study's current consent form
    allows AI processing; always in the published (suppressed) form."""

    permission_classes = [IsInquiryAuthor]

    def post(self, request):
        from apps.inquiry import engine
        from apps.inquiry.views import _approved_study_access, _study_access, visible_visualizations
        from apps.research.models import Study

        viz = get_object_or_404(visible_visualizations(request.user),
                                pk=_uuid(request.data.get('visualization'), 'visualization'))
        access = None
        if viz.is_study_data:
            from apps.research.consent import active_consents
            study = _study_access(request.user)(viz.spec['study'])
            # Per participant: only people whose OWN accepted consent version
            # allows AI processing (a newer form nobody accepted covers no one).
            participants = set(active_consents(study).filter(consent_form__allows_ai_processing=True)
                               .values_list('pseudonym', flat=True))
            if not participants:
                raise PermissionDenied("No participant's consent covers AI processing.")
            access = _approved_study_access(viz)
        else:
            participants = None
        try:
            data = engine.run(viz.spec, city=viz.city, study_access=access, public=viz.is_study_data,
                              participants=participants)
        except DjangoValidationError as exc:
            raise ValidationError(exc.message_dict if hasattr(exc, 'error_dict') else exc.messages) from exc
        compact = json.dumps(data, ensure_ascii=False, default=str)
        if data.get('kind') == 'regions':
            compact = json.dumps({'kind': 'regions', 'rows': data.get('rows'), 'notes': data.get('notes')},
                                 ensure_ascii=False)
        elif data.get('kind') == 'points':
            compact = json.dumps({'kind': 'points', 'count': len(data['points'])}, ensure_ascii=False)
        language = str(request.data.get('language') or 'es')[:10]
        result, _config = _json_call(
            request, 'interpret_visualization', _vars(request, language, city=viz.city),
            {'title': viz.title, 'spec': viz.spec, 'data': compact[:30000]}, city=viz.city,
        )
        caveats = result.get('caveats') if isinstance(result.get('caveats'), list) else []
        return Response({'reading': str(result.get('reading') or '')[:3000],
                         'caveats': [str(c)[:300] for c in caveats[:6]]})


# ---------------------------------------------------------------------------
# Background jobs (transcription)
# ---------------------------------------------------------------------------

MAX_TRANSCRIPTION_BYTES = 50 * 1024 * 1024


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

    def get_permissions(self):
        if self.action == 'create':
            # Transcription is a teaching/curation tool (and costs provider
            # tokens): education authors only.
            return [IsEducationAuthor()]
        return super().get_permissions()

    def get_queryset(self):
        qs = AIJob.objects.filter(user=self.request.user).order_by('-created_at')
        media = self.request.query_params.get('media')
        if media:
            qs = qs.filter(params__media=str(_uuid(media, 'media')))
        return qs

    def create(self, request, *args, **kwargs):
        if request.data.get('kind') != AIJob.KIND_TRANSCRIBE:
            raise ValidationError({'kind': 'transcribe'})
        config = _config_for('transcript_summary')
        media = get_object_or_404(
            MediaFile.objects.exclude(field_evidence__isnull=False),  # research evidence never goes out
            pk=_uuid(request.data.get('media'), 'media'), file_type__in=('audio', 'video'),
        )
        items = list(media.heritage_items_as_audio.all()) + list(media.heritage_items_as_video.all())
        allowed = media.uploaded_by_id == request.user.id or request.user.is_staff or any(
            is_city_curator(request.user, item.city_id) for item in items
        )
        if not allowed:
            raise PermissionDenied('Not your media.')
        try:
            size = media.size or media.file.size
        except (OSError, ValueError) as exc:
            raise ValidationError({'media': 'The file is not available.'}) from exc
        if size > MAX_TRANSCRIPTION_BYTES:
            raise ValidationError({'media': f'Files over {MAX_TRANSCRIPTION_BYTES // (1024 * 1024)} MB '
                                            'cannot be transcribed.'})
        if AIJob.objects.filter(user=request.user, status__in=(AIJob.STATUS_QUEUED, AIJob.STATUS_RUNNING)).count() >= 3:
            raise ValidationError('Too many jobs in progress.')
        city = items[0].city if items else get_request_city_or_default(request)
        # Admission control: budget/limits now, not only when the worker runs.
        begin(user_id=request.user.id, city=city, operation='transcript_summary', config=config)
        job = AIJob.objects.create(kind=AIJob.KIND_TRANSCRIBE, user=request.user, city=city,
                                   params={'media': str(media.pk), 'language': str(request.data.get('language') or '')[:10]})
        return Response(AIJobSerializer(job).data, status=status.HTTP_202_ACCEPTED)

    @action(detail=True, methods=['post'])
    def publish(self, request, pk=None):
        """A curator of the media's item city copies the (optionally edited)
        transcript onto the media, where it becomes public text."""
        job = self.get_object()
        if job.status != AIJob.STATUS_DONE or not (job.result or {}).get('transcript'):
            raise ValidationError('Nothing to publish.')
        media = get_object_or_404(MediaFile, pk=job.params.get('media'))
        items = list(media.heritage_items_as_audio.all()) + list(media.heritage_items_as_video.all())
        if not (request.user.is_staff or any(is_city_curator(request.user, item.city_id) for item in items)):
            raise PermissionDenied("Only a curator of the item's city can publish a transcript.")
        text = request.data.get('text', job.result['transcript'])
        if not isinstance(text, str) or len(text) > 200_000:
            raise ValidationError({'text': 'Text up to 200000 characters.'})
        media.text_content = text.strip()
        media.save(update_fields=['text_content'])
        return Response({'media': str(media.pk), 'text_content': media.text_content})
