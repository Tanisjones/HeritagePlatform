import { computed, getCurrentScope, onScopeDispose, ref, watch, type Ref } from 'vue'
import { askHeritageService } from '@/services/askHeritage'
import { useAuthStore } from '@/stores/auth'
import { askStorageKey } from '@/utils/askStorage'
import { answerPlainText } from '@/utils/askCitations'
import { isAbortError, type SSEMessage } from '@/services/aiStream'
import { resolveAiError, resolveAiStreamError } from '@/composables/useAiError'
import { useAIAvailability } from '@/services/aiAvailability'
import type { AskChatMessage, AskCitation, AskWireMessage } from '@/types/askHeritage'

/**
 * "Pregúntale al patrimonio" conversation (V3 Fase 3), a small state machine:
 *
 *   idle ──send──▶ streaming ──(done | error | stop | unmount)──▶ idle
 *
 * `delta` appends to the assistant turn, `status` records the tool in use,
 * `citations` attaches the server-verified cited items (only these become
 * links), `error` marks the turn failed (typed via useAiError).
 *
 * One stream at a time (the server refuses a second with `ai_stream_busy`).
 * Leaving the page aborts the stream in flight and keeps that turn as
 * interrupted. The conversation lives in sessionStorage per signed-in user
 * AND city (the guide grounds on that city's items); the auth store purges
 * it on logout (utils/askStorage.ts), an expiry keeps it for the same user.
 */

export interface AskDeps {
  chat: typeof askHeritageService.chat
  storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'> | null
  userKey: Ref<string | null>
  signOutReason: Ref<'logout' | 'expired' | null>
}

export type AskPhase = 'idle' | 'streaming'

/** What screen readers hear (aria-live): announced once per change, never per token. */
export interface AskAnnouncement {
  key?: string
  text?: string
}

const MAX_MESSAGES = 20
export const ASK_MAX_MESSAGE_CHARS = 2000
const MAX_TOTAL_CHARS = 24000

export function askStatusKey(tool: string): string {
  return ['search_heritage', 'get_heritage', 'list_routes', 'max_rounds'].includes(tool)
    ? `ask.status.${tool}`
    : 'ask.status.working'
}

/** The `messages[]` the API takes: bounded, empty/failed turns dropped, starting with the user. */
export function buildAskHistory(messages: AskChatMessage[]): AskWireMessage[] {
  const wire: AskWireMessage[] = []
  for (const m of messages) {
    const content = m.content.trim()
    if (!content) continue
    wire.push({ role: m.role, content: content.slice(0, 6000) })
  }
  let bounded = wire.slice(-MAX_MESSAGES)
  const total = (list: AskWireMessage[]) => list.reduce((n, m) => n + m.content.length, 0)
  while (bounded.length > 1 && total(bounded) > MAX_TOTAL_CHARS) bounded = bounded.slice(1)
  while (bounded.length > 1 && bounded[0]?.role === 'assistant') bounded = bounded.slice(1)
  return bounded
}

let seq = 0
const newId = () => `a${Date.now().toString(36)}${(seq++).toString(36)}`

function defaultStorage(): AskDeps['storage'] {
  try {
    return typeof sessionStorage !== 'undefined' ? sessionStorage : null
  } catch {
    return null
  }
}

function authSession(): Pick<AskDeps, 'userKey' | 'signOutReason'> {
  try {
    const auth = useAuthStore()
    return {
      userKey: computed(() => (auth.user?.id !== undefined && auth.user?.id !== null ? String(auth.user.id) : null)),
      signOutReason: computed(() => auth.signOutReason),
    }
  } catch {
    return { userKey: ref(null), signOutReason: ref(null) }
  }
}

interface Persisted {
  v: 1
  messages: AskChatMessage[]
}

function sanitizeCitations(value: unknown): AskCitation[] {
  if (!Array.isArray(value)) return []
  return value
    .filter((c): c is { id: unknown; title: unknown } => !!c && typeof c === 'object' && 'id' in c)
    .map((c) => ({ id: String(c.id), title: typeof c.title === 'string' ? c.title : String(c.id) }))
}

export function useAskHeritage(citySlug: Ref<string | null>, language: Ref<string>, deps: Partial<AskDeps> = {}) {
  const chat = deps.chat ?? askHeritageService.chat
  const storage = deps.storage === undefined ? defaultStorage() : deps.storage
  const session = deps.userKey ? { userKey: deps.userKey, signOutReason: deps.signOutReason ?? ref(null) } : authSession()
  const { markUnavailable } = useAIAvailability()

  const messages = ref<AskChatMessage[]>([])
  const phase = ref<AskPhase>('idle')
  const announcement = ref<AskAnnouncement>({})
  const sessionExpired = ref(false)
  let owner: string | null = session.userKey.value
  let controller: AbortController | null = null
  let currentTurn: AskChatMessage | null = null

  const storageKey = () => (owner ? askStorageKey(owner, citySlug.value) : null)

  function load() {
    messages.value = []
    const key = storageKey()
    if (!storage || !key) return
    try {
      const raw = storage.getItem(key)
      if (!raw) return
      const data = JSON.parse(raw) as Persisted
      if (data?.v !== 1 || !Array.isArray(data.messages)) return
      messages.value = data.messages.map((m) => (m.pending ? { ...m, pending: false, interrupted: true } : m))
    } catch {
      /* corrupt or blocked storage: start fresh */
    }
  }

  function persist() {
    const key = storageKey()
    if (!storage || !key) return
    try {
      if (!messages.value.length) storage.removeItem(key)
      else storage.setItem(key, JSON.stringify({ v: 1, messages: messages.value } satisfies Persisted))
    } catch {
      /* quota / private mode */
    }
  }

  load()
  watch(citySlug, () => {
    stop()
    load()
  })
  watch(messages, persist, { deep: true })

  watch(session.userKey, (next) => {
    if (next === owner) {
      if (next) sessionExpired.value = false
      return
    }
    stop()
    if (next === null) {
      if (session.signOutReason.value === 'logout') {
        owner = null
        messages.value = []
        announcement.value = {}
      } else {
        sessionExpired.value = true
      }
      return
    }
    owner = next
    sessionExpired.value = false
    load()
  })

  if (getCurrentScope()) {
    onScopeDispose(() => {
      if (controller && currentTurn) {
        currentTurn.pending = false
        currentTurn.interrupted = true
        persist()
      }
      controller?.abort()
    })
  }

  const streaming = computed(() => phase.value === 'streaming')
  const lastAssistant = computed(() => [...messages.value].reverse().find((m) => m.role === 'assistant') ?? null)
  const liveStatus = computed(() => {
    const m = lastAssistant.value
    return m?.pending && m.statuses.length ? m.statuses[m.statuses.length - 1]! : null
  })

  async function send(text: string): Promise<void> {
    const content = text.trim().slice(0, ASK_MAX_MESSAGE_CHARS)
    if (!content || phase.value !== 'idle' || sessionExpired.value) return
    messages.value.push({
      id: newId(), role: 'user', content, statuses: [], citations: null, errorKey: null, pending: false, interrupted: false,
    })
    const history = buildAskHistory(messages.value)
    messages.value.push({
      id: newId(), role: 'assistant', content: '', statuses: [], citations: null, errorKey: null, pending: true, interrupted: false,
    })
    const turn = messages.value[messages.value.length - 1]!
    currentTurn = turn
    phase.value = 'streaming'
    announcement.value = { key: 'ask.thinking' }
    controller = new AbortController()
    let finished = false

    const onEvent = (message: SSEMessage) => {
      const data = (message.data ?? {}) as Record<string, unknown>
      switch (message.event) {
        case 'delta':
          turn.content += typeof data.text === 'string' ? data.text : ''
          break
        case 'status': {
          const tool = typeof data.text === 'string' ? data.text : ''
          turn.statuses.push(tool)
          announcement.value = { key: askStatusKey(tool) }
          break
        }
        case 'citations':
          turn.citations = sanitizeCitations(data.items)
          break
        case 'error': {
          const { key, unavailable } = resolveAiStreamError(data)
          turn.errorKey = key
          if (unavailable) markUnavailable()
          finished = true
          break
        }
        case 'done':
          finished = true
          break
      }
    }

    try {
      await chat({ messages: history, language: language.value || 'es' }, {
        citySlug: citySlug.value,
        signal: controller.signal,
        onEvent,
      })
      if (!finished && !turn.errorKey) turn.errorKey = 'ask.errors.incomplete'
    } catch (err) {
      const status = (err as { response?: { status?: number } } | null)?.response?.status
      if (isAbortError(err)) turn.interrupted = true
      else if (status === 401) {
        turn.errorKey = 'ask.errors.sessionExpired'
        sessionExpired.value = true
      } else {
        const { key, unavailable } = resolveAiError(err)
        turn.errorKey = key
        if (unavailable) markUnavailable()
      }
    } finally {
      turn.pending = false
      // A stream that ended without `citations` verified nothing: no links.
      if (turn.citations === null) turn.citations = []
      controller = null
      currentTurn = null
      phase.value = 'idle'
      announcement.value = turn.errorKey
        ? { key: turn.errorKey }
        : turn.interrupted
          ? { key: 'ask.stopped' }
          : { key: 'ask.answerReady', text: answerPlainText(turn.content, turn.citations) }
    }
  }

  function stop() {
    controller?.abort()
  }

  async function retry(): Promise<void> {
    if (phase.value !== 'idle' || sessionExpired.value) return
    const last = messages.value[messages.value.length - 1]
    if (!last || last.role !== 'assistant' || (!last.errorKey && !last.interrupted)) return
    messages.value.pop()
    const user = messages.value.pop()
    if (user?.role === 'user') await send(user.content)
  }

  function reset() {
    stop()
    messages.value = []
    announcement.value = {}
  }

  return { messages, phase, streaming, liveStatus, announcement, sessionExpired, send, stop, retry, reset }
}
