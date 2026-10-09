"""Lesson-plan PDFs (P.6, improved in V3 Fase 4).

Two documents from the same plan, rendered with reportlab (pure Python):

- ``audience="teacher"`` (default) — the teacher guide: objectives, timing,
  materials, curriculum standards, every activity, the FULL answer key with
  feedback, rubrics, and an attribution page (licences, sources, AI use).
  Contains the answer key → education authors and plan editors only (the
  view enforces it).
- ``audience="participant"`` — the participant sheet: activities with their
  instructions, bound heritage item summaries, the questions WITHOUT answers,
  space to write, a field-task checklist, and a compact credits block. Safe
  for anyone who can see the plan.

:func:`build_lesson_plan_story` returns the flowables (unit-testable without
parsing a PDF); :func:`build_lesson_plan_pdf` renders them.

Escaping: reportlab's Paragraph parses a small XML markup, so EVERY text goes
through :func:`_esc` (plain-text fields) or :func:`_html_paragraphs`
(sanitized-HTML fields: re-sanitized, flattened, unescaped, re-escaped). A
``<script>`` in a prompt is printed literally and an ``&`` in a title cannot
break the markup.
"""

from __future__ import annotations

import html
import io
import re
from xml.sax.saxutils import escape as _xml_escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Flowable,
    KeepTogether,
    ListFlowable,
    ListItem,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.doctemplate import LayoutError

from .exports.common import (
    AI_LABEL,
    attribution_lines,
    correct_answer_text,
    file_slug,
    ordered_activities,
    plan_attribution,
    plan_questions,
    published_item,
    published_route,
    xml_safe,
)
from .sanitize import sanitize_html

AUDIENCES = ('teacher', 'participant')
# A table row can't split across pages: text inside a cell is capped so one
# row always fits on a page (longer text is cut with "…").
MAX_CELL_CHARS = 1500


class PDFLayoutTooComplex(ValueError):
    """The plan's content can't be laid out on A4 pages (reportlab LayoutError)."""

_TAG_RE = re.compile(r'<[^>]+>')
_BLOCK_END_RE = re.compile(r'<\s*(br\s*/?|/p|/li|/h[1-6]|/div|/tr|/blockquote)\s*>', re.I)
_LI_RE = re.compile(r'<li[^>]*>(.*?)</li>', re.I | re.S)
_WS_RE = re.compile(r'[ \t\r\f\v]+')

# Brand terracotta (matches the SPA primary-600).
_PRIMARY = colors.HexColor('#b55a3a')

_KIND_LABELS = {'content': 'Contenido', 'quiz': 'Cuestionario', 'field_task': 'Tarea de campo',
                'discussion': 'Debate / reflexión'}
_TYPE_LABELS = {'hook': 'Motivación', 'explore': 'Exploración', 'explain': 'Explicación',
                'practice': 'Práctica', 'assess': 'Evaluación', 'reflect': 'Reflexión'}
_QTYPE_LABELS = {'single_choice': 'Opción única', 'multiple_choice': 'Opción múltiple',
                 'true_false': 'Verdadero / falso', 'short_answer': 'Respuesta corta'}
_DEFAULT_CHECKLIST = [
    'Ubica el lugar y comprueba que es seguro trabajar allí.',
    'Observa con atención y toma notas de lo que ves.',
    'Registra evidencias (foto, dibujo o audio) respetando a las personas.',
    'Anota la fecha, la hora y el lugar exacto.',
]


def _esc(value) -> str:
    """Plain text → reportlab markup (escaped, whitespace collapsed)."""
    if value is None:
        return ''
    return _xml_escape(_WS_RE.sub(' ', xml_safe(str(value))).strip()).replace('\n', '<br/>')


def _html_paragraphs(value) -> list[str]:
    """Sanitized-HTML field → list of escaped paragraph strings."""
    if not value:
        return []
    if not isinstance(value, str):
        value = str(value)
    clean = xml_safe(sanitize_html(value) or '')
    clean = re.sub(r'<li[^>]*>', '• ', clean, flags=re.I)
    flat = _TAG_RE.sub(' ', _BLOCK_END_RE.sub('\n', clean))
    out = []
    for line in html.unescape(flat).split('\n'):
        line = _WS_RE.sub(' ', line).strip()
        if line:
            out.append(_xml_escape(line))
    return out


def _checklist_items(instructions) -> list[str]:
    clean = sanitize_html(instructions or '') or ''
    items = []
    for raw in _LI_RE.findall(clean):
        text = _WS_RE.sub(' ', html.unescape(_TAG_RE.sub(' ', raw))).strip()
        if text:
            items.append(text)
    return items


def _truncate(text, limit=600) -> str:
    text = _WS_RE.sub(' ', str(text or '')).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + '…'


def _cell(text) -> str:
    """Escaped markup for text shown inside a table cell (capped, see MAX_CELL_CHARS)."""
    return _esc(_truncate(text, MAX_CELL_CHARS))


def _styles():
    base = getSampleStyleSheet()
    return {
        'title': ParagraphStyle('lp_title', parent=base['Title'], textColor=_PRIMARY, fontSize=20),
        'subtitle': ParagraphStyle('lp_subtitle', parent=base['Heading3'], textColor=colors.grey, spaceBefore=0),
        'h2': ParagraphStyle('lp_h2', parent=base['Heading2'], textColor=_PRIMARY, spaceBefore=10),
        'h3': ParagraphStyle('lp_h3', parent=base['Heading3'], spaceBefore=6),
        'body': ParagraphStyle('lp_body', parent=base['BodyText'], alignment=TA_LEFT, fontSize=10, leading=14),
        'meta': ParagraphStyle('lp_meta', parent=base['BodyText'], textColor=colors.grey, fontSize=9),
        'key': ParagraphStyle('lp_key', parent=base['BodyText'], fontSize=10, leading=14,
                              textColor=colors.HexColor('#14532d')),
        'box': ParagraphStyle('lp_box', parent=base['BodyText'], fontSize=10, leading=15, leftIndent=8),
    }


def _table(data, widths, header=True):
    table = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#dddddd')),
    ]
    if header:
        style += [('BACKGROUND', (0, 0), (-1, 0), _PRIMARY), ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                  ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#faf6f4')])]
    table.setStyle(TableStyle(style))
    return table


def _writing_lines(n=3):
    table = Table([[''] for _ in range(n)], colWidths=[170 * mm], rowHeights=[9 * mm] * n)
    table.setStyle(TableStyle([('LINEBELOW', (0, 0), (-1, -1), 0.5, colors.HexColor('#9ca3af'))]))
    return table


class _Box(Flowable):
    """An empty tick box (Helvetica has no ballot-box glyph)."""

    size = 3.6 * mm

    def wrap(self, *_args):
        return self.size, self.size

    def draw(self):
        self.canv.setLineWidth(0.7)
        self.canv.rect(0, 0, self.size, self.size)


def _checkboxes(texts, s, *, inline=False):
    """Tick-box rows: one per text, or all on one line when ``inline``."""
    style = TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('LEFTPADDING', (0, 0), (-1, -1), 2),
                        ('TOPPADDING', (0, 0), (-1, -1), 1), ('BOTTOMPADDING', (0, 0), (-1, -1), 1)])
    if inline:
        row, widths = [], []
        for text in texts:
            row += [_Box(), Paragraph(_cell(text), s['body'])]
            widths += [6 * mm, 35 * mm]
        table = Table([row], colWidths=widths, hAlign='LEFT')
    else:
        table = Table([[_Box(), Paragraph(_cell(t), s['body'])] for t in texts],
                      colWidths=[8 * mm, 158 * mm], hAlign='LEFT')
    table.setStyle(style)
    return table


def _bullets(paragraphs):
    return ListFlowable([ListItem(p) for p in paragraphs], bulletType='bullet')


def _activity_header(i, a, s):
    bits = [_KIND_LABELS.get(a.kind, ''), _TYPE_LABELS.get(a.activity_type, a.activity_type or '')]
    if a.duration_minutes:
        bits.append(f'{a.duration_minutes} min')
    meta = ' · '.join(b for b in bits if b)
    return Paragraph(f"{i}. {_esc(a.title)} <font color='#888888' size='9'>({_esc(meta)})</font>", s['h3'])


def _bound_content(a, s, *, limit=600):
    out = []
    # Only still-published content is printed (a draft item bound earlier stays out).
    item, route = published_item(a), published_route(a)
    if item is not None:
        out.append(Paragraph(f'<b>Patrimonio:</b> {_esc(item.title)}', s['body']))
        if item.description:
            out.append(Paragraph(_esc(_truncate(item.description, limit)), s['body']))
    elif route is not None:
        out.append(Paragraph(f'<b>Ruta:</b> {_esc(route.title)}', s['body']))
        if route.description:
            out.append(Paragraph(_esc(_truncate(route.description, limit)), s['body']))
    elif a.educational_resource_id:
        out.append(Paragraph(f'<b>Recurso:</b> {_esc(a.educational_resource.title)}', s['body']))
    if a.visualization_id:
        viz = a.visualization
        if viz is not None and viz.visibility == 'public':
            out.append(Paragraph(f'<b>Visualización:</b> {_esc(viz.title)}', s['body']))
    return out


def _header(plan, s, label, attribution):
    story = [Paragraph(_esc(plan.title) or 'Plan de lección', s['title']),
             Paragraph(_esc(label), s['subtitle'])]
    meta_bits = [b for b in (plan.subject, plan.grade_level, attribution['city']) if b]
    if meta_bits:
        story.append(Paragraph(' · '.join(_esc(b) for b in meta_bits), s['meta']))
    if attribution['ai_used']:
        story.append(Paragraph(f'<b>{_esc(AI_LABEL)}</b>', s['meta']))
    return story


def _credits(attribution, s, heading='Créditos y licencias'):
    story = [Paragraph(heading, s['h2'])]
    for line in attribution_lines(attribution):
        story.append(Paragraph(_esc(line), s['body']))
    return story


# ---- teacher guide ----------------------------------------------------------

def _teacher_story(plan, activities, groups, attribution, s):
    story = _header(plan, s, 'Guía docente', attribution)
    total = plan.estimated_total_minutes or sum((a.duration_minutes or 0) for a in activities)
    if total:
        story.append(Paragraph(f'Duración total: {total} min', s['meta']))
    story.append(Paragraph(f'Licencia: {_esc(attribution["license_label"])}'
                           + (f' — {_esc(attribution["license_url"])}' if attribution['license_url'] else ''),
                           s['meta']))
    if plan.summary:
        story += [Spacer(1, 6), Paragraph(_esc(plan.summary), s['body'])]

    objectives = [o for o in (plan.objectives or []) if str(o).strip()]
    if objectives:
        story.append(Paragraph('Objetivos de aprendizaje', s['h2']))
        story.append(_bullets([Paragraph(_esc(o), s['body']) for o in objectives]))

    if activities:
        story.append(Paragraph('Temporización', s['h2']))
        rows, running = [['#', 'Actividad', 'Tipo', 'Min', 'Acumulado']], 0
        for i, a in enumerate(activities, start=1):
            running += a.duration_minutes or 0
            rows.append([str(i), Paragraph(_cell(a.title), s['body']),
                         _KIND_LABELS.get(a.kind, a.kind), str(a.duration_minutes or '—'),
                         f'{running} min' if a.duration_minutes else '—'])
        story.append(_table(rows, [10 * mm, 80 * mm, 32 * mm, 15 * mm, 23 * mm]))

    materials = [(a.title, a.materials) for a in activities if (a.materials or '').strip()]
    if materials:
        story.append(Paragraph('Materiales', s['h2']))
        story.append(_bullets([Paragraph(f'<b>{_esc(t)}:</b> {_esc(m)}', s['body']) for t, m in materials]))

    standards = list(plan.standards.all())
    if standards:
        story.append(Paragraph('Estándares curriculares', s['h2']))
        story.append(_bullets([Paragraph(f'<b>{_esc(st.code)}</b> — {_esc(st.description)}', s['body'])
                               for st in standards]))
    elif plan.curriculum_alignment:
        story.append(Paragraph('Alineación curricular', s['h2']))
        story.append(Paragraph(_esc(plan.curriculum_alignment), s['body']))

    by_activity = {g['activity_id']: g['questions'] for g in groups}
    if activities:
        story.append(Paragraph('Secuencia de actividades', s['h2']))
        for i, a in enumerate(activities, start=1):
            story.append(_activity_header(i, a, s))
            story += [Paragraph(p, s['body']) for p in _html_paragraphs(a.instructions)]
            story += _bound_content(a, s, limit=400)
            if a.materials:
                story.append(Paragraph(f'<i>Materiales:</i> {_esc(a.materials)}', s['meta']))
            n = len(by_activity.get(str(a.id), []))
            if n:
                story.append(Paragraph(f'Cuestionario: {n} pregunta(s) — ver la clave de respuestas.', s['meta']))

    if groups:
        story.append(Paragraph('Clave de respuestas', s['h2']))
        number = 0
        for group in groups:
            story.append(Paragraph(_esc(group['activity_title']), s['h3']))
            for q in group['questions']:
                number += 1
                block = [Paragraph(
                    f'<b>{number}.</b> {_esc(q["prompt"])} <font color="#888888" size="8">'
                    f'({_esc(_QTYPE_LABELS.get(q["question_type"], ""))} · {q["points"]} pt'
                    f'{" · " + _esc(AI_LABEL) if q["ai_generated"] else ""})</font>', s['body'])]
                if q['question_type'] in ('single_choice', 'multiple_choice'):
                    for c in q['choices']:
                        mark = '<b>[correcta]</b> ' if c['correct'] else ''
                        block.append(Paragraph(f'– {mark}{_esc(c["text"])}', s['box']))
                block.append(Paragraph(f'<b>Respuesta correcta:</b> {_esc(correct_answer_text(q))}', s['key']))
                if q['feedback']:
                    block.append(Paragraph(f'<b>Retroalimentación:</b> {_esc(q["feedback"])}', s['body']))
                story.append(KeepTogether(block + [Spacer(1, 4)]))

    for rubric in plan.rubrics.all():
        story.append(Paragraph(f'Rúbrica: {_esc(rubric.title)}', s['h2']))
        if rubric.description:
            story.append(Paragraph(_esc(rubric.description), s['body']))
        criteria = sorted(rubric.criteria.all(), key=lambda c: c.order)
        if criteria:
            data = [['Criterio', 'Puntos', 'Niveles']]
            for c in criteria:
                levels = '; '.join(
                    f"{lv.get('level', '')} ({lv.get('points', '')})"
                    for lv in (c.levels or []) if isinstance(lv, dict)
                )
                data.append([Paragraph(_cell(c.label), s['body']), str(c.max_points),
                             Paragraph(_cell(levels or '—'), s['body'])])
            story.append(_table(data, [55 * mm, 20 * mm, 85 * mm]))

    story.append(PageBreak())
    story += _credits(attribution, s)
    if not attribution['ai_used']:
        story.append(Paragraph('Uso de IA: no se declaró uso de inteligencia artificial en este material.',
                               s['meta']))
    return story


# ---- participant sheet ------------------------------------------------------

def _participant_question(number, q, s):
    block = [Paragraph(f'<b>{number}.</b> {_esc(q["prompt"])}', s['body'])]
    qtype = q['question_type']
    if qtype in ('single_choice', 'multiple_choice'):
        if qtype == 'multiple_choice':
            block.append(Paragraph('<i>Puedes marcar varias opciones.</i>', s['meta']))
        block.append(_checkboxes([c['text'] for c in q['choices']], s))
    elif qtype == 'true_false':
        block.append(_checkboxes(['Verdadero', 'Falso'], s, inline=True))
    else:
        block.append(_writing_lines(3))
    block.append(Spacer(1, 6))
    return KeepTogether(block)


def _participant_story(plan, activities, groups, attribution, s):
    story = _header(plan, s, 'Hoja del participante', attribution)
    story.append(Spacer(1, 4))
    fields = Table([['Nombre:', '', 'Fecha:', '']], colWidths=[18 * mm, 82 * mm, 15 * mm, 45 * mm])
    fields.setStyle(TableStyle([('LINEBELOW', (1, 0), (1, 0), 0.5, colors.grey),
                                ('LINEBELOW', (3, 0), (3, 0), 0.5, colors.grey),
                                ('FONTSIZE', (0, 0), (-1, -1), 10)]))
    story += [fields, Spacer(1, 6)]
    if plan.summary:
        story.append(Paragraph(_esc(plan.summary), s['body']))

    by_activity = {g['activity_id']: g['questions'] for g in groups}
    number = 0
    for i, a in enumerate(activities, start=1):
        story.append(_activity_header(i, a, s))
        checklist = _checklist_items(a.instructions) if a.kind == 'field_task' else []
        # A field task's list items become its checklist — don't print them twice.
        story += [Paragraph(p, s['body']) for p in _html_paragraphs(a.instructions)
                  if not (checklist and p.startswith('• '))]
        story += _bound_content(a, s)
        if a.kind == 'field_task':
            story.append(Paragraph('Lista de comprobación', s['h3']))
            items = checklist or list(_DEFAULT_CHECKLIST)
            if published_item(a) is not None:
                items.insert(0, f'Llega a: {a.heritage_item.title}')
            if (a.materials or '').strip():
                items.append(f'Lleva: {a.materials}')
            story.append(_checkboxes(items, s))
            story.append(Paragraph('Notas de campo', s['meta']))
            story.append(_writing_lines(4))
        questions = by_activity.get(str(a.id), [])
        for q in questions:
            number += 1
            story.append(_participant_question(number, q, s))
        if not questions and a.kind == 'discussion':
            story.append(Paragraph('Tus ideas', s['meta']))
            story.append(_writing_lines(4))

    story.append(Spacer(1, 10))
    story += _credits(attribution, s, heading='Créditos')
    return story


def build_lesson_plan_story(plan, audience='teacher', *, platform_base_url=''):
    """The flowables of the chosen document (see module docstring)."""
    if audience not in AUDIENCES:
        raise ValueError(f'Unknown audience {audience!r}')
    activities = ordered_activities(plan)
    groups = plan_questions(plan, activities)
    attribution = plan_attribution(plan, platform_base_url=platform_base_url, activities=activities, groups=groups)
    builder = _teacher_story if audience == 'teacher' else _participant_story
    return builder(plan, activities, groups, attribution, _styles())


def build_lesson_plan_pdf(plan, audience='teacher', *, platform_base_url='') -> tuple[io.BytesIO, str]:
    """Render ``plan`` to a PDF. Returns (BytesIO positioned at 0, filename)."""
    story = build_lesson_plan_story(plan, audience, platform_base_url=platform_base_url)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
        title=plan.title, author='Heritage Platform',
        subject='Guía docente' if audience == 'teacher' else 'Hoja del participante',
    )
    try:
        doc.build(story)
    except LayoutError as exc:
        raise PDFLayoutTooComplex(
            'Parte del contenido no cabe en una página A4 (un texto o una tabla demasiado grandes). '
            'Acorta ese texto e inténtalo de nuevo.'
        ) from exc
    buf.seek(0)
    suffix = 'guia-docente' if audience == 'teacher' else 'hoja-participante'
    return buf, f'{file_slug(plan.title, "plan")}-{suffix}.pdf'
