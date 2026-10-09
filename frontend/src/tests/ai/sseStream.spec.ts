import { describe, it, expect, vi, beforeEach } from 'vitest'
import { createSSEParser, streamSSE, isAbortError, STREAM_ACCEPT, type SSEMessage } from '@/services/aiStream'
import { resolveAiError, resolveAiStreamError } from '@/composables/useAiError'

const backing = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (key: string) => backing.get(key) ?? null,
  setItem: (key: string, value: string) => void backing.set(key, String(value)),
  removeItem: (key: string) => void backing.delete(key),
  clear: () => backing.clear(),
})

function collect() {
  const events: SSEMessage[] = []
  const parser = createSSEParser((m) => events.push(m))
  return { events, parser }
}

describe('createSSEParser', () => {
  it('reassembles an event split across reads (mid-field and mid-CRLF)', () => {
    const { events, parser } = collect()
    parser.push('event: del')
    parser.push('ta\r')
    parser.push('\ndata: {"text": "Ho')
    expect(events).toEqual([])
    parser.push('la"}\r\n')
    expect(events).toEqual([])
    parser.push('\r\n')
    expect(events).toEqual([{ event: 'delta', data: { text: 'Hola' } }])
  })

  it('emits several events carried by one read, in order', () => {
    const { events, parser } = collect()
    parser.push(
      'event: status\ndata: {"text":"search_heritage"}\n\n' +
        'event: delta\ndata: {"text":"A"}\n\n' +
        ': keep-alive comment\n\n' +
        'event: delta\ndata: {"text":"B"}\n\nevent: do',
    )
    expect(events.map((e) => e.event)).toEqual(['status', 'delta', 'delta'])
    parser.push('ne\ndata: {"input_tokens": 3, "output_tokens": 4}\n\n')
    expect(events[3]).toEqual({ event: 'done', data: { input_tokens: 3, output_tokens: 4 } })
  })

  it('parses an error event into the typed {detail, code} payload', () => {
    const { events, parser } = collect()
    parser.push('event: error\ndata: {"detail": "Too many", "code": "ai_rate_limited"}\n\n')
    expect(events).toEqual([{ event: 'error', data: { detail: 'Too many', code: 'ai_rate_limited' } }])
    // …and that payload resolves through the same table as HTTP errors.
    expect(resolveAiStreamError(events[0]!.data)).toEqual({ key: 'ai.rateLimited', unavailable: false })
    expect(resolveAiStreamError({ code: 'ai_unavailable' })).toEqual({ key: 'ai.unavailable', unavailable: true })
    expect(resolveAiStreamError({ code: 'ai_timeout' }).key).toBe('ai.errors.timeout')
    expect(resolveAiStreamError(null).key).toBe('ai.genericError')
  })

  it('joins multi-line data, keeps non-JSON data raw and flushes a final unterminated block', () => {
    const { events, parser } = collect()
    parser.push('data: line one\ndata: line two\n\n')
    parser.push('event: done\ndata: {}')
    expect(events).toEqual([{ event: 'message', data: 'line one\nline two' }])
    parser.flush()
    expect(events[1]).toEqual({ event: 'done', data: {} })
  })
})

/** A fetch Response whose body yields the given chunks, one per read. */
function streamingResponse(chunks: string[], signal?: AbortSignal): Response {
  const encoder = new TextEncoder()
  let i = 0
  const body = new ReadableStream<Uint8Array>({
    pull(controller) {
      if (signal?.aborted) {
        controller.error(new DOMException('Aborted', 'AbortError'))
        return
      }
      if (i < chunks.length) controller.enqueue(encoder.encode(chunks[i++]!))
      else controller.close()
    },
  })
  return new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } })
}

describe('streamSSE', () => {
  beforeEach(() => {
    backing.clear()
    backing.set('token', 'jwt-1')
    backing.set('hp_city', 'riobamba')
  })

  it('POSTs with the JWT, X-City and ?city=, and streams every event', async () => {
    const fetchImpl = vi.fn(async () => streamingResponse(['event: delta\ndata: {"text":"Ho', 'la"}\n\nevent: done\ndata: {}\n\n']))
    const events: SSEMessage[] = []
    await streamSSE({
      path: '/ai/chat/unit-designer/',
      body: { messages: [{ role: 'user', content: 'hola' }] },
      citySlug: 'tarragona',
      onEvent: (m) => events.push(m),
      fetchImpl: fetchImpl as unknown as typeof fetch,
    })
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toMatch(/\/ai\/chat\/unit-designer\/\?city=tarragona$/)
    expect(init.method).toBe('POST')
    const headers = init.headers as Record<string, string>
    expect(headers.Authorization).toBe('Bearer jwt-1')
    expect(headers['X-City']).toBe('riobamba')
    // text/event-stream alone was answered 406 by DRF; JSON errors must be acceptable too.
    expect(headers.Accept).toBe('text/event-stream, application/json')
    expect(STREAM_ACCEPT).toContain('application/json')
    expect(JSON.parse(String(init.body))).toEqual({ messages: [{ role: 'user', content: 'hola' }] })
    expect(events).toEqual([
      { event: 'delta', data: { text: 'Hola' } },
      { event: 'done', data: {} },
    ])
  })

  it('rejects a non-2xx answer with an axios-shaped error (typed body kept)', async () => {
    const fetchImpl = vi.fn(async () =>
      new Response(JSON.stringify({ detail: 'off', code: 'ai_unavailable' }), { status: 503 }),
    )
    await expect(
      streamSSE({ path: '/x/', body: {}, onEvent: () => {}, fetchImpl: fetchImpl as unknown as typeof fetch }),
    ).rejects.toEqual({ response: { status: 503, data: { detail: 'off', code: 'ai_unavailable' } } })
  })

  it('ignores the server keep-alive comments (": ping") between events', async () => {
    const fetchImpl = vi.fn(async () =>
      streamingResponse([': ping\n\n', 'event: delta\ndata: {"text":"A"}\n\n: ping\n', '\n: ping\n\nevent: done\ndata: {}\n\n']),
    )
    const events: SSEMessage[] = []
    await streamSSE({ path: '/x/', body: {}, onEvent: (m) => events.push(m), fetchImpl: fetchImpl as unknown as typeof fetch })
    expect(events).toEqual([
      { event: 'delta', data: { text: 'A' } },
      { event: 'done', data: {} },
    ])
  })

  it.each([
    [429, 'ai_stream_busy', 'ai.errors.streamBusy'],
    [429, 'ai_capacity', 'ai.errors.capacity'],
    [403, undefined, 'ai.errors.forbidden'],
    [400, undefined, 'ai.errors.badRequest'],
  ])('a %i JSON body before the stream (%s) maps to %s', async (status, code, key) => {
    const fetchImpl = vi.fn(async () => new Response(JSON.stringify({ detail: 'x', ...(code ? { code } : {}) }), { status }))
    const err = await streamSSE({ path: '/x/', body: {}, onEvent: () => {}, fetchImpl: fetchImpl as unknown as typeof fetch }).catch((e) => e)
    expect(resolveAiError(err).key).toBe(key)
  })

  it('a 401 on an authenticated stream forgets the session', async () => {
    const fetchImpl = vi.fn(async () => new Response('{}', { status: 401 }))
    await expect(
      streamSSE({ path: '/x/', body: {}, onEvent: () => {}, fetchImpl: fetchImpl as unknown as typeof fetch }),
    ).rejects.toMatchObject({ response: { status: 401 } })
    expect(backing.get('token')).toBeUndefined()
  })

  it('aborting mid-stream rejects with an AbortError after the events already read', async () => {
    const controller = new AbortController()
    const events: SSEMessage[] = []
    const fetchImpl = vi.fn(async () => streamingResponse(['event: delta\ndata: {"text":"A"}\n\n', 'event: delta\ndata: {"text":"B"}\n\n'], controller.signal))
    const run = streamSSE({
      path: '/x/',
      body: {},
      signal: controller.signal,
      onEvent: (m) => {
        events.push(m)
        controller.abort()
      },
      fetchImpl: fetchImpl as unknown as typeof fetch,
    })
    const err = await run.catch((e) => e)
    expect(isAbortError(err)).toBe(true)
    expect(events).toEqual([{ event: 'delta', data: { text: 'A' } }])
  })
})
