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
import uuid
from collections import Counter
from dataclasses import dataclass
from typing import Any

from django.core.cache import cache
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
    if not isinstance(source, str) or source not in SOURCES:
        _err(f'Unknown source. Use one of: {", ".join(SOURCES)}.')
    src = SOURCES[source]
    chart = spec.get('chart') or ('network' if source == 'relations' else 'bar')
    if not isinstance(chart, str) or chart not in src['charts']:
        _err(f'Chart "{chart}" is not available for {source}.')
    measure = spec.get('measure') or 'count'
    if not isinstance(measure, str) or measure not in src['measures']:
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
    if measure == 'mean' and not options.get('value_item'):
        _err('mean needs options.value_item (a numeric or Likert item code).')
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
            # Canonical form: visibility lookups compare the stored string.
            try:
                clean[key] = str(uuid.UUID(str(spec[key])))
            except ValueError:
                _err(f'"{key}" must be a valid id.')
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


def run(spec: dict, *, city, study_access=None, public=False, participants=None) -> dict:
    """Execute a validated spec. `study_access(study_id) -> Study` must be
    given for study sources (it enforces the caller's study role). `public`
    applies the publication rules for study data. `participants` narrows a
    study source to these pseudonyms (e.g. those whose consent allows AI)."""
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
        return _evidence(spec, study, public=public, participants=participants)
    return _responses(spec, study, public=public, participants=participants)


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
    'city': 'city__name',
    'heritage_type': 'heritage_type__name',
    'heritage_category': 'heritage_category__name',
    'parish': 'parish_id',  # by id: two cities can have a "Centro"
    'historical_period': 'historical_period',
    'tag': 'tags__name',
}


def _item_annotations(qs, dims):
    fields = []
    for dim in dims:
        if dim in _ITEM_FIELDS:
            fields.append(_ITEM_FIELDS[dim])
        elif dim in ('decade', 'century'):
            # Bucketed from the year in Python (BCE centuries don't follow
            # the CE arithmetic): group by year here, merge buckets later.
            qs = qs.filter(date_start__isnull=False)
            fields.append('date_start')
        elif dim == 'year_added':
            qs = qs.annotate(_year_added=ExtractYear('created_at'))
            fields.append('_year_added')
    return qs, fields


class _ParishLabel(str):
    """A parish's display name that keeps its id (per-inhabitant rates and
    maps join on the id, never on the name)."""

    def __new__(cls, text, pid):
        obj = super().__new__(cls, text)
        obj.pid = pid
        return obj


def _parish_labels(cities):
    parishes = list(Parish.objects.filter(city__in=cities).select_related('city'))
    several = len({p.city_id for p in parishes}) > 1
    return {p.pk: _ParishLabel(f'{p.name} ({p.city.name})' if several else p.name, p.pk) for p in parishes}


def century_of(year):
    """1797 → 18, 1900 → 19, -100 (100 BC) → -1, -101 → -2. There is no
    year 0: it is read as 1 BC (I a. C.)."""
    if year == 0:
        year = -1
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
    parish_labels = _parish_labels(cities) if 'parish' in dims else {}
    merged: dict = {}
    for r in raw:  # several years fall in one decade/century bucket
        labels = tuple(
            (parish_labels.get(r[f], 'Sin dato') if d == 'parish' else _label(d, r[f])) for d, f in zip(dims, fields))
        merged[labels] = merged.get(labels, 0) + r['n']
    rows = list(merged.items())
    total = qs.count()
    note = None
    if spec['measure'] == 'per_1000':
        populations = {p.pk: p.population for p in Parish.objects.filter(city__in=cities)}
        rows = [(labels, round(1000 * v / populations[labels[0].pid], 2))
                for labels, v in rows if getattr(labels[0], 'pid', None) and populations.get(labels[0].pid)]
        note = 'Solo parroquias con población registrada.'
    if chart == 'choropleth':
        return _regions(cities, spec, rows, total=total, note=note)
    if note:
        return _rows_result(spec, dims, rows, note=note)
    return _rows_result(spec, dims, rows, total=total)


def _points(qs):
    points = []
    for item in qs.select_related('heritage_category', 'city').only(
            'id', 'title', 'location', 'heritage_category__name', 'city__slug')[:MAX_POINTS]:
        if item.location is None:
            continue
        points.append({'id': str(item.id), 'title': item.title, 'lat': round(item.location.y, 6),
                       'lng': round(item.location.x, 6), 'city': item.city.slug,
                       'category': item.heritage_category.name if item.heritage_category_id else None})
    return {'kind': 'points', 'points': points, 'truncated': len(points) >= MAX_POINTS}


def _parish_geometry(parish):
    """Simplified GeoJSON of a parish boundary, cached (it rarely changes)."""
    key = f'inquiry:parish-geo:{parish.pk}'
    geometry = cache.get(key)
    if geometry is None:
        geometry = json.loads(parish.boundary.simplify(0.0005, preserve_topology=True).geojson)
        cache.set(key, geometry, 3600)
    return geometry


def _regions(cities, spec, rows, *, total=None, note=None, hidden=frozenset()):
    """Parish map from the FULL rows (not the table's top-N). `hidden`
    parish ids are suppressed study cells: shown as hidden, not as 0."""
    values = {labels[0].pid: v for labels, v in rows if getattr(labels[0], 'pid', None)}
    if spec['measure'] == 'share':
        base = total if total is not None else sum(values.values()) or 1
        values = {k: round(100 * v / base, 1) for k, v in values.items()}
    features = []
    for parish in Parish.objects.filter(city__in=cities).exclude(boundary__isnull=True):
        is_hidden = parish.pk in hidden
        features.append({
            'type': 'Feature',
            'geometry': _parish_geometry(parish),
            'properties': {'name': parish.name, 'value': None if is_hidden else values.get(parish.pk, 0),
                           'hidden': is_hidden, 'population': parish.population},
        })
    table = _rows_result(spec, ['parish'], rows, total=total, note=note)
    return {'kind': 'regions', 'measure': spec['measure'], 'regions':
            {'type': 'FeatureCollection', 'features': features},
            'rows': table['rows'], 'notes': table.get('notes', [])}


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
             for a, b, t in relations.values_list('from_item_id', 'to_item_id', 'relation_type')[:MAX_NODES * 10]]
    degree: Counter = Counter()
    for edge in edges:
        degree[edge['source']] += 1
        degree[edge['target']] += 1
    nodes = [{'id': str(i.id), 'title': i.title, 'city': i.city.slug,
              'category': i.heritage_category.name if i.heritage_category_id else None,
              'degree': degree[str(i.id)]}
             for i in items.filter(id__in=list(degree)).select_related('heritage_category', 'city')]
    if spec['chart'] == 'table':
        types = dict(HeritageRelation.RELATION_TYPE_CHOICES)
        counts = Counter(types.get(e['type'], e['type']) for e in edges)
        return {'kind': 'rows', 'dims': [{'key': 'relation_type', 'label': 'Tipo de relación'}], 'measure': 'count',
                'rows': [[k, v] for k, v in counts.most_common()], 'truncated': False}
    return {'kind': 'network', 'nodes': nodes, 'edges': edges, 'truncated': len(ids) >= MAX_NODES}


# --- study sources ------------------------------------------------------------------
#
# Publication rules (public=True): cells with fewer than MIN_PUBLIC_CELL
# distinct participants are hidden, plus COMPLEMENTARY cells so a hidden
# one can't be recomputed from the visible ones and the total (in every
# row/column of the table, the smallest visible cell is hidden too when only
# one would be); shares are over the published cells only; no total, no
# "n hidden" count; a mean's n is the people who actually gave a number.

PUBLIC_STUDY_NOTE = (f'Por privacidad no se muestran los grupos con menos de {MIN_PUBLIC_CELL} participantes, '
                     'ni los necesarios para deducirlos.')
CHOICE_ITEM_TYPES = ('likert', 'single_choice', 'multiple_choice')
CHOICE_FIELD_TYPES = ('single_choice', 'multiple_choice', 'boolean')


def _conditions_by_pseudonym(study):
    from apps.research.analysis import condition_map
    return condition_map(study)


class _Cells:
    def __init__(self):
        self.data: dict = {}

    def add(self, key, pseudonym, value=None):
        cell = self.data.setdefault(key, {'count': 0, 'people': set(), 'valued': set(), 'sum': 0.0, 'values': 0})
        cell['count'] += 1
        cell['people'].add(pseudonym)
        if value is not None:
            cell['valued'].add(pseudonym)
            cell['sum'] += value
            cell['values'] += 1


def complementary_hidden(keys, size, minimum=MIN_PUBLIC_CELL):
    """Primary (< minimum) plus complementary suppression over every axis."""
    keys = list(keys)
    hidden = {k for k in keys if size(k) < minimum}
    ndims = len(keys[0]) if keys else 0
    changed = True
    while changed:
        changed = False
        for axis in range(ndims):
            lines: dict = {}
            for k in keys:
                lines.setdefault(k[:axis] + k[axis + 1:], []).append(k)
            for members in lines.values():
                shown = sorted((k for k in members if k not in hidden), key=size)
                if len(members) - len(shown) == 1 and shown:
                    hidden.add(shown[0])
                    changed = True
    return hidden


def _study_result(spec, dims, cells: _Cells, *, public, study_cities=None):
    measure = spec['measure']
    data = cells.data

    def size(key):
        cell = data[key]
        return len(cell['valued']) if measure == 'mean' else len(cell['people'])

    if public and not dims:
        raise ValidationError({'spec': 'A published study chart must group the data (no totals).'})
    hidden = complementary_hidden(data, size) if public else set()
    kept = [k for k in data if k not in hidden]

    def value(key):
        cell = data[key]
        if measure == 'participants':
            return len(cell['people'])
        if measure == 'mean':
            return round(cell['sum'] / cell['values'], 2) if cell['values'] else None
        return cell['count']

    rows = [(k, value(k)) for k in kept if value(k) is not None]
    total = sum(data[k]['count'] for k in kept) if public else sum(c['count'] for c in data.values())
    note = PUBLIC_STUDY_NOTE if public else None
    if spec['chart'] == 'choropleth':
        hidden_ids = {k[0].pid for k in hidden if getattr(k[0], 'pid', None)}
        return _regions(study_cities, spec, rows, total=total, note=note, hidden=hidden_ids)
    return _rows_result(spec, dims, rows, total=total, note=note)


def _choice_label(value):
    if value is True:
        return 'Sí'
    if value is False:
        return 'No'
    if value in (None, ''):
        return 'Sin respuesta'
    return str(value)[:120]


def _evidence(spec, study, *, public, participants=None):
    from django.db.models import OuterRef, Subquery

    from apps.research.consent import included_pseudonyms
    from apps.research.models import FieldEvidence

    included = included_pseudonyms(study) if participants is None else participants
    qs = FieldEvidence.objects.filter(campaign__study=study, review_status=FieldEvidence.REVIEW_ACCEPTED,
                                      pseudonym__in=included)
    f = spec['filters']
    campaigns = list(study.campaigns.all())
    if f.get('campaign'):
        wanted = {c for c in f['campaign'] if _is_uuid(c)}
        campaigns = [c for c in campaigns if str(c.pk) in wanted]
        qs = qs.filter(campaign__in=campaigns)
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
    # Only closed-answer observation fields can be dimensions: an open text
    # answer as a chart label would publish what a participant wrote.
    field_types = {}
    for campaign in campaigns:
        for field in campaign.observation_form or []:
            if isinstance(field, dict) and field.get('code'):
                field_types.setdefault(field['code'], field.get('type'))
    for dim in dims:
        if dim.startswith('obs:') and field_types.get(dim[4:]) not in CHOICE_FIELD_TYPES:
            raise ValidationError({'spec': f'"{dim[4:]}" is not a choice field of these campaigns.'})
    conditions = _conditions_by_pseudonym(study) if 'condition' in dims else {}
    study_cities = list(study.cities.all())
    parish_labels = {}
    if 'parish' in dims or f.get('parish'):
        parish_labels = _parish_labels(study_cities)
        qs = qs.annotate(_parish=Subquery(
            Parish.objects.filter(city__in=study_cities, boundary__contains=OuterRef('location')).values('pk')[:1]))
    cells = _Cells()
    for evidence in qs.select_related('campaign')[:20000]:
        parish = parish_labels.get(getattr(evidence, '_parish', None))
        if f.get('parish') and (parish is None or str(parish).split(' (')[0] not in f['parish']):
            continue
        label_sets = [[]]
        for dim in dims:
            if dim == 'campaign':
                values = [evidence.campaign.title]
            elif dim == 'parish':
                values = [parish or 'Sin parroquia']
            elif dim == 'week':
                year, week, _ = evidence.created_at.isocalendar()
                values = [f'{year}-S{week:02d}']
            elif dim == 'condition':
                values = [conditions.get(evidence.pseudonym, 'Sin condición')]
            else:
                raw = (evidence.observations or {}).get(dim[4:])
                values = [_choice_label(v) for v in (raw if isinstance(raw, list) else [raw])] or ['Sin respuesta']
            label_sets = [prev + [v] for prev in label_sets for v in values]
        for labels in label_sets:
            cells.add(tuple(labels), evidence.pseudonym)
    if spec['measure'] == 'mean':
        raise ValidationError({'spec': 'mean is not available for field evidence.'})
    return _study_result(spec, dims, cells, public=public, study_cities=study_cities)


def _responses(spec, study, *, public, participants=None):
    from apps.research.consent import included_pseudonyms
    from apps.research.models import Instrument

    instrument = Instrument.objects.filter(study=study, pk=spec['instrument']).first()
    if instrument is None:
        raise ValidationError({'spec': 'Unknown instrument for this study.'})
    items = {i.code: i for i in instrument.items.all()}
    dims = spec['group_by']
    for dim in dims:
        if dim.startswith('item:'):
            item = items.get(dim[5:])
            if item is None or item.item_type not in CHOICE_ITEM_TYPES:
                # Open text/number answers are never labels.
                raise ValidationError({'spec': f'"{dim[5:]}" is not a choice or Likert item of this instrument.'})
    value_item = spec['options'].get('value_item')
    if spec['measure'] == 'mean':
        item = items.get(value_item)
        if item is None or item.item_type not in ('likert', 'number'):
            raise ValidationError({'spec': 'mean needs a Likert or number item.'})
    conditions = _conditions_by_pseudonym(study) if 'condition' in dims or spec['filters'].get('condition') else {}
    included = included_pseudonyms(study) if participants is None else participants
    cells = _Cells()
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
                labels = {str(o.get('value')): o.get('label') for o in item.options or [] if isinstance(o, dict)}
                values = [str(labels.get(str(v)) or v)[:120] if v not in (None, '') else 'Sin respuesta'
                          for v in (raw if isinstance(raw, list) else [raw])] or ['Sin respuesta']
            label_sets = [prev + [v] for prev in label_sets for v in values]
        number = None
        if spec['measure'] == 'mean':
            raw = answers.get(value_item)
            number = float(raw) if _is_number(raw) and not isinstance(raw, bool) else None
        for labels in label_sets:
            cells.add(tuple(labels), response.pseudonym, number)
    return _study_result(spec, dims, cells, public=public)


def _is_uuid(value):
    try:
        uuid.UUID(str(value))
        return True
    except (TypeError, ValueError):
        return False


def _is_number(value):
    try:
        float(value)
        return True
    except (TypeError, ValueError):
        return False
