/**
 * "Pregúntale al patrimonio" (V3 Fase 3) — the contract of
 * POST /api/v1/ai/chat/ask-heritage/ (backend/apps/ai_services/
 * assistant_views.py AskHeritageChatView + heritage_chat.py).
 *
 * Request: { messages: AskWireMessage[], language }. Response: an SSE stream
 * of `delta {text}`, `status {text: tool}`, `citations {items}`, `error
 * {detail, code}`, `done {input_tokens, output_tokens}`. The model writes
 * `[[item:<uuid>]]` markers inline; `citations` lists the ones the server
 * verified as PUBLISHED items of the city.
 */

export interface AskWireMessage {
  role: 'user' | 'assistant'
  content: string
}

/** A server-verified cited item. */
export interface AskCitation {
  id: string
  title: string
}

export interface AskChatMessage {
  id: string
  role: 'user' | 'assistant'
  /** Raw text as streamed (markers included — the model sees its own markers again). */
  content: string
  /** Tool names reported by `status` events, in order. */
  statuses: string[]
  /** The verified citations; null until the `citations` event arrives. */
  citations: AskCitation[] | null
  /** i18n key of a typed failure. */
  errorKey: string | null
  pending: boolean
  interrupted: boolean
}
