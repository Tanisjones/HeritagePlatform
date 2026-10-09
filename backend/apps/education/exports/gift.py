"""
GIFT export of a lesson plan's questions (V3 Fase 4) — the plain-text quiz
format Moodle (and several other LMSs) import.

Same mapping as the Moodle XML export (see ``moodle.py``):
single_choice ``{=a ~b}``, multiple_choice ``{~%50%a ~%50%b ~%-100%c}``,
true_false ``{TRUE}``/``{FALSE}``, short_answer ``{=answer}`` (or an essay
``{}`` when there is no expected answer). The author's feedback is the
general feedback (``####…``).

Escaping: the GIFT control characters ``~ = # { } :`` and the backslash
itself are backslash-escaped in every question text, answer and feedback;
line breaks become ``\\n`` (a blank line would end the question). Texts are
declared ``[html]`` and HTML-escaped first, so markup typed into a prompt is
shown, not run — and HTML escaping only introduces ``& ; < >``, none of which
is special in GIFT. The attribution goes in ``//`` comment lines at the top;
the category line (``$CATEGORY:``) is read verbatim to the end of the line by
Moodle, so it is NOT backslash-escaped (only flattened to one line).
"""

from __future__ import annotations

from .common import attribution_lines, file_slug, flat_questions, one_line, text_to_html, xml_safe
from .moodle import _fraction, category_path, multichoice_fractions, question_name

_SPECIALS = '\\~=#{}:'


def gift_escape(value) -> str:
    text = '' if value is None else str(value)
    out = []
    for ch in text.replace('\r\n', '\n').replace('\r', '\n'):
        if ch in _SPECIALS:
            out.append('\\' + ch)
        elif ch == '\n':
            out.append('\\n')
        else:
            out.append(ch)
    return ''.join(out)


def _html(value) -> str:
    """HTML-escape (no <br>: GIFT carries newlines as \\n) then GIFT-escape."""
    return gift_escape(text_to_html(value).replace('<br>', '\n'))


def build_question(index: int, q: dict) -> str:
    qtype = q['question_type']
    head = f'::{gift_escape(question_name(index, q))}::[html]{_html(q["prompt"])}'
    general = f'####{_html(q["feedback"])}' if q['feedback'] else ''
    if qtype == 'single_choice':
        answers = [('=' if c['correct'] else '~') + _html(c['text']) for c in q['choices']]
        body = '{\n\t' + '\n\t'.join(answers) + (f'\n\t{general}' if general else '') + '\n}'
    elif qtype == 'multiple_choice':
        answers = [f'~%{_fraction(weight)}%{_html(c["text"])}'
                   for c, weight in zip(q['choices'], multichoice_fractions(q['choices']))]
        body = '{\n\t' + '\n\t'.join(answers) + (f'\n\t{general}' if general else '') + '\n}'
    elif qtype == 'true_false':
        body = '{' + ('TRUE' if q.get('truth') else 'FALSE') + general + '}'
    elif q['correct_response']:
        body = '{=' + gift_escape(q['correct_response']) + general + '}'
    else:
        body = '{' + general + '}'  # essay
    return f'{head}{body}'


def build_gift(plan, groups, attribution) -> tuple[str, str]:
    """Return (GIFT text, filename)."""
    lines = [f'// {one_line(line)}' for line in attribution_lines(attribution)]
    lines += ['', f'$CATEGORY: {category_path(plan.title)}', '']
    for index, question in enumerate(flat_questions(groups), start=1):
        if question['ai_generated']:
            lines.append('// Asistido por IA')
        lines.append(build_question(index, question))
        lines.append('')
    # Control characters would survive the escaping and break the importer
    # (Moodle stores the questions as XML): strip what XML 1.0 forbids.
    return xml_safe('\n'.join(lines)), f'{file_slug(plan.title)}-gift.txt'
