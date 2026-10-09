/**
 * Server-sent events over fetch() — for the AI unit-designer chat.
 *
 * EventSource can't POST a body nor send the Authorization / X-City headers,
 * so the stream is read from `fetch().body` with a reader and parsed here.
 * The parser is a small pure state machine (exported for tests): text arrives
 * in arbitrary chunks, so a block can be split across reads and one read can
 * carry several blocks.
 *
 * The server sends SSE comment lines (`: ping`) every ~15 s while the model
 * works, so proxies don't close an idle connection; they are ignored here.
 *
 * Wire format (text/event-stream):
 *
 *   event: delta
 *   data: {"text": "Hola"}
 *   <blank line>
 *
 * Only `event:` and `data:` fields matter here; `id:`/`retry:` and comment
 * lines (`: …`) are ignored. Multiple `data:` lines join with "\n".
 */
import { apiBaseUrl, buildApiHeaders, notifySessionExpired } from './api'

export interface SSEMessage {
  event: string
  /** JSON-decoded `data` (the raw string when it isn't JSON). */
  data: unknown
}

export interface SSEParser {
  /** Feed the next decoded chunk; complete events are emitted synchronously. */
  push: (chunk: string) => void
  /** End of stream: emit a last block that had no trailing blank line. */
  flush: () => void
}

function decodeData(raw: string): unknown {
  try {
    return JSON.parse(raw)
  } catch {
    return raw
  }
}

export function createSSEParser(onEvent: (message: SSEMessage) => void): SSEParser {
  let buffer = ''
  let eventName = ''
  let dataLines: string[] = []

  const dispatch = () => {
    if (dataLines.length || eventName) {
      onEvent({ event: eventName || 'message', data: decodeData(dataLines.join('\n')) })
    }
    eventName = ''
    dataLines = []
  }

  const handleLine = (line: string) => {
    if (line === '') return dispatch()
    if (line.startsWith(':')) return // comment / keep-alive
    const colon = line.indexOf(':')
    const field = colon === -1 ? line : line.slice(0, colon)
    let value = colon === -1 ? '' : line.slice(colon + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'event') eventName = value
    else if (field === 'data') dataLines.push(value)
  }

  return {
    push(chunk: string) {
      buffer += chunk
      // Lines end with \n, \r\n or \r; keep the last (possibly partial) line.
      // A trailing \r could be the first half of a \r\n split across reads, so
      // it stays buffered until the next chunk shows what follows it.
      let start = 0
      for (let i = 0; i < buffer.length; i++) {
        const ch = buffer[i]
        if (ch === '\n' || ch === '\r') {
          if (ch === '\r' && i === buffer.length - 1) break
          handleLine(buffer.slice(start, i))
          if (ch === '\r' && buffer[i + 1] === '\n') i++
          start = i + 1
        }
      }
      buffer = buffer.slice(start)
    },
    flush() {
      if (buffer) {
        handleLine(buffer.replace(/\r$/, ''))
        buffer = ''
      }
      dispatch()
    },
  }
}

export const STREAM_ACCEPT = 'text/event-stream, application/json'

/** An HTTP failure before the stream started, axios-shaped so useAiError works. */
export interface StreamHttpError {
  response: { status: number; data: unknown }
}

export interface StreamOptions {
  /** Path under the API base, e.g. `/ai/chat/unit-designer/`. */
  path: string
  body: unknown
  /** Explicit city (sent as `?city=`, which the API ranks above X-City). */
  citySlug?: string | null
  signal?: AbortSignal
  onEvent: (message: SSEMessage) => void
  /** Injected for tests. */
  fetchImpl?: typeof fetch
}

/**
 * POST and stream the response's events to `onEvent`. Resolves when the
 * stream ends; rejects with a StreamHttpError for a non-2xx answer, with the
 * fetch error on a network failure, and with an AbortError when `signal`
 * aborts (callers treat that as "stopped by the user", not a failure).
 */
export async function streamSSE(options: StreamOptions): Promise<void> {
  const fetchFn = options.fetchImpl ?? fetch
  const headers: Record<string, string> = {
    ...buildApiHeaders(),
    'Content-Type': 'application/json',
    // The stream itself is text/event-stream; errors raised before it starts
    // (403/429/400/503) come back as JSON {detail, code}. Both must be
    // acceptable or DRF's content negotiation answers 406.
    Accept: STREAM_ACCEPT,
  }
  const query = options.citySlug ? `?city=${encodeURIComponent(options.citySlug)}` : ''
  const response = await fetchFn(`${apiBaseUrl()}${options.path}${query}`, {
    method: 'POST',
    headers,
    body: JSON.stringify(options.body),
    signal: options.signal,
  })

  if (!response.ok) {
    let data: unknown = null
    try {
      data = await response.json()
    } catch {
      /* non-JSON error page (proxy) */
    }
    if (response.status === 401 && headers.Authorization) notifySessionExpired(true)
    const error: StreamHttpError = { response: { status: response.status, data } }
    throw error
  }

  const parser = createSSEParser(options.onEvent)
  const body = response.body
  if (!body) {
    // No streaming support: the whole body at once.
    parser.push(await response.text())
    parser.flush()
    return
  }
  const reader = body.getReader()
  const decoder = new TextDecoder()
  try {
    for (;;) {
      const { value, done } = await reader.read()
      // Nothing is delivered after "Detener", even what was already buffered.
      if (options.signal?.aborted) {
        void reader.cancel().catch(() => {})
        throw new DOMException('The stream was aborted.', 'AbortError')
      }
      if (done) break
      if (value) parser.push(decoder.decode(value, { stream: true }))
    }
    parser.push(decoder.decode())
    parser.flush()
  } finally {
    try {
      reader.releaseLock()
    } catch {
      /* already released */
    }
  }
}

/** True for the rejection an aborted fetch/read produces. */
export function isAbortError(err: unknown): boolean {
  const e = err as { name?: string; code?: string } | null
  return e?.name === 'AbortError' || e?.code === 'ERR_CANCELED'
}
