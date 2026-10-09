"""
"Pregúntale al patrimonio" (V3 Fase 3): a conversational guide for visitors
and students, grounded only on the city's PUBLISHED items. The model cites
items with [[item:ID]] markers; the server verifies every cited id against
the published catalogue and sends the verified list as a `citations` event,
so the client never links to something the model made up.
"""

from __future__ import annotations

import json
import re
import time
from typing import Iterator

from . import catalog
from .assist_views import _render_prompt
from .designer import _is_uuid, _run_tool
from .llm import LLMClient

MAX_TOOL_ROUNDS = 4
CITATION_RE = re.compile(r'\[\[item:([0-9a-fA-F-]{36})\]\]')

TOOLS = [
    {'type': 'function', 'function': {
        'name': 'search_heritage',
        'description': "Search the city's published heritage items by words (title, description, keywords).",
        'parameters': {'type': 'object', 'properties': {'query': {'type': 'string'}}, 'required': ['query']},
    }},
    {'type': 'function', 'function': {
        'name': 'get_heritage',
        'description': 'Full detail of one published heritage item by id.',
        'parameters': {'type': 'object', 'properties': {'id': {'type': 'string'}}, 'required': ['id']},
    }},
    {'type': 'function', 'function': {
        'name': 'list_routes',
        'description': "The city's published heritage routes.",
        'parameters': {'type': 'object', 'properties': {}},
    }},
]


def verified_citations(text: str, city) -> list[dict]:
    ids = list(dict.fromkeys(m.lower() for m in CITATION_RE.findall(text or '') if _is_uuid(m)))
    if not ids:
        return []
    found = {str(i.id): i.title for i in catalog.published_items(city).filter(pk__in=ids)}
    return [{'id': i, 'title': found[i]} for i in ids if i in found]


def run(config, *, city, language, history, call, user_id=None, cancel=None) -> Iterator[dict]:
    system = _render_prompt(config.prompts['ask_heritage'], variables={
        'city': city.name, 'country': city.country_name, 'language': language,
        'catalog': catalog.compact_catalog(city),
    })
    messages = [{'role': 'system', 'content': system}, *history]
    client = LLMClient(config)
    deadline = time.monotonic() + config.request_timeout_seconds
    from .budget import enforce_budget
    answer = []
    for round_index in range(MAX_TOOL_ROUNDS):
        if round_index:
            enforce_budget(user_id=user_id, config=config)
        completion = None
        for event in client.stream(messages, tools=TOOLS, deadline=deadline, cancel=cancel):
            if event['type'] == 'delta':
                answer.append(event['text'])
                yield event
            else:
                completion = event['completion']
        call.add(completion.usage)
        if not completion.tool_calls:
            break
        messages.append({'role': 'assistant', 'content': completion.content or '', 'tool_calls': [
            {'id': tc.id, 'type': 'function',
             'function': {'name': tc.name, 'arguments': json.dumps(tc.arguments, ensure_ascii=False)}}
            for tc in completion.tool_calls
        ]})
        for tc in completion.tool_calls:
            yield {'type': 'status', 'text': tc.name}
            result = _run_tool(tc.name, tc.arguments, city) if tc.name in {t['function']['name'] for t in TOOLS} \
                else {'error': f'unknown tool {tc.name}'}
            messages.append({'role': 'tool', 'tool_call_id': tc.id,
                             'content': json.dumps(result, ensure_ascii=False, default=str)[:12000]})
    else:
        yield {'type': 'status', 'text': 'max_rounds'}
    yield {'type': 'citations', 'items': verified_citations(''.join(answer), city)}
