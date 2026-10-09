"""
Study analysis panel (V3 Fase 3, E2): pre/post comparison per condition,
effect sizes and process traces. Descriptive statistics only — the export
remains the way to do inferential analysis — and only over participants
the team may read (active, non-quarantined consent).
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from statistics import mean, pstdev, stdev

from .consent import included_pseudonyms
from .export import _is_correct
from .models import Instrument, InstrumentItem
from .xapi_profile import VERBS

NO_CONDITION = 'Sin condición'
MIN_CELL = 5  # below this a cell's statistics are reported as "too few"


def condition_map(study) -> dict[str, str]:
    """pseudonym → condition label (via the study's learning groups)."""
    from apps.learning.models import Enrollment

    from .pseudonyms import user_pseudonym

    mapping = {}
    for enrollment in (Enrollment.objects.filter(group__study=study, group__condition__isnull=False)
                       .select_related('group__condition')):
        mapping[user_pseudonym(study, enrollment.user_id)] = enrollment.group.condition.label
    return mapping


def score(instrument: Instrument, items: list[InstrumentItem], answers: dict) -> float | None:
    """0-100: share of correct answers when the instrument has an answer key,
    else the mean of its Likert/number items rescaled to 0-100."""
    scored = [i for i in items if i.correct is not None]
    if scored:
        return 100 * sum(int(i.code in answers and _is_correct(i, answers[i.code])) for i in scored) / len(scored)
    values = []
    for item in items:
        value = answers.get(item.code)
        if item.item_type not in (InstrumentItem.TYPE_LIKERT, InstrumentItem.TYPE_NUMBER) or value in (None, ''):
            continue
        try:
            value = float(value)
        except (TypeError, ValueError):
            continue
        if item.item_type == InstrumentItem.TYPE_LIKERT:
            low, high = float(item.scale.get('min', 1)), float(item.scale.get('max', 5))
            if high > low:
                values.append(100 * (value - low) / (high - low))
    return mean(values) if values else None


def _scores(instrument, included):
    items = list(instrument.items.all())
    out = {}
    for response in instrument.responses.filter(pseudonym__in=included):
        value = score(instrument, items, response.answers or {})
        if value is not None:
            out[response.pseudonym] = value
    return out


def _stem(code):
    return re.sub(r'[-_]?(pre|post|pretest|posttest)$', '', code)


def pairs(study, pre_id=None, post_id=None):
    """(pre, post) instrument pairs: explicit, or matched by code stem
    ('conocimiento-pre' ↔ 'conocimiento-post'), or the only pre/post pair."""
    instruments = list(study.instruments.all())
    if pre_id and post_id:
        by_id = {str(i.id): i for i in instruments}
        if pre_id in by_id and post_id in by_id:
            return [(by_id[pre_id], by_id[post_id])]
        return []
    pres = [i for i in instruments if i.kind == Instrument.KIND_PRETEST]
    posts = [i for i in instruments if i.kind == Instrument.KIND_POSTTEST]
    matched = [(a, b) for a in pres for b in posts if _stem(a.code) == _stem(b.code)]
    if not matched and len(pres) == 1 and len(posts) == 1:
        matched = [(pres[0], posts[0])]
    return matched


def _describe(values):
    if len(values) < MIN_CELL:
        return {'n': len(values), 'mean': None, 'sd': None, 'too_few': True}
    return {'n': len(values), 'mean': round(mean(values), 1), 'sd': round(stdev(values), 1) if len(values) > 1 else 0,
            'too_few': False}


def prepost(study, pre, post, conditions, included):
    pre_scores, post_scores = _scores(pre, included), _scores(post, included)
    groups = defaultdict(lambda: {'pre': [], 'post': [], 'gain': []})
    for pseudonym in set(pre_scores) | set(post_scores):
        for key in (conditions.get(pseudonym, NO_CONDITION), '__all__'):
            cell = groups[key]
            if pseudonym in pre_scores:
                cell['pre'].append(pre_scores[pseudonym])
            if pseudonym in post_scores:
                cell['post'].append(post_scores[pseudonym])
            if pseudonym in pre_scores and pseudonym in post_scores:
                cell['gain'].append(post_scores[pseudonym] - pre_scores[pseudonym])

    def row(label, cell):
        gain = _describe(cell['gain'])
        # Paired effect size (Cohen's d_z): mean gain / sd of gains.
        d = None
        if not gain['too_few'] and len(cell['gain']) > 1:
            sd = stdev(cell['gain'])
            d = round(mean(cell['gain']) / sd, 2) if sd > 0 else None
        return {'condition': label, 'pre': _describe(cell['pre']), 'post': _describe(cell['post']),
                'gain': gain, 'effect_size_dz': d}

    result = {
        'pre': {'id': str(pre.id), 'code': pre.code, 'title': pre.title},
        'post': {'id': str(post.id), 'code': post.code, 'title': post.title},
        'overall': row('Total', groups['__all__']),
        'by_condition': [row(label, cell) for label, cell in sorted(groups.items()) if label != '__all__'],
    }
    # Complementary suppression: with exactly one arm hidden, the Total
    # minus the visible arms would give it away — hide the Total too.
    for key in ('pre', 'post', 'gain'):
        hidden = [r for r in result['by_condition'] if r[key]['too_few']]
        if len(hidden) == 1 and len(result['by_condition']) > 1 and not result['overall'][key]['too_few']:
            result['overall'][key] = {'n': result['overall'][key]['n'], 'mean': None, 'sd': None, 'too_few': True,
                                      'complementary': True}
            if key == 'gain':
                result['overall']['effect_size_dz'] = None
    # Between-condition contrast on gains when there are exactly two arms
    # with enough data (Hedges' g, pooled SD).
    arms = [(label, cell['gain']) for label, cell in sorted(groups.items())
            if label not in ('__all__', NO_CONDITION) and len(cell['gain']) >= MIN_CELL]
    if len(arms) == 2:
        (la, a), (lb, b) = arms
        pooled = math.sqrt(((len(a) - 1) * stdev(a) ** 2 + (len(b) - 1) * stdev(b) ** 2) / (len(a) + len(b) - 2))
        if pooled > 0:
            g = (mean(a) - mean(b)) / pooled * (1 - 3 / (4 * (len(a) + len(b)) - 9))
            result['contrast'] = {'a': la, 'b': lb, 'hedges_g': round(g, 2),
                                  'mean_gain_difference': round(mean(a) - mean(b), 1)}
    return result


def process(study, conditions, included):
    """Per-condition activity traces from the study's LRS."""
    wanted = {VERBS[k][0]: k for k in ('attempted', 'answered', 'completed', 'used-ai', 'arrived', 'submitted')}
    per_person = defaultdict(Counter)
    statements = (study.statements.filter(voided=False, pseudonym__in=included)
                  .exclude(credential__quarantined=True).values_list('pseudonym', 'verb'))
    for pseudonym, verb in statements.iterator():
        per_person[pseudonym]['statements'] += 1
        if verb in wanted:
            per_person[pseudonym][wanted[verb]] += 1
    by_condition = defaultdict(list)
    for pseudonym, counts in per_person.items():
        by_condition[conditions.get(pseudonym, NO_CONDITION)].append(counts)
    rows = []
    for label, people in sorted(by_condition.items()):
        n = len(people)
        row = {'condition': label, 'participants': n, 'too_few': n < MIN_CELL}
        for key in ('statements', 'attempted', 'answered', 'completed', 'used-ai', 'arrived', 'submitted'):
            values = [c[key] for c in people]
            row[key] = None if n < MIN_CELL else {'mean': round(mean(values), 1),
                                                  'sd': round(pstdev(values), 1),
                                                  'share_any': round(100 * sum(1 for v in values if v) / n)}
        rows.append(row)
    return rows


def analyse(study, *, pre_id=None, post_id=None) -> dict:
    included = included_pseudonyms(study)
    conditions = condition_map(study)
    arms = Counter(conditions.get(p, NO_CONDITION) for p in included)
    return {
        'participants': len(included),
        'min_cell': MIN_CELL,
        'conditions': [
            {'id': str(c.id), 'code': c.code, 'label': c.label, 'lesson': str(c.lesson_id) if c.lesson_id else None,
             'groups': [{'id': str(g.id), 'title': g.title} for g in c.groups.all()],
             'participants': arms.get(c.label, 0)}
            for c in study.conditions.prefetch_related('groups')
        ],
        'unassigned_participants': arms.get(NO_CONDITION, 0),
        'prepost': [prepost(study, a, b, conditions, included) for a, b in pairs(study, pre_id, post_id)],
        'process': process(study, conditions, included),
        'notes': [
            'Estadística descriptiva. Para inferencia, use la exportación (CSV + diccionario).',
            f'Las celdas con menos de {MIN_CELL} participantes no muestran estadísticos.',
        ],
    }
