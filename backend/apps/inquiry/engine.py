"""
The inquiry data engine (V3 Fase 3, E1): a declarative dataset/visualization
spec is validated against a fixed catalogue of sources, dimensions and
measures, then compiled to ORM aggregates. There is no free SQL and no free
field access: what a spec can ask for is exactly what SOURCES declares.

Spec (all keys but `source` optional):

    {"source": "heritage_items",
     "cities": ["riobamba", "tarragona"],       # default: the owner's city
     "filters": {"heritage_category": ["arquitectura"], "year_from": 1500},
     "group_by": ["heritage_category"],          # 0-2 dimensions
     "measure": "count",                          # count | share | per_1000 | …
     "chart": "bar",
     "options": {"limit": 20},
     "study": "<uuid>", "instrument": "<uuid>"}   # study sources only

Public sources read PUBLISHED catalogue content only. Study sources
(field_evidence, instrument_responses) read consented, non-quarantined
participants only, are visible to the study's data team, and — when a
visualization of them is published — small cells are suppressed and point
maps refused (see `run(..., public=True)`).
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.db.models.functions import ExtractYear

from apps.cities.models import City
from apps.heritage.models import HeritageItem, HeritageRelation, Parish
from apps.routes.models import HeritageRoute

CHARTS = ('bar', 'stacked_bar', 'pie', 'treemap', 'line', 'timeline', 'table',
          'map_points', 'heatmap', 'choropleth', 'network', 'terms')
ROW_CHARTS = ('bar', 'stacked_bar', 'pie', 'treemap', 'line', 'timeline', 'table')
MAX_ROWS = 200
MAX_POINTS = 2000
MAX_NODES = 300
MIN_PUBLIC_CELL = 5  # k-anonymity floor for published study aggregates
MAX_CITIES = 6


@dataclass(frozen=True)
class Dim:
    key: str
    label: str
    charts: tuple = ROW_CHARTS


# --- dimensions per source ---------------------------------------------------

ITEM_DIMS = {
    'city': Dim('city', 'Ciudad'),
    'heritage_type': Dim('heritage_type', 'Tipo de patrimonio'),
    'heritage_category': Dim('heritage_category', 'Categoría'),
    'parish': Dim('parish', 'Parroquia'),
    'historical_period': Dim('historical_period', 'Periodo histórico'),
    'century': Dim('century', 'Siglo'),
    'decade': Dim('decade', 'Década'),
    'tag': Dim('tag', 'Etiqueta'),
    'year_added': Dim('year_added', 'Año de alta en la plataforma'),
}
ROUTE_DIMS = {
    'city': Dim('city', 'Ciudad'),
    'difficulty': Dim('difficulty', 'Dificultad'),
    'theme': Dim('theme', 'Tema'),
    'is_official': Dim('is_official', 'Oficial'),
}
EVIDENCE_DIMS = {
    'campaign': Dim('campaign', 'Campaña'),
    'parish': Dim('parish', 'Parroquia'),
    'week': Dim('week', 'Semana'),
    'condition': Dim('condition', 'Condición'),
    # plus 'obs:<code>' for single_choice/boolean observation fields
}
RESPONSE_DIMS = {
    'condition': Dim('condition', 'Condición'),
    # plus 'item:<code>' for choice/likert items
}

SOURCES = {
    'heritage_items': {
        'label': 'Fichas de patrimonio publicadas',
        'dims': ITEM_DIMS,
        'measures': ('count', 'share', 'per_1000'),
        'charts': CHARTS[:-2] + ('terms',),
    },
    'routes': {
        'label': 'Rutas publicadas',
        'dims': ROUTE_DIMS,
        'measures': ('count', 'share'),
        'charts': ROW_CHARTS,
    },
    'relations': {
        'label': 'Red de relaciones entre fichas',
        'dims': {},
        'measures': ('count',),
        'charts': ('network', 'table'),
    },
    'field_evidence': {
        'label': 'Evidencias de campo (estudio)',
        'dims': EVIDENCE_DIMS,
        'measures': ('count', 'share', 'participants'),
        'charts': ROW_CHARTS + ('map_points', 'heatmap', 'choropleth'),
        'study': True,
    },
    'instrument_responses': {
        'label': 'Respuestas a cuestionarios (estudio)',
        'dims': RESPONSE_DIMS,
        'measures': ('count', 'share', 'mean'),
        'charts': ROW_CHARTS,
        'study': True,
    },
}

FILTER_KEYS = {
    'heritage_items': ('heritage_type', 'heritage_category', 'parish', 'historical_period', 'tag',
                       'year_from', 'year_to'),
    'routes': ('difficulty', 'theme'),
    'relations': ('heritage_type', 'heritage_category', 'parish', 'historical_period', 'tag', 'relation_type'),
    'field_evidence': ('campaign', 'parish'),
    'instrument_responses': ('condition',),
}


def catalogue() -> dict:
    """What the builder UI and the research assistant may choose from."""
    return {
        'charts': list(CHARTS),
        'sources': {
            key: {
                'label': src['label'],
                'dims': [{'key': d.key, 'label': d.label} for d in src['dims'].values()],
                'measures': list(src['measures']),
                'charts': list(src['charts']),
                'filters': list(FILTER_KEYS[key]),
                'study': bool(src.get('study')),
            }
            for key, src in SOURCES.items()
        },
    }


# --- validation ----------------------------------------------------------------

def _err(message):
    raise ValidationError({'spec': message})


def _str_list(value, name, limit=50):
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > limit:
        _err(f'filters.{name} must be a list (≤{limit}).')
    return [str(v)[:120] for v in value]


def validate_spec(spec: Any) -> dict:
    """Return a normalized copy of `spec` or raise ValidationError."""
    if not isinstance(spec, dict):
        _err('A JSON object is required.')
    source = spec.get('source')
    if source not in SOURCES:
        _err(f'Unknown source. Use one of: {", ".join(SOURCES)}.')
    src = SOURCES[source]
    chart = spec.get('chart') or ('network' if source == 'relations' else 'bar')
    if chart not in src['charts']:
        _err(f'Chart "{chart}" is not available for {source}.')
    measure = spec.get('measure') or 'count'
    if measure not in src['measures']:
        _err(f'Measure "{measure}" is not available for {source}.')

    group_by = spec.get('group_by') or []
    if not isinstance(group_by, list) or len(group_by) > 2:
        _err('group_by: up to two dimensions.')
    for dim in group_by:
        if not isinstance(dim, str) or not (dim in src['dims'] or _dynamic_dim(source, dim)):
            _err(f'Unknown dimension "{dim}" for {source}.')
    if len(set(group_by)) != len(group_by):
        _err('group_by: repeated dimension.')

    if chart in ROW_CHARTS and chart != 'table' and not group_by:
        _err(f'A {chart} chart needs at least one dimension.')
    if chart in ('pie', 'treemap', 'timeline') and len(group_by) > 1:
        _err(f'A {chart} chart takes one dimension.')
    if chart == 'stacked_bar' and len(group_by) != 2:
        _err('A stacked bar chart needs two dimensions.')
    if chart in ('map_points', 'heatmap', 'network', 'terms') and group_by:
        _err(f'A {chart} chart takes no dimensions.')
    if chart == 'choropleth':
        group_by = ['parish']
    if measure == 'per_1000' and group_by[:1] != ['parish']:
        _err('per_1000 (per inhabitants) needs parish as the first dimension.')
    if measure == 'mean' and not spec.get('options', {}).get('value_item'):
        _err('mean needs options.value_item (a numeric or Likert item code).')

    filters = spec.get('filters') or {}
    if not isinstance(filters, dict):
        _err('filters must be an object.')
    unknown = set(filters) - set(FILTER_KEYS[source])
    if unknown:
        _err(f'Unknown filters: {", ".join(sorted(unknown))}.')
    clean_filters: dict[str, Any] = {}
    for key, value in filters.items():
        if key in ('year_from', 'year_to'):
            if value in (None, ''):
                continue
            try:
                clean_filters[key] = int(value)
            except (TypeError, ValueError):
                _err(f'filters.{key} must be a year.')
        else:
            values = _str_list(value, key)
            if values:
                clean_filters[key] = values

    cities = spec.get('cities') or []
    if not isinstance(cities, list) or len(cities) > MAX_CITIES:
        _err(f'cities: up to {MAX_CITIES} city slugs.')

    options = spec.get('options') or {}
    if not isinstance(options, dict):
        _err('options must be an object.')
    try:
        limit = max(1, min(int(options.get('limit') or 30), MAX_ROWS))
    except (TypeError, ValueError):
        limit = 30
    clean_options = {'limit': limit}
    if options.get('value_item'):
        clean_options['value_item'] = str(options['value_item'])[:60]

    clean = {'source': source, 'chart': chart, 'measure': measure, 'group_by': group_by,
             'filters': clean_filters, 'cities': [str(c)[:60] for c in cities], 'options': clean_options}
    if src.get('study'):
        for key in ('study',) + (('instrument',) if source == 'instrument_responses' else ()):
            if not spec.get(key):
                _err(f'{source} needs "{key}".')
            clean[key] = str(spec[key])
    return clean


def _dynamic_dim(source, dim):
    prefix = {'field_evidence': 'obs:', 'instrument_responses': 'item:'}.get(source)
    return bool(prefix and dim.startswith(prefix) and re.fullmatch(r'[a-z0-9_-]{1,60}', dim[len(prefix):]))


# --- execution -------------------------------------------------------------------

def resolve_cities(spec: dict, default_city) -> list:
    slugs = spec.get('cities') or []
    if not slugs:
        return [default_city]
    cities = list(City.objects.filter(slug__in=slugs))
    if len(cities) != len(set(slugs)):
        raise ValidationError({'spec': 'Unknown city in "cities".'})
    return cities


def run(spec: dict, *, city, study_access=None, public=False) -> dict:
    """Execute a validated spec. `study_access(study_id) -> Study` must be
    given for study sources (it enforces the caller's study role). `public`
    applies the publication rules for study data."""
    cities = resolve_cities(spec, city)
    source = spec['source']
    if source == 'heritage_items':
        return _items(spec, cities)
    if source == 'routes':
        return _routes(spec, cities)
    if source == 'relations':
        return _relations(spec, cities)
    if study_access is None:
        raise ValidationError({'spec': 'Study data is not available here.'})
    study = study_access(spec['study'])
    if source == 'field_evidence':
        return _evidence(spec, study, public=public)
    return _responses(spec, study, public=public)


def _rows_result(spec, dims, rows, *, total=None, note=None):
    """rows: list of (labels tuple, value)."""
    measure = spec['measure']
    if measure == 'share':
        base = total if total is not None else sum(v for _, v in rows) or 1
        rows = [(labels, round(100 * v / base, 1)) for labels, v in rows]
    limit = spec['options']['limit']
    if spec['chart'] not in ('line', 'timeline', 'stacked_bar'):
        rows = sorted(rows, key=lambda r: -r[1])
    else:
        rows = sorted(rows, key=lambda r: tuple(_sort_key(x) for x in r[0]))
    truncated = len(rows) > limit and spec['chart'] not in ('line', 'timeline')
    rows = rows if not truncated else rows[:limit]
    result = {
        'kind': 'rows',
        'dims': [{'key': d, 'label': _dim_label(spec['source'], d)} for d in dims],
        'measure': measure,
        'rows': [list(labels) + [value] for labels, value in rows],
        'truncated': truncated,
    }
    if note:
        result['notes'] = [note]
    return result


class _Label(str):
    """A display label that remembers the value it came from, so time
    buckets sort chronologically ("s. XVIII" before "s. XIX")."""

    def __new__(cls, text, order):
        obj = super().__new__(cls, text)
        obj.order = order
        return obj


def _sort_key(value):
    if getattr(value, 'order', None) is not None:
        return (0, value.order, '')
    if isinstance(value, (int, float)):
        return (0, value, '')
    match = re.match(r'^-?\d+', str(value or ''))
    return (0, int(match.group()), str(value)) if match else (1, 0, str(value))


def _dim_label(source, dim):
    known = SOURCES[source]['dims'].get(dim)
    if known:
        return known.label
    return dim.split(':', 1)[-1]


def _items_qs(spec, cities):
    qs = HeritageItem.objects.filter(status='published', city__in=cities)
    f = spec['filters']
    if f.get('heritage_type'):
        qs = qs.filter(heritage_type__slug__in=f['heritage_type'])
    if f.get('heritage_category'):
        qs = qs.filter(heritage_category__slug__in=f['heritage_category'])
    if f.get('parish'):
        qs = qs.filter(parish__name__in=f['parish'])
    if f.get('historical_period'):
        qs = qs.filter(historical_period__in=f['historical_period'])
    if f.get('tag'):
        qs = qs.filter(tags__slug__in=f['tag'])
    if 'year_from' in f:
        qs = qs.filter(Q(date_end__gte=f['year_from']) | Q(date_end__isnull=True, date_start__gte=f['year_from']))
    if 'year_to' in f:
        qs = qs.filter(date_start__lte=f['year_to'])
    return qs.distinct()


_ITEM_FIELDS = {
    'city': ('city__name', None),
    'heritage_type': ('heritage_type__name', None),
    'heritage_category': ('heritage_category__name', None),
    'parish': ('parish__name', None),
    'historical_period': ('historical_period', None),
    'tag': ('tags__name', None),
}


def _item_annotations(qs, dims):
    fields = []
    for dim in dims:
        if dim in _ITEM_FIELDS:
            fields.append(_ITEM_FIELDS[dim][0])
        elif dim in ('decade', 'century'):
            # Bucketed from the year in Python (BCE centuries don't follow
            # the CE arithmetic): group by year here, merge buckets later.
            qs = qs.filter(date_start__isnull=False)
            fields.append('date_start')
        elif dim == 'year_added':
            qs = qs.annotate(_year_added=ExtractYear('created_at'))
            fields.append('_year_added')
    return qs, fields


def century_of(year):
    """1797 → 18, 1900 → 19, -100 (100 BC) → -1, -101 → -2."""
    return (year - 1) // 100 + 1 if year > 0 else -((-year - 1) // 100 + 1)


def _label(dim, value):
    if value is None or value == '':
        return 'Sin dato'
    if dim == 'century':
        century = century_of(value)
        return _Label(f's. {_roman(century)}' if century > 0 else f'{_roman(-century)} a. C.', century)
    if dim == 'decade':
        decade = value // 10 * 10
        return _Label(f'{decade}s', decade)
    if dim == 'historical_period':
        return dict(HeritageItem.HISTORICAL_PERIOD_CHOICES).get(value, value)
    if dim == 'is_official':
        return 'Sí' if value else 'No'
    return value


def _roman(n):
    n = int(n)
    out = ''
    for value, numeral in ((1000, 'M'), (900, 'CM'), (500, 'D'), (400, 'CD'), (100, 'C'), (90, 'XC'),
                           (50, 'L'), (40, 'XL'), (10, 'X'), (9, 'IX'), (5, 'V'), (4, 'IV'), (1, 'I')):
        while n >= value:
            out += numeral
            n -= value
    return out


def _items(spec, cities):
    qs = _items_qs(spec, cities)
    chart = spec['chart']
    if chart in ('map_points', 'heatmap'):
        return _points(qs)
    if chart == 'terms':
        return _terms(qs, spec['options']['limit'])
    dims = spec['group_by']
    if chart == 'table' and not dims:
        return {'kind': 'rows', 'dims': [], 'measure': spec['measure'], 'rows': [[qs.count()]], 'truncated': False}
    grouped, fields = _item_annotations(qs, dims)
    raw = grouped.values(*fields).annotate(n=Count('id', distinct=True)).order_by()
    merged: dict = {}
    for r in raw:  # several years fall in one decade/century bucket
        labels = tuple(_label(d, r[f]) for d, f in zip(dims, fields))
        merged[labels] = merged.get(labels, 0) + r['n']
    rows = list(merged.items())
    total = qs.count()
    if spec['measure'] == 'per_1000':
        populations = {p.name: p.population for p in Parish.objects.filter(city__in=cities)}
        rows = [(labels, round(1000 * v / populations[labels[0]], 2))
                for labels, v in rows if populations.get(labels[0])]
        note = 'Solo parroquias con población registrada.'
        result = _rows_result(spec, dims, rows, note=note)
    else:
        result = _rows_result(spec, dims, rows, total=total)
    if chart == 'choropleth':
        return _regions(cities, result)
    return result


def _points(qs):
    points = []
    for item in qs.select_related('heritage_category').only('id', 'title', 'location', 'heritage_category__name')[
            :MAX_POINTS]:
        if item.location is None:
            continue
        points.append({'id': str(item.id), 'title': item.title, 'lat': round(item.location.y, 6),
                       'lng': round(item.location.x, 6),
                       'category': item.heritage_category.name if item.heritage_category_id else None})
    return {'kind': 'points', 'points': points, 'truncated': len(points) >= MAX_POINTS}


def _regions(cities, rows_result):
    values = {row[0]: row[-1] for row in rows_result['rows']}
    features = []
    for parish in Parish.objects.filter(city__in=cities).exclude(boundary__isnull=True):
        geometry = parish.boundary.simplify(0.0005, preserve_topology=True)
        features.append({
            'type': 'Feature',
            'geometry': json.loads(geometry.geojson),
            'properties': {'name': parish.name, 'value': values.get(parish.name, 0),
                           'population': parish.population},
        })
    return {'kind': 'regions', 'measure': rows_result['measure'], 'regions':
            {'type': 'FeatureCollection', 'features': features},
            'rows': rows_result['rows'], 'notes': rows_result.get('notes', [])}


_STOP = frozenset("""
a al algo algunas algunos ante antes aquel aquella aquellas aquellos aqui así aun aunque bajo bien cada casi
como con contra cual cuales cuando de del desde donde dos durante e el ella ellas ellos en entre era eran es esa
esas ese eso esos esta estaba estado estas este esto estos fue fueron ha había han hasta hay la las le les lo
los mas más me mi muy no nos o otra otras otro otros para pero poco por porque que quien se sea ser si sí sin
sobre son su sus tal también tan tanto te tiene tienen todo todos tras tu un una unas uno unos y ya
the of and to in is was for on with as by at from that this are be or an it its which were has have been
els les del dels amb per una uns unes què com però més són seva seu seus
""".split())
_WORD = re.compile(r"[a-záéíóúüñàèòïç]{4,}", re.IGNORECASE)


def _terms(qs, limit):
    counter: Counter = Counter()
    for title, description in qs.values_list('title', 'description')[:2000]:
        text = re.sub(r'<[^>]+>', ' ', f'{title} {description}').lower()
        counter.update(w for w in _WORD.findall(text) if w not in _STOP)
    return {'kind': 'rows', 'dims': [{'key': 'term', 'label': 'Término'}], 'measure': 'count',
            'rows': [[term, n] for term, n in counter.most_common(limit)], 'truncated': False}


def _routes(spec, cities):
    qs = HeritageRoute.objects.filter(status='published', city__in=cities)
    f = spec['filters']
    if f.get('difficulty'):
        qs = qs.filter(difficulty__in=f['difficulty'])
    if f.get('theme'):
        qs = qs.filter(Q(theme__in=f['theme']) | Q(theme_category__slug__in=f['theme']))
    dims = spec['group_by']
    if not dims:
        return {'kind': 'rows', 'dims': [], 'measure': spec['measure'], 'rows': [[qs.count()]], 'truncated': False}
    fields = [{'city': 'city__name', 'difficulty': 'difficulty', 'theme': 'theme', 'is_official': 'is_official'}[d]
              for d in dims]
    raw = qs.values(*fields).annotate(n=Count('id', distinct=True)).order_by()
    difficulty = dict(HeritageRoute.DIFFICULTY_CHOICES)
    rows = []
    for r in raw:
        labels = []
        for d, field in zip(dims, fields):
            value = r[field]
            labels.append(difficulty.get(value, value) if d == 'difficulty' else _label(d, value))
        rows.append((tuple(labels), r['n']))
    return _rows_result(spec, dims, rows, total=qs.count())


def _relations(spec, cities):
    items = _items_qs(spec, cities)
    ids = set(items.values_list('id', flat=True)[:MAX_NODES])
    relations = HeritageRelation.objects.filter(from_item_id__in=ids, to_item_id__in=ids)
    if spec['filters'].get('relation_type'):
        relations = relations.filter(relation_type__in=spec['filters']['relation_type'])
    edges = [{'source': str(a), 'target': str(b), 'type': t}
             for a, b, t in relations.values_list('from_item_id', 'to_item_id', 'relation_type')]
    linked = {e['source'] for e in edges} | {e['target'] for e in edges}
    nodes = [{'id': str(i.id), 'title': i.title,
              'category': i.heritage_category.name if i.heritage_category_id else None,
              'degree': sum(1 for e in edges if str(i.id) in (e['source'], e['target']))}
             for i in items.filter(id__in=linked).select_related('heritage_category')]
    if spec['chart'] == 'table':
        types = dict(HeritageRelation.RELATION_TYPE_CHOICES)
        counts = Counter(types.get(e['type'], e['type']) for e in edges)
        return {'kind': 'rows', 'dims': [{'key': 'relation_type', 'label': 'Tipo de relación'}], 'measure': 'count',
                'rows': [[k, v] for k, v in counts.most_common()], 'truncated': False}
    return {'kind': 'network', 'nodes': nodes, 'edges': edges, 'truncated': len(ids) >= MAX_NODES}


# --- study sources ------------------------------------------------------------------

def _conditions_by_pseudonym(study):
    from apps.research.analysis import condition_map
    return condition_map(study)


def _suppress(result, public):
    """Publication rule for study aggregates: drop cells under MIN_PUBLIC_CELL
    participants' worth of rows (counts), and never expose raw counts that
    small through shares or means either."""
    if not public:
        return result
    kept = [row for row in result['rows'] if row[-1] is not None and result.get('_n', {}).get(
        tuple(row[:-1]), row[-1]) >= MIN_PUBLIC_CELL]
    dropped = len(result['rows']) - len(kept)
    result['rows'] = kept
    if dropped:
        result.setdefault('notes', []).append(
            f'{dropped} grupo(s) con menos de {MIN_PUBLIC_CELL} casos ocultos para proteger a los participantes.')
    return result


def _evidence(spec, study, *, public):
    from apps.research.consent import included_pseudonyms
    from apps.research.models import FieldEvidence

    qs = FieldEvidence.objects.filter(campaign__study=study, review_status=FieldEvidence.REVIEW_ACCEPTED,
                                      pseudonym__in=included_pseudonyms(study))
    f = spec['filters']
    if f.get('campaign'):
        qs = qs.filter(campaign_id__in=[c for c in f['campaign'] if _is_uuid(c)])
    chart = spec['chart']
    if chart in ('map_points', 'heatmap'):
        if public:
            raise ValidationError({'spec': 'Published study maps must aggregate by parish (choropleth).'})
        # Team view: coordinates rounded to ~100 m.
        points = [{'id': str(e.id), 'lat': round(e.location.y, 3), 'lng': round(e.location.x, 3),
                   'title': e.campaign.title}
                  for e in qs.exclude(location__isnull=True).select_related('campaign')[:MAX_POINTS]]
        return {'kind': 'points', 'points': points, 'truncated': len(points) >= MAX_POINTS}

    dims = spec['group_by']
    conditions = _conditions_by_pseudonym(study) if 'condition' in dims else {}
    parishes = None
    if 'parish' in dims or f.get('parish'):
        cities = list(study.cities.all())
        parishes = [(p.name, p.boundary) for p in Parish.objects.filter(city__in=cities)
                    .exclude(boundary__isnull=True)]
    counts: Counter = Counter()
    people: dict = {}
    for evidence in qs.select_related('campaign')[:20000]:
        parish = None
        if parishes is not None and evidence.location is not None:
            parish = next((name for name, boundary in parishes if boundary.contains(evidence.location)), None)
        if f.get('parish') and parish not in f['parish']:
            continue
        labels = []
        for dim in dims:
            if dim == 'campaign':
                labels.append(evidence.campaign.title)
            elif dim == 'parish':
                labels.append(parish or 'Sin parroquia')
            elif dim == 'week':
                year, week, _ = evidence.created_at.isocalendar()
                labels.append(f'{year}-S{week:02d}')
            elif dim == 'condition':
                labels.append(conditions.get(evidence.pseudonym, 'Sin condición'))
            else:
                value = (evidence.observations or {}).get(dim[4:])
                labels.append(_label(dim, 'Sí' if value is True else 'No' if value is False else value))
        key = tuple(labels)
        counts[key] += 1
        people.setdefault(key, set()).add(evidence.pseudonym)
    if spec['measure'] == 'participants':
        rows = [(k, len(v)) for k, v in people.items()]
    else:
        rows = list(counts.items())
    result = _rows_result(spec, dims, rows, total=sum(counts.values()))
    result['_n'] = {k: len(v) for k, v in people.items()}
    result = _suppress(result, public)
    result.pop('_n', None)
    if chart == 'choropleth':
        return _regions(list(study.cities.all()), result)
    return result


def _responses(spec, study, *, public):
    from apps.research.consent import included_pseudonyms
    from apps.research.models import Instrument

    instrument = Instrument.objects.filter(study=study, pk=spec['instrument'] if _is_uuid(spec['instrument'])
                                           else None).first()
    if instrument is None:
        raise ValidationError({'spec': 'Unknown instrument for this study.'})
    items = {i.code: i for i in instrument.items.all()}
    dims = spec['group_by']
    for dim in dims:
        if dim.startswith('item:') and dim[5:] not in items:
            raise ValidationError({'spec': f'Unknown item "{dim[5:]}".'})
    value_item = spec['options'].get('value_item')
    if spec['measure'] == 'mean':
        item = items.get(value_item)
        if item is None or item.item_type not in ('likert', 'number'):
            raise ValidationError({'spec': 'mean needs a Likert or number item.'})
    conditions = _conditions_by_pseudonym(study) if 'condition' in dims or spec['filters'].get('condition') else {}
    included = included_pseudonyms(study)
    groups: dict = {}
    for response in instrument.responses.filter(pseudonym__in=included):
        condition = conditions.get(response.pseudonym, 'Sin condición')
        if spec['filters'].get('condition') and condition not in spec['filters']['condition']:
            continue
        answers = response.answers or {}
        label_sets = [[]]
        for dim in dims:
            if dim == 'condition':
                values = [condition]
            else:
                item = items[dim[5:]]
                raw = answers.get(item.code)
                values = raw if isinstance(raw, list) else [raw]
                labels = {str(o.get('value')): o.get('label') for o in item.options or [] if isinstance(o, dict)}
                values = [labels.get(str(v), v) if v not in (None, '') else 'Sin respuesta' for v in values]
            label_sets = [prev + [v] for prev in label_sets for v in values]
        for labels in label_sets:
            groups.setdefault(tuple(str(x) for x in labels), []).append(answers.get(value_item)
                                                                         if value_item else 1)
    if spec['measure'] == 'mean':
        rows = []
        for key, values in groups.items():
            numbers = [float(v) for v in values if isinstance(v, (int, float)) or _is_number(v)]
            rows.append((key, round(sum(numbers) / len(numbers), 2) if numbers else None))
        rows = [r for r in rows if r[1] is not None]
    else:
        rows = [(k, len(v)) for k, v in groups.items()]
    result = _rows_result(spec, dims, rows, total=sum(len(v) for v in groups.values()))
    result['_n'] = {k: len(v) for k, v in groups.items()}
    result = _suppress(result, public)
    result.pop('_n', None)
    return result


def _is_uuid(value):
    return bool(re.fullmatch(r'[0-9a-fA-F-]{32,36}', str(value or '')))


def _is_number(value):
    try:
        float(value)
        return True
    except (TypeError, ValueError):
        return False
