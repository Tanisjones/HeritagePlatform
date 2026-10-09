"""
The AI unit designer (V3 Fase 2, D4): a teacher describes a unit in plain
words; the model — grounded in the city's published catalogue, with tools to
look items up — proposes a complete, editable lesson plan that only becomes
real when the teacher accepts it.

Nothing the model returns is trusted: every proposal is re-validated here
(published items of this city only, real routes, valid question shapes)
before it's shown, and again before it's saved.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from typing import Any, Iterator

from django.core import signing
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.education.models import ActivityQuestion, CurriculumStandard, LessonActivity, LessonPlan
from apps.education.sanitize import sanitize_html
from apps.education.serializers import ActivityQuestionSerializer
from apps.heritage.models import HeritageItem
from apps.routes.models import HeritageRoute

from . import catalog
from .assist_views import _render_prompt
from .availability import AIInvalidOutput, AIServiceUnavailable
from .llm import LLMClient

MAX_TOOL_ROUNDS = 6
MAX_HISTORY_CHARS = 30000
MAX_ACTIVITIES = 15
MAX_QUESTIONS_PER_ACTIVITY = 20
MAX_QUESTIONS = 100
PROPOSAL_MAX_AGE = 24 * 3600
_LINK_RE = re.compile(r'</?a\b[^>]*>', re.IGNORECASE)

TOOLS = [
    {'type': 'function', 'function': {
        'name': 'search_heritage',
        'description': "Search the city's published heritage items by words. Returns ids, titles, summaries.",
        'parameters': {'type': 'object', 'properties': {'query': {'type': 'string'}}, 'required': ['query']},
    }},
    {'type': 'function', 'function': {
        'name': 'get_heritage',
        'description': 'Full description of one published heritage item, by id.',
        'parameters': {'type': 'object', 'properties': {'id': {'type': 'string'}}, 'required': ['id']},
    }},
    {'type': 'function', 'function': {
        'name': 'list_routes',
        'description': "The city's published heritage walking routes.",
        'parameters': {'type': 'object', 'properties': {}},
    }},
    {'type': 'function', 'function': {
        'name': 'search_curriculum',
        'description': "Curriculum standards of the city's country matching some words.",
        'parameters': {'type': 'object', 'properties': {'query': {'type': 'string'}}, 'required': ['query']},
    }},
    {'type': 'function', 'function': {
        'name': 'propose_unit',
        'description': 'Show the teacher the complete unit proposal. Call once, when the unit is ready.',
        'parameters': {'type': 'object', 'properties': {'unit': {'type': 'object', 'properties': {
            'title': {'type': 'string'}, 'summary': {'type': 'string'},
            'subject': {'type': 'string'}, 'grade_level': {'type': 'string'},
            'estimated_total_minutes': {'type': 'integer'},
            'objectives': {'type': 'array', 'items': {'type': 'string'}},
            'activities': {'type': 'array', 'items': {'type': 'object', 'properties': {
                'title': {'type': 'string'},
                'activity_type': {'type': 'string', 'enum': ['hook', 'explore', 'explain', 'practice', 'assess', 'reflect']},
                'kind': {'type': 'string', 'enum': ['content', 'quiz', 'field_task', 'discussion']},
                'instructions': {'type': 'string'}, 'duration_minutes': {'type': 'integer'},
                'heritage_item_id': {'type': 'string'}, 'route_id': {'type': 'string'},
                'questions': {'type': 'array', 'items': {'type': 'object'}},
            }, 'required': ['title', 'activity_type', 'kind']}},
        }, 'required': ['title', 'objectives', 'activities']}}, 'required': ['unit']},
    }},
]

_ACTIVITY_TYPES = {c for c, _l in LessonActivity.ACTIVITY_TYPE_CHOICES}
_KINDS = {c for c, _l in LessonActivity.KIND_CHOICES}


def _prompt_key(prompt: str) -> str:
    return hashlib.sha256(' '.join(str(prompt).split()).lower().encode()).hexdigest()[:16]


def proposal_token(unit: dict, *, user_id, city_id) -> str:
    """Signed proof that a unit came from the designer (for this user/city),
    with fingerprints of its questions: provenance flags are set from it,
    never from the client's say-so."""
    prompts = [_prompt_key(q['prompt']) for a in unit['activities'] for q in a['questions']]
    return signing.dumps({'u': user_id, 'c': city_id, 'q': prompts}, salt='ai.unit-proposal', compress=True)


def read_proposal_token(token, *, user_id, city_id) -> set[str]:
    """The question fingerprints of a valid token for this user/city."""
    try:
        data = signing.loads(token or '', salt='ai.unit-proposal', max_age=PROPOSAL_MAX_AGE)
    except signing.BadSignature as exc:
        raise ValidationError({'proposal_token': 'Missing or invalid proposal; ask the assistant again.'}) from exc
    if data.get('u') != user_id or data.get('c') != city_id:
        raise ValidationError({'proposal_token': 'This proposal belongs to another user or city.'})
    return set(data.get('q') or [])


def validate_unit(unit: Any, city, *, strict: bool = False) -> tuple[dict, list[str]]:
    """Clean a proposed unit for `city`. Returns (unit, warnings); raises
    AIInvalidOutput if it isn't a usable unit at all. `strict` (a client
    submission) refuses oversize units instead of trimming them."""
    if not isinstance(unit, dict) or not isinstance(unit.get('activities'), list) or not unit.get('title'):
        raise AIInvalidOutput('The proposal is not a complete unit.')
    warnings: list[str] = []
    items = {str(i.pk): i for i in catalog.published_items(city)}
    routes = {str(r.pk): r for r in HeritageRoute.objects.filter(city=city, status='published')}
    clean = {
        'title': str(unit['title'])[:200], 'summary': str(unit.get('summary') or '')[:2000],
        'subject': str(unit.get('subject') or '')[:120], 'grade_level': str(unit.get('grade_level') or '')[:120],
        'estimated_total_minutes': unit.get('estimated_total_minutes') if isinstance(unit.get('estimated_total_minutes'), int) else None,
        'objectives': [str(o)[:300] for o in unit.get('objectives') or [] if str(o).strip()][:8],
        'activities': [],
    }
    if strict and len(unit['activities']) > MAX_ACTIVITIES:
        raise ValidationError({'unit': f'At most {MAX_ACTIVITIES} activities.'})
    total_questions = 0
    for position, raw in enumerate(unit['activities'][:MAX_ACTIVITIES]):
        if not isinstance(raw, dict) or not raw.get('title'):
            warnings.append(f'Actividad {position + 1} descartada: incompleta.')
            continue
        activity = {
            'title': str(raw['title'])[:200],
            'activity_type': raw.get('activity_type') if raw.get('activity_type') in _ACTIVITY_TYPES else 'explore',
            'kind': raw.get('kind') if raw.get('kind') in _KINDS else 'content',
            # Sanitized, and without links: model-written instructions must not
            # carry anyone to an arbitrary site.
            'instructions': _LINK_RE.sub('', sanitize_html(str(raw.get('instructions') or '')[:5000])),
            'duration_minutes': raw.get('duration_minutes') if isinstance(raw.get('duration_minutes'), int) else None,
            'heritage_item_id': None, 'heritage_item_title': None, 'route_id': None, 'route_title': None,
            'questions': [],
        }
        ref = str(raw.get('heritage_item_id') or '')
        if ref:
            if ref in items:
                activity['heritage_item_id'], activity['heritage_item_title'] = ref, items[ref].title
            else:
                warnings.append(f'«{activity["title"]}»: la ficha propuesta no existe o no está publicada; se ha quitado.')
        ref = str(raw.get('route_id') or '')
        if ref:
            if ref in routes:
                activity['route_id'], activity['route_title'] = ref, routes[ref].title
            else:
                warnings.append(f'«{activity["title"]}»: la ruta propuesta no existe; se ha quitado.')
        raw_questions = raw.get('questions') or []
        if not isinstance(raw_questions, list):
            raw_questions = []
        if strict and (len(raw_questions) > MAX_QUESTIONS_PER_ACTIVITY
                       or total_questions + len(raw_questions) > MAX_QUESTIONS):
            raise ValidationError({'unit': f'At most {MAX_QUESTIONS_PER_ACTIVITY} questions per activity '
                                           f'and {MAX_QUESTIONS} in total.'})
        room = min(MAX_QUESTIONS_PER_ACTIVITY, MAX_QUESTIONS - total_questions)
        if len(raw_questions) > room:
            warnings.append(f'«{activity["title"]}»: demasiadas preguntas; se han conservado {max(room, 0)}.')
            raw_questions = raw_questions[:max(room, 0)]
        total_questions += len(raw_questions)
        for q_index, question in enumerate(raw_questions):
            serializer = ActivityQuestionSerializer(data={**(question if isinstance(question, dict) else {}), 'order': q_index})
            if serializer.is_valid():
                data = dict(serializer.validated_data)
                data.pop('id', None)
                activity['questions'].append(data)
            else:
                warnings.append(f'«{activity["title"]}»: una pregunta no válida se ha descartado.')
        clean['activities'].append(activity)
    if not clean['activities']:
        raise AIInvalidOutput('The proposal has no usable activities.')
    return clean, warnings


@transaction.atomic
def create_plan(unit: dict, *, city, author, ai_prompts: set[str] | frozenset = frozenset()) -> LessonPlan:
    """Persist a validated unit as a DRAFT plan (never published by the AI).
    Questions are flagged ai_generated only when their prompt matches one the
    designer actually proposed (`ai_prompts`, from the signed token)."""
    plan = LessonPlan.objects.create(
        city=city, author=author, title=unit['title'], summary=unit['summary'], subject=unit['subject'],
        grade_level=unit['grade_level'], objectives=unit['objectives'],
        estimated_total_minutes=unit['estimated_total_minutes'], ai_assisted=True,
    )
    for order, raw in enumerate(unit['activities']):
        activity = LessonActivity.objects.create(
            lesson=plan, order=order, title=raw['title'], activity_type=raw['activity_type'], kind=raw['kind'],
            instructions=raw['instructions'], duration_minutes=raw['duration_minutes'],
            heritage_item=HeritageItem.objects.filter(pk=raw['heritage_item_id'], city=city, status='published').first()
            if raw.get('heritage_item_id') else None,
            route=HeritageRoute.objects.filter(pk=raw['route_id'], city=city, status='published').first()
            if raw.get('route_id') else None,
        )
        for q_order, question in enumerate(raw['questions']):
            ActivityQuestion.objects.create(activity=activity,
                                            ai_generated=_prompt_key(question['prompt']) in ai_prompts,
                                            **{**question, 'order': q_order})
    return plan


def _run_tool(name: str, args: dict, city) -> Any:
    if name == 'search_heritage':
        return catalog.search_items(city, str(args.get('query', '')))
    if name == 'get_heritage':
        item = catalog.published_items(city).filter(pk=args.get('id')).first() if _is_uuid(args.get('id')) else None
        return catalog.item_detail(item) if item else {'error': 'not found'}
    if name == 'list_routes':
        return catalog.published_routes(city)
    if name == 'search_curriculum':
        words = [w for w in str(args.get('query', '')).split() if len(w) > 3][:5]
        qs = CurriculumStandard.objects.filter(country=getattr(city, 'country', ''))
        for w in words:
            qs = qs.filter(description__icontains=w) | qs.filter(subject__icontains=w)
        return [{'code': s.code, 'subject': s.subject, 'grade': s.grade, 'description': s.description[:200]}
                for s in qs.distinct()[:10]]
    return {'error': f'unknown tool {name}'}


def _is_uuid(value) -> bool:
    import uuid
    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


def clean_history(messages: Any) -> list[dict]:
    """Only user/assistant text turns from the client; bounded."""
    if not isinstance(messages, list) or not messages:
        raise ValidationError({'messages': 'Required.'})
    history, total = [], 0
    for m in messages[-20:]:
        if not isinstance(m, dict) or m.get('role') not in ('user', 'assistant'):
            continue
        content = str(m.get('content') or '')[:6000]
        total += len(content)
        history.append({'role': m['role'], 'content': content})
    if total > MAX_HISTORY_CHARS:
        from .availability import AIInputTooLarge
        raise AIInputTooLarge()
    if not history or history[-1]['role'] != 'user':
        raise ValidationError({'messages': "The last message must be the teacher's."})
    return history


def run(config, *, city, language, history, call, user_id=None, cancel=None) -> Iterator[dict]:
    """The conversation loop, as events: status (tool use), delta (text),
    proposal (validated unit + warnings), done."""
    system = _render_prompt(config.prompts['unit_designer'], variables={
        'city': city.name, 'country': city.country_name, 'language': language,
        'catalog': catalog.compact_catalog(city),
    })
    messages = [{'role': 'system', 'content': system}, *history]
    client = LLMClient(config)
    deadline = time.monotonic() + config.request_timeout_seconds
    from .budget import enforce_budget
    for round_index in range(MAX_TOOL_ROUNDS):
        if round_index:
            # Each round re-sends the catalogue: the monthly cap is re-checked
            # so one request can't run far past it.
            enforce_budget(user_id=user_id, config=config)
        completion = None
        for event in client.stream(messages, tools=TOOLS, deadline=deadline, cancel=cancel):
            if event['type'] == 'delta':
                yield event
            else:
                completion = event['completion']
        call.add(completion.usage)
        if not completion.tool_calls:
            return
        messages.append({'role': 'assistant', 'content': completion.content or '', 'tool_calls': [
            {'id': tc.id, 'type': 'function', 'function': {'name': tc.name, 'arguments': json.dumps(tc.arguments, ensure_ascii=False)}}
            for tc in completion.tool_calls
        ]})
        for tc in completion.tool_calls:
            if tc.name == 'propose_unit':
                try:
                    unit, warnings = validate_unit(tc.arguments.get('unit'), city)
                except AIInvalidOutput as exc:
                    result = {'error': str(exc)}
                    yield {'type': 'status', 'text': 'invalid_proposal'}
                else:
                    yield {'type': 'proposal', 'unit': unit, 'warnings': warnings,
                           'proposal_token': proposal_token(unit, user_id=user_id, city_id=city.pk)}
                    return
            else:
                yield {'type': 'status', 'text': tc.name}
                result = _run_tool(tc.name, tc.arguments, city)
            messages.append({'role': 'tool', 'tool_call_id': tc.id,
                             'content': json.dumps(result, ensure_ascii=False, default=str)[:12000]})
    yield {'type': 'status', 'text': 'max_rounds'}
