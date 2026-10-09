"""
Shared plumbing for the lesson-plan export formats (V3 Fase 4).

Every export (Moodle XML, GIFT, QTI 3.0, Common Cartridge, the PDFs) reads the
plan through the same two helpers so they can't drift:

- :func:`plan_questions` — the plan's quiz, activity by activity, as plain
  dicts (the activity's own questions, else the legacy bound LOM bank — the
  same rule as the hp-player's ``unit_data``), with choices normalised and the
  AI provenance flag carried along.
- :func:`plan_attribution` — who made it, where, under which licence, from
  which heritage sources, and whether AI was involved. Every package and
  document renders it.

Question texts are PLAIN TEXT in the database; formats that want HTML get
them through :func:`text_to_html` (escaped, newlines → ``<br>``), so a
``<script>`` typed into a prompt can only ever be displayed, never run.
"""

from __future__ import annotations

import html
import re

from django.utils.text import slugify

from apps.heritage.licensing import license_label, license_url, rights_statement

AI_LABEL = 'Asistido por IA'
TRUE_VALUES = ('true', '1', 'yes', 'si', 'sí', 'verdadero', 'v', 't')
QUESTION_TYPES = ('single_choice', 'multiple_choice', 'true_false', 'short_answer')

_NCNAME_RE = re.compile(r'[A-Za-z_][A-Za-z0-9_.-]*')  # used with fullmatch (``$`` would accept a trailing \n)
_WS_RE = re.compile(r'\s+')
# Characters XML 1.0 forbids (C0 controls except \t \n \r, lone surrogates,
# U+FFFE/U+FFFF). ElementTree writes them out verbatim, producing a document
# no parser (nor LMS) will read.
_XML_ILLEGAL_RE = re.compile('[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]')


# ---- text helpers -----------------------------------------------------------

def xml_safe(value):
    """``value`` with every character illegal in XML 1.0 removed. Non-strings
    pass through unchanged. Every export builder runs its text through it (via
    ``scorm._pretty_xml`` for the XML documents), and the plan / activity /
    question serializers strip the same characters on write."""
    if not isinstance(value, str):
        return value
    return _XML_ILLEGAL_RE.sub('', value)


def xml_safe_data(value):
    """:func:`xml_safe` applied recursively to a JSON-like structure."""
    if isinstance(value, str):
        return xml_safe(value)
    if isinstance(value, list):
        return [xml_safe_data(v) for v in value]
    if isinstance(value, dict):
        return {k: xml_safe_data(v) for k, v in value.items()}
    return value


# ---- bound content ----------------------------------------------------------

def published_item(activity):
    """The activity's heritage item, or None when it is (no longer) published:
    a package or PDF leaves the platform, so a draft / withdrawn item must not
    travel with it."""
    item = getattr(activity, 'heritage_item', None) if getattr(activity, 'heritage_item_id', None) else None
    return item if item is not None and item.status == 'published' else None


def published_route(activity):
    """The activity's route, or None when it is (no longer) published."""
    route = getattr(activity, 'route', None) if getattr(activity, 'route_id', None) else None
    return route if route is not None and route.status == 'published' else None


def published_bank(activity):
    """The legacy bound LOM question bank, only while its heritage item is published."""
    lom = getattr(activity, 'lom_general', None) if getattr(activity, 'lom_general_id', None) else None
    if lom is None:
        return None
    item = getattr(lom, 'heritage_item', None)
    return lom if item is not None and item.status == 'published' else None


def text_to_html(value) -> str:
    """Plain text → safe HTML fragment (escaped; line breaks kept)."""
    text = '' if value is None else str(value)
    return html.escape(text, quote=False).replace('\r\n', '\n').replace('\n', '<br>')


def one_line(value, limit=None) -> str:
    text = _WS_RE.sub(' ', '' if value is None else str(value)).strip()
    if limit and len(text) > limit:
        text = text[: limit - 1].rstrip() + '…'
    return text


def plain_title(value, limit=None) -> str:
    """One-line title with no angle brackets — item/question names are shown
    as raw text by some LMS views, so markup must not even look like markup."""
    return one_line(value, limit).replace('<', '‹').replace('>', '›')


def file_slug(title, fallback='unidad') -> str:
    return slugify(title or '')[:60] or fallback


def safe_identifier(raw, fallback: str, taken: set) -> str:
    """A QTI/XML-safe identifier (NCName) for a choice id, unique in ``taken``."""
    candidate = str(raw or '')
    if not _NCNAME_RE.fullmatch(candidate) or candidate in taken:
        candidate = fallback
        n = 1
        while candidate in taken:
            n += 1
            candidate = f'{fallback}_{n}'
    taken.add(candidate)
    return candidate


# ---- questions --------------------------------------------------------------

def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _points(raw) -> int:
    try:
        return max(int(raw), 0)
    except (TypeError, ValueError):
        return 1


def normalise_question(question, *, activity_title='', activity_id='') -> dict:
    """Any question (ActivityQuestion, bank AssessmentQuestion or dict) → dict.

    ``true_false`` always ends up with a boolean ``truth``: from
    ``correct_response`` ('true'/'false'), else from a correct choice whose id
    or text reads as true/false (legacy bank rows).
    """
    qtype = str(_get(question, 'question_type') or 'single_choice')
    if qtype not in QUESTION_TYPES:
        qtype = 'single_choice'
    choices = []
    for idx, ch in enumerate(_get(question, 'choices') or [], start=1):
        if isinstance(ch, dict):
            choices.append({
                'id': str(ch.get('id') or f'CHOICE_{idx}'),
                'text': str(ch.get('text') or ch.get('label') or ''),
                'correct': bool(ch.get('correct')),
            })
        else:
            choices.append({'id': f'CHOICE_{idx}', 'text': str(ch), 'correct': False})
    correct_response = str(_get(question, 'correct_response') or '').strip()
    data = {
        'id': str(_get(question, 'id') or ''),
        'activity_id': str(activity_id or ''),
        'activity_title': activity_title or '',
        'question_type': qtype,
        'prompt': str(_get(question, 'prompt') or ''),
        'choices': choices,
        'correct_response': correct_response,
        'feedback': str(_get(question, 'feedback') or ''),
        'points': _points(_get(question, 'points', 1)),
        'ai_generated': bool(_get(question, 'ai_generated', False)),
    }
    if qtype == 'true_false':
        if correct_response:
            truth = correct_response.lower() in TRUE_VALUES
        else:
            marked = next((c for c in choices if c['correct']), None)
            truth = bool(marked) and (marked['id'].lower() in TRUE_VALUES or marked['text'].lower() in TRUE_VALUES)
        data['truth'] = truth
    return data


def _activity_questions(activity):
    questions = list(activity.questions.all())
    if not questions:
        bank = published_bank(activity)  # legacy bank binding
        if bank is not None:
            questions = list(bank.questions.all())
    return questions


def ordered_activities(plan):
    return list(
        plan.activities.order_by('order').select_related(
            'heritage_item__main_image', 'heritage_item__city', 'route', 'educational_resource',
            'lom_general__heritage_item', 'campaign', 'visualization',
        ).prefetch_related('questions', 'lom_general__questions')
    )


def plan_questions(plan, activities=None) -> list[dict]:
    """[{activity_id, activity_title, activity_kind, questions: [dict…]}] for
    every activity that has questions, in the plan's order."""
    groups = []
    for activity in activities if activities is not None else ordered_activities(plan):
        questions = [
            normalise_question(q, activity_title=activity.title, activity_id=activity.id)
            for q in _activity_questions(activity)
        ]
        if questions:
            groups.append({
                'activity_id': str(activity.id), 'activity_title': activity.title,
                'activity_kind': activity.kind, 'questions': questions,
            })
    return groups


def flat_questions(groups) -> list[dict]:
    return [q for g in groups for q in g['questions']]


def correct_answer_text(question: dict) -> str:
    """Human-readable answer key line (for the teacher guide / feedback)."""
    qtype = question['question_type']
    if qtype == 'true_false':
        return 'Verdadero' if question.get('truth') else 'Falso'
    if qtype == 'short_answer':
        return question['correct_response'] or '(respuesta abierta: la corrige el docente)'
    correct = [c['text'] for c in question['choices'] if c['correct']]
    return '; '.join(correct) if correct else '(sin opción correcta marcada)'


# ---- attribution ------------------------------------------------------------

def author_display_name(user) -> str:
    """Public name of an author — never their e-mail (packages leave the platform)."""
    if user is None:
        return ''
    full = one_line(xml_safe(user.get_full_name() or ''))
    if full:
        return full
    profile = getattr(user, 'profile', None)
    return one_line(xml_safe(getattr(profile, 'display_name', '') or ''))


def plan_attribution(plan, *, platform_base_url='', activities=None, groups=None) -> dict:
    """Everything a package must credit. Pure data; each format renders it."""
    base = (platform_base_url or '').rstrip('/')
    city = plan.city
    activities = activities if activities is not None else ordered_activities(plan)
    groups = groups if groups is not None else plan_questions(plan, activities)
    ai_questions = sum(1 for q in flat_questions(groups) if q['ai_generated'])

    sources, seen = [], set()
    for activity in activities:
        item = published_item(activity)
        route = published_route(activity)
        if item is not None and ('item', item.pk) not in seen:
            seen.add(('item', item.pk))
            image = item.main_image
            item_city = getattr(item, 'city', None) or city
            sources.append({
                'kind': 'heritage_item', 'title': item.title,
                'city': getattr(item_city, 'name', ''),
                'url': f'{base}/{item_city.slug}/heritage/{item.pk}' if base and item_city else '',
                'image_rights': rights_statement(getattr(image, 'license', '') or '',
                                                 getattr(image, 'attribution', '') or '') if image else '',
            })
        if route is not None and ('route', route.pk) not in seen:
            seen.add(('route', route.pk))
            sources.append({'kind': 'route', 'title': route.title, 'city': getattr(city, 'name', ''),
                            'url': f'{base}/{city.slug}/routes/{route.pk}' if base else '',
                            'image_rights': ''})
        if activity.educational_resource_id and ('resource', activity.educational_resource_id) not in seen:
            seen.add(('resource', activity.educational_resource_id))
            sources.append({'kind': 'resource', 'title': activity.educational_resource.title,
                            'city': getattr(city, 'name', ''), 'url': '', 'image_rights': ''})

    author = author_display_name(plan.author)
    ai_used = bool(plan.ai_assisted or ai_questions)
    ai_parts = []
    if plan.ai_assisted:
        ai_parts.append('la unidad se diseñó con el asistente de IA de la plataforma')
    if ai_questions:
        ai_parts.append(f'{ai_questions} pregunta(s) se generaron con IA')
    return {
        'title': plan.title,
        'authors': [author] if author else [],
        'authors_text': author or 'Docente de Heritage Platform',
        'city': getattr(city, 'name', ''),
        'city_slug': getattr(city, 'slug', ''),
        'country': getattr(city, 'country_name', '') or getattr(city, 'country', ''),
        'license': plan.license or '',
        'license_label': license_label(plan.license or '') or 'Licencia no especificada',
        'license_url': license_url(plan.license or ''),
        'sources': sources,
        'ai_used': ai_used,
        'ai_questions': ai_questions,
        'ai_statement': (f'{AI_LABEL}: ' + ' y '.join(ai_parts) + '.') if ai_used else '',
        'plan_url': f'{base}/{city.slug}/learn/plans/{plan.pk}' if base and city else '',
        'platform': 'Heritage Platform',
    }


def attribution_lines(attr: dict) -> list[str]:
    """The attribution as plain-text lines (comments, text files, PDFs)."""
    lines = [
        f'«{one_line(attr["title"])}» · {attr["platform"]}',
        f'Autoría: {attr["authors_text"]}',
        f'Ciudad: {attr["city"]}' + (f' ({attr["country"]})' if attr['country'] else ''),
        'Licencia: ' + ' — '.join(p for p in (attr['license'], attr['license_label'], attr['license_url']) if p),
    ]
    if attr['plan_url']:
        lines.append(f'Original: {attr["plan_url"]}')
    for src in attr['sources']:
        line = f'Fuente: {one_line(src["title"])}' + (f' ({src["city"]})' if src['city'] else '')
        if src['url']:
            line += f' — {src["url"]}'
        if src['image_rights']:
            line += f' — Imagen: {src["image_rights"]}'
        lines.append(line)
    if attr['ai_used']:
        lines.append(attr['ai_statement'])
    return lines


def attribution_html(attr: dict) -> str:
    """The attribution as a standalone, escaped HTML fragment."""
    e = html.escape
    rows = [
        f'<p><strong>{e(attr["title"])}</strong> · {e(attr["platform"])}</p>',
        '<dl>',
        f'<dt>Autoría</dt><dd>{e(attr["authors_text"])}</dd>',
        f'<dt>Ciudad</dt><dd>{e(attr["city"])}{(" (" + e(attr["country"]) + ")") if attr["country"] else ""}</dd>',
    ]
    licence = e(attr['license_label'])
    if attr['license_url']:
        licence = f'<a href="{e(attr["license_url"])}" rel="license">{licence}</a>'
    if attr['license']:
        licence += f' <code>{e(attr["license"])}</code>'
    rows.append(f'<dt>Licencia</dt><dd>{licence}</dd>')
    if attr['plan_url']:
        rows.append(f'<dt>Original</dt><dd><a href="{e(attr["plan_url"])}">{e(attr["plan_url"])}</a></dd>')
    rows.append('</dl>')
    if attr['sources']:
        rows.append('<h2>Fuentes patrimoniales</h2><ul>')
        for src in attr['sources']:
            title = e(src['title'])
            if src['url']:
                title = f'<a href="{e(src["url"])}">{title}</a>'
            extra = f' ({e(src["city"])})' if src['city'] else ''
            if src['image_rights']:
                extra += f' — Imagen: {e(src["image_rights"])}'
            rows.append(f'<li>{title}{extra}</li>')
        rows.append('</ul>')
    if attr['ai_used']:
        rows.append(f'<p class="hp-ai"><strong>{e(AI_LABEL)}</strong> — {e(attr["ai_statement"][len(AI_LABEL) + 2:])}</p>')
    return '\n'.join(rows)


def bank_attribution(lom, *, platform_base_url='') -> dict:
    """Attribution for a heritage item's question bank (QTI bank export)."""
    base = (platform_base_url or '').rstrip('/')
    item = lom.heritage_item
    city = getattr(item, 'city', None)
    rights = getattr(lom, 'rights', None) if hasattr(lom, 'rights') else None
    licence = getattr(rights, 'license', '') or ''
    holder = (getattr(rights, 'attribution', '') or '').strip()
    ai_questions = sum(1 for q in lom.questions.all() if getattr(q, 'ai_generated', False))
    return {
        'title': lom.title, 'authors': [holder] if holder else [],
        'authors_text': holder or 'Comunidad de Heritage Platform',
        'city': getattr(city, 'name', ''), 'city_slug': getattr(city, 'slug', ''),
        'country': getattr(city, 'country_name', '') or getattr(city, 'country', ''),
        'license': licence, 'license_label': license_label(licence) or 'Licencia no especificada',
        'license_url': license_url(licence),
        'sources': [{'kind': 'heritage_item', 'title': item.title, 'city': getattr(city, 'name', ''),
                     'url': f'{base}/{city.slug}/heritage/{item.pk}' if base and city else '',
                     'image_rights': ''}] if item is not None else [],
        'ai_used': bool(ai_questions), 'ai_questions': ai_questions,
        'ai_statement': f'{AI_LABEL}: {ai_questions} pregunta(s) se generaron con IA.' if ai_questions else '',
        'plan_url': '', 'platform': 'Heritage Platform',
    }
