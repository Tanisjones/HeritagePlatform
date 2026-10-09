/**
 * V3 Fase 3 — "Pregúntale al patrimonio" client. The answer streams over
 * services/aiStream.ts (fetch + SSE parser: Accept negotiation, `: ping`
 * keep-alives, abort). The city travels as `?city=` (ranked above X-City by
 * the API): the guide is grounded on that city's published items only.
 */
import { streamSSE, type SSEMessage } from './aiStream'
import type { AskWireMessage } from '@/types/askHeritage'

export interface AskChatOptions {
  citySlug?: string | null
  signal?: AbortSignal
  onEvent: (message: SSEMessage) => void
}

export const askHeritageService = {
  /** POST /ai/chat/ask-heritage/ → text/event-stream. */
  chat: (payload: { messages: AskWireMessage[]; language: string }, options: AskChatOptions) =>
    streamSSE({
      path: '/ai/chat/ask-heritage/',
      body: payload,
      citySlug: options.citySlug,
      signal: options.signal,
      onEvent: options.onEvent,
    }),
}
