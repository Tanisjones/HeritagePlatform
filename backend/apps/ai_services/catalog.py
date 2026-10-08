"""Grounding: what the assistants know about a city's heritage.

GLM-5.3 has a 1M-token context, so a compact list of the city's published
items fits in the prompt (Fase 2, step 1 of D3); tools fetch detail on demand.
Only PUBLISHED items are ever exposed to the model.
"""

from __future__ import annotations

from apps.heritage.models import HeritageItem
from apps.routes.models import HeritageRoute

MAX_CATALOG_ITEMS = 300


def published_items(city):
    return (HeritageItem.objects.filter(city=city, status='published')
            .select_related('heritage_type', 'heritage_category', 'parish'))


def compact_line(item) -> str:
    bits = [str(item.id), item.title]
    if item.heritage_type_id:
        bits.append(item.heritage_type.name)
    if item.heritage_category_id:
        bits.append(item.heritage_category.name)
    if item.historical_period:
        bits.append(item.historical_period)
    if item.date_start is not None:
        bits.append(str(item.date_start) + (f'–{item.date_end}' if item.date_end else ''))
    if item.parish_id:
        bits.append(item.parish.name)
    return ' | '.join(bits)


def compact_catalog(city) -> str:
    items = published_items(city).order_by('title')[:MAX_CATALOG_ITEMS]
    return '\n'.join(compact_line(i) for i in items)


def item_detail(item, max_chars: int = 3000) -> dict:
    return {
        'id': str(item.id), 'title': item.title, 'description': (item.description or '')[:max_chars],
        'type': getattr(item.heritage_type, 'name', ''), 'category': getattr(item.heritage_category, 'name', ''),
        'period': item.historical_period, 'date_start': item.date_start, 'date_end': item.date_end,
        'parish': getattr(item.parish, 'name', ''), 'address': item.address,
    }


def search_items(city, query: str, limit: int = 8) -> list[dict]:
    from django.db.models import Q
    words = [w for w in (query or '').split() if len(w) > 2][:6]
    qs = published_items(city)
    if words:
        cond = Q()
        for w in words:
            cond |= Q(title__icontains=w) | Q(description__icontains=w) | Q(tags__name__icontains=w)
        qs = qs.filter(cond).distinct()
    return [{'id': str(i.id), 'title': i.title, 'summary': (i.description or '')[:240]} for i in qs[:limit]]


def published_routes(city, limit: int = 20) -> list[dict]:
    routes = HeritageRoute.objects.filter(city=city, status='published').order_by('title')[:limit]
    return [{'id': str(r.id), 'title': r.title, 'summary': (r.description or '')[:200]} for r in routes]
