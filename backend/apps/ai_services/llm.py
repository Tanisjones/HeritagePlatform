"""
Conversational LLM access for the V3 Fase 2 assistants: messages, tools
(function calling), images and token streaming — on any OpenAI-compatible
Chat Completions endpoint (Z.ai GLM by default; local Ollama via
AI_BASE_URL=http://ollama:11434/v1 works too).

The single-shot JSON assists (assist_views.py) keep using the provider
abstraction; this module is what needs a conversation.
"""

from __future__ import annotations

import base64
import io
import json
import time
from dataclasses import dataclass, field
from typing import Any, Iterator

import httpx

from .ai_config import AIConfig
from .availability import (
    AIBlocked,
    AIOutputTruncated,
    AIProviderError,
    AIServiceUnavailable,
    AIStreamCancelled,
    AITimeout,
    provider_http_error,
)
from .providers.base import TokenUsage, sum_usage

_BLOCKED = frozenset({'content_filter', 'sensitive'})


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class Completion:
    content: str = ''
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str | None = None
    usage: TokenUsage | None = None


def require_conversational(config: AIConfig) -> None:
    if config.provider != 'openai_compatible':
        raise AIServiceUnavailable(
            'This assistant needs an OpenAI-compatible provider (AI_PROVIDER=openai_compatible).'
        )
    if not config.api_key and 'ollama' not in config.base_url:
        raise AIServiceUnavailable(f'AI provider API key not configured (set {config.api_key_env}).')


def image_part(image_bytes: bytes, max_side: int = 1024) -> dict[str, Any]:
    """An image as an OpenAI-style content part, downscaled to bound tokens."""
    from PIL import Image, ImageOps

    image = ImageOps.exif_transpose(Image.open(io.BytesIO(image_bytes)))
    image.thumbnail((max_side, max_side))
    if image.mode not in ('RGB', 'L'):
        image = image.convert('RGB')
    buf = io.BytesIO()
    image.save(buf, format='JPEG', quality=85)
    data = base64.b64encode(buf.getvalue()).decode()
    return {'type': 'image_url', 'image_url': {'url': f'data:image/jpeg;base64,{data}'}}


class LLMClient:
    def __init__(self, config: AIConfig) -> None:
        require_conversational(config)
        self.config = config

    def _body(self, messages, tools, stream, json_mode):
        config = self.config
        body: dict[str, Any] = {
            'model': config.model, 'messages': messages, 'temperature': config.temperature,
            'max_tokens': config.max_output_tokens, 'stream': stream,
        }
        if tools:
            body['tools'] = tools
            body['tool_choice'] = 'auto'
        if json_mode:
            body['response_format'] = {'type': 'json_object'}
        if config.reasoning_effort:
            body['reasoning_effort'] = config.reasoning_effort
        if stream:
            body['stream_options'] = {'include_usage': True}
        return body

    def _headers(self):
        headers = {'Content-Type': 'application/json'}
        if self.config.api_key:
            headers['Authorization'] = f'Bearer {self.config.api_key}'
        return headers

    def _url(self):
        return f"{self.config.base_url.rstrip('/')}/chat/completions"

    def complete(self, messages, *, tools=None, json_mode=False, deadline=None) -> Completion:
        deadline = deadline or time.monotonic() + self.config.request_timeout_seconds
        try:
            resp = httpx.post(self._url(), headers=self._headers(),
                              json=self._body(messages, tools, False, json_mode),
                              timeout=httpx.Timeout(max(1.0, deadline - time.monotonic())))
        except httpx.TimeoutException as exc:
            raise AITimeout() from exc
        except httpx.RequestError as exc:
            raise AIServiceUnavailable(f'AI provider request failed: {exc}') from exc
        if resp.status_code >= 400:
            raise provider_http_error(resp.status_code)
        try:
            data = resp.json()
        except ValueError as exc:
            raise AIProviderError('AI provider returned non-JSON response.') from exc
        if not isinstance(data, dict) or data.get('error') or not isinstance(data.get('choices'), list) \
                or not data['choices']:
            # Some providers answer HTTP 200 with an error object.
            raise AIProviderError('AI provider returned an error.', usage=_usage(data))
        usage = _usage(data)
        choice = data['choices'][0] if isinstance(data['choices'][0], dict) else {}
        reason = choice.get('finish_reason')
        if reason == 'length':
            raise AIOutputTruncated(usage=usage)
        if reason in _BLOCKED:
            raise AIBlocked(usage=usage)
        message = choice.get('message') or {}
        return Completion(
            content=(message.get('content') or '').strip(),
            tool_calls=[_tool_call(tc) for tc in message.get('tool_calls') or []],
            finish_reason=reason, usage=usage,
        )

    def stream(self, messages, *, tools=None, deadline=None, cancel=None) -> Iterator[dict[str, Any]]:
        """Yield {'type': 'delta', 'text'} as tokens arrive, then exactly one
        {'type': 'end', 'completion': Completion} (tool calls assembled).
        `cancel` (threading.Event): stop reading and raise AIStreamCancelled
        with an estimate of the tokens spent so far."""
        deadline = deadline or time.monotonic() + self.config.request_timeout_seconds
        content, finish, usage = [], None, None
        calls: dict[int, dict[str, Any]] = {}
        sent_chars = len(json.dumps(messages, ensure_ascii=False, default=str))
        try:
            with httpx.stream('POST', self._url(), headers=self._headers(),
                              json=self._body(messages, tools, True, False),
                              timeout=httpx.Timeout(max(1.0, deadline - time.monotonic()))) as resp:
                if resp.status_code >= 400:
                    raise provider_http_error(resp.status_code)
                if 'text/event-stream' not in (resp.headers.get('content-type') or 'text/event-stream'):
                    # A 200 that isn't a stream is an error body (JSON or HTML).
                    raise AIProviderError('AI provider did not stream.')
                for line in resp.iter_lines():
                    if cancel is not None and cancel.is_set():
                        # ~4 chars per token: bill what was sent and received.
                        raise AIStreamCancelled(usage=TokenUsage(
                            input_tokens=sent_chars // 4, output_tokens=len(''.join(content)) // 4 + 1,
                            total_tokens=sent_chars // 4 + len(''.join(content)) // 4 + 1))
                    if not line or not line.startswith('data:'):
                        continue
                    payload = line[5:].strip()
                    if payload == '[DONE]':
                        break
                    try:
                        chunk = json.loads(payload)
                    except ValueError:
                        continue
                    usage = _usage(chunk) or usage
                    for choice in chunk.get('choices') or []:
                        delta = choice.get('delta') or {}
                        if delta.get('content'):
                            content.append(delta['content'])
                            yield {'type': 'delta', 'text': delta['content']}
                        for tc in delta.get('tool_calls') or []:
                            slot = calls.setdefault(tc.get('index', 0), {'id': '', 'name': '', 'arguments': ''})
                            slot['id'] = tc.get('id') or slot['id']
                            fn = tc.get('function') or {}
                            slot['name'] = fn.get('name') or slot['name']
                            slot['arguments'] += fn.get('arguments') or ''
                        finish = choice.get('finish_reason') or finish
                    if time.monotonic() > deadline:
                        raise AITimeout()
        except httpx.TimeoutException as exc:
            raise AITimeout() from exc
        except httpx.RequestError as exc:
            raise AIServiceUnavailable(f'AI provider request failed: {exc}') from exc
        if finish == 'length':
            raise AIOutputTruncated(usage=usage)
        if finish in _BLOCKED:
            raise AIBlocked(usage=usage)
        tool_calls = [
            # Some providers omit ids; the tool reply must still reference one.
            _tool_call({'id': c['id'] or f'call_{i}', 'function': {'name': c['name'], 'arguments': c['arguments']}})
            for i, c in sorted(calls.items())
        ]
        yield {'type': 'end', 'completion': Completion(''.join(content).strip(), tool_calls, finish, usage)}


def _tool_call(raw: dict[str, Any]) -> ToolCall:
    fn = raw.get('function') or {}
    arguments = fn.get('arguments') or '{}'
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments or '{}')
        except ValueError:
            arguments = {'_invalid_json': arguments}
    if not isinstance(arguments, dict):
        arguments = {'_invalid_json': str(arguments)[:200]}
    return ToolCall(id=raw.get('id') or 'call_0', name=fn.get('name') or '', arguments=arguments)


def _usage(data: Any) -> TokenUsage | None:
    usage = data.get('usage') if isinstance(data, dict) else None
    if not isinstance(usage, dict):
        return None
    return TokenUsage(
        input_tokens=usage.get('prompt_tokens'), output_tokens=usage.get('completion_tokens'),
        total_tokens=usage.get('total_tokens'),
    )


__all__ = ['LLMClient', 'Completion', 'ToolCall', 'image_part', 'require_conversational', 'sum_usage']
