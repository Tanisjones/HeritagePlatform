"""
Moodle XML quiz export of a lesson plan's questions (V3 Fase 4).

One ``<quiz>`` document: a category question (``$course$/<plan title>``, with
the attribution as the category's ``<info>``) followed by one question per
plan question, in activity order.

Mapping (our type → Moodle qtype):

- ``single_choice``   → ``multichoice`` ``<single>true</single>``; the correct
  option scores 100, the rest 0.
- ``multiple_choice`` → ``multichoice`` ``<single>false</single>``; each
  correct option scores ``100 / n_correct`` (so all correct = 100) and each
  wrong option ``-100 / n_wrong`` (so ticking every box nets 0 — Moodle
  clamps a question's grade at 0). Moodle only accepts the grades in its
  fixed list (:data:`MOODLE_GRADES`; 100/n is in it for n = 1..10). For any
  other count :func:`multichoice_fractions` splits the 100 % between the two
  allowed values around 100/n so the options add up to as close to 100 as
  possible WITHOUT exceeding it (e.g. 11 correct → nine at 10 % and two at
  5 %), never letting the importer round a value up past a total of 100.
  The wrong options get the same treatment with negative values. This is
  the closest partial-credit equivalent of the platform's own all-or-nothing
  grading that does not reward guessing.
- ``true_false``      → ``truefalse`` (the true or the false answer at 100).
- ``short_answer``    → ``shortanswer`` with ``correct_response`` as the only
  100 % answer (case-insensitive). With no expected answer it becomes an
  ``essay`` (manual grading) — a shortanswer with no answers would not import.

Texts go as ``format="html"`` with the plain text HTML-escaped first; ET then
escapes the markup for XML. A ``<script>`` in a prompt therefore reaches the
LMS as the visible text ``<script>``, never as markup. The author's feedback
is the ``<generalfeedback>``; AI-generated questions are tagged
``asistido-por-ia``.
"""

from __future__ import annotations

from xml.etree import ElementTree as ET

from ..scorm import _pretty_xml
from .common import (
    attribution_html, attribution_lines, file_slug, flat_questions, one_line, plain_title, text_to_html,
)


# Moodle's allowed answer grades (question_bank::fraction_options_full), in %.
MOODLE_GRADES = (100.0, 90.0, 250 / 3, 80.0, 75.0, 70.0, 200 / 3, 60.0, 50.0, 40.0, 100 / 3, 30.0, 25.0,
                 20.0, 50 / 3, 100 / 7, 12.5, 100 / 9, 10.0, 5.0)
_EPS = 1e-6


def split_grades(n: int) -> list[float]:
    """``n`` allowed Moodle grades (descending) whose sum is as close as possible
    to 100 without exceeding it: 100/n each when Moodle allows it, otherwise a
    mix of the allowed values just below and just above 100/n."""
    if n <= 0:
        return []
    target = 100 / n
    exact = next((g for g in MOODLE_GRADES if abs(g - target) < _EPS), None)
    if exact is not None:
        return [exact] * n
    below = max((g for g in MOODLE_GRADES if g < target), default=0.0)
    above = min((g for g in MOODLE_GRADES if g > target), default=below)
    values = [below] * n
    total = below * n
    for i in range(n):
        if total - below + above > 100 + _EPS:
            break
        values[i] = above
        total += above - below
    return values


def multichoice_fractions(choices) -> list[float]:
    """Per-choice grade (%) of a multiple-response question, in choice order:
    correct options share +100, wrong options share -100 (see module doc)."""
    positive = iter(split_grades(sum(1 for c in choices if c['correct'])))
    negative = iter(split_grades(sum(1 for c in choices if not c['correct'])))
    return [next(positive) if c['correct'] else -next(negative) for c in choices]


def _fraction(value: float) -> str:
    text = f'{value:.5f}'.rstrip('0').rstrip('.')
    return text if text not in ('-0', '') else '0'


def category_path(title: str) -> str:
    """``$course$/<title>`` — Moodle reads ``/`` as a sub-category separator
    and ``//`` as a literal slash."""
    return '$course$/' + one_line(title or 'Unidad').replace('/', '//')


def _text(parent, tag, value, *, fmt='html', html_value=True):
    node = ET.SubElement(parent, tag, {'format': fmt} if fmt else {})
    ET.SubElement(node, 'text').text = text_to_html(value) if html_value else (value or '')
    return node


def question_name(index: int, question: dict) -> str:
    """Plain-text name (no angle brackets: some LMS views print names raw)."""
    name = plain_title(question['prompt'], 60)
    return f'{index:02d}. {name or "Pregunta"}'


def _answer(parent, fraction, text, *, html_value=True):
    ans = ET.SubElement(parent, 'answer', {'fraction': fraction, 'format': 'html' if html_value else 'moodle_auto_format'})
    ET.SubElement(ans, 'text').text = text_to_html(text) if html_value else text
    fb = ET.SubElement(ans, 'feedback', {'format': 'html'})
    ET.SubElement(fb, 'text').text = ''
    return ans


def build_question(index: int, q: dict) -> ET.Element:
    qtype = q['question_type']
    moodle_type = {
        'single_choice': 'multichoice', 'multiple_choice': 'multichoice', 'true_false': 'truefalse',
        'short_answer': 'shortanswer' if q['correct_response'] else 'essay',
    }[qtype]
    node = ET.Element('question', {'type': moodle_type})
    name = ET.SubElement(node, 'name')
    ET.SubElement(name, 'text').text = question_name(index, q)
    _text(node, 'questiontext', q['prompt'])
    _text(node, 'generalfeedback', q['feedback'])
    ET.SubElement(node, 'defaultgrade').text = str(q['points'])
    ET.SubElement(node, 'penalty').text = '0' if moodle_type in ('truefalse', 'essay') else '0.3333333'
    ET.SubElement(node, 'hidden').text = '0'
    ET.SubElement(node, 'idnumber').text = q['id'][:100]

    if moodle_type == 'multichoice':
        multiple = qtype == 'multiple_choice'
        ET.SubElement(node, 'single').text = 'false' if multiple else 'true'
        ET.SubElement(node, 'shuffleanswers').text = 'true'
        ET.SubElement(node, 'answernumbering').text = 'abc'
        for tag in ('correctfeedback', 'partiallycorrectfeedback', 'incorrectfeedback'):
            _text(node, tag, '')
        weights = multichoice_fractions(q['choices']) if multiple else [
            100 if c['correct'] else 0 for c in q['choices']]
        for choice, value in zip(q['choices'], weights):
            _answer(node, _fraction(value), choice['text'])
    elif moodle_type == 'truefalse':
        truth = bool(q.get('truth'))
        _answer(node, '100' if truth else '0', 'true', html_value=False)
        _answer(node, '0' if truth else '100', 'false', html_value=False)
    elif moodle_type == 'shortanswer':
        ET.SubElement(node, 'usecase').text = '0'
        _answer(node, '100', q['correct_response'], html_value=False)
    else:  # essay
        ET.SubElement(node, 'responseformat').text = 'editor'
        ET.SubElement(node, 'responserequired').text = '1'
        ET.SubElement(node, 'responsefieldlines').text = '10'
        ET.SubElement(node, 'attachments').text = '0'
        _text(node, 'graderinfo', q['feedback'])
        _text(node, 'responsetemplate', '')

    if q['ai_generated']:
        tags = ET.SubElement(node, 'tags')
        ET.SubElement(ET.SubElement(tags, 'tag'), 'text').text = 'asistido-por-ia'
    return node


def build_moodle_xml(plan, groups, attribution) -> tuple[bytes, str]:
    """Return (UTF-8 XML bytes, filename)."""
    quiz = ET.Element('quiz')
    quiz.append(ET.Comment(' ' + ' | '.join(attribution_lines(attribution)).replace('--', '—') + ' '))
    category = ET.SubElement(quiz, 'question', {'type': 'category'})
    cat = ET.SubElement(category, 'category')
    ET.SubElement(cat, 'text').text = category_path(plan.title)
    info = ET.SubElement(category, 'info', {'format': 'html'})
    ET.SubElement(info, 'text').text = attribution_html(attribution)
    for index, question in enumerate(flat_questions(groups), start=1):
        quiz.append(build_question(index, question))
    return _pretty_xml(quiz).encode('utf-8'), f'{file_slug(plan.title)}-moodle.xml'
