import { beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick, ref, type Ref } from 'vue'
import { createPinia, setActivePinia } from 'pinia'
import type { SSEMessage } from '@/services/aiStream'

// Node's experimental localStorage shadows happy-dom's: use an in-memory one.
const backing = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (key: string) => backing.get(key) ?? null,
  setItem: (key: string, value: string) => void backing.set(key, String(value)),
  removeItem: (key: string) => void backing.delete(key),
  clear: () => backing.clear(),
})

const markUnavailable = vi.fn()
vi.mock('@/services/aiAvailability', () => ({
  useAIAvailability: () => ({ markUnavailable }),
}))

import { buildAskHistory, useAskHeritage, type AskDeps } from '@/composables/useAskHeritage'
import { ASK_STORAGE_PREFIX, askStorageKey, clearAskConversations } from '@/utils/askStorage'
import { useAuthStore } from '@/stores/auth'

const A = '3fa85f64-5717-4562-b3fc-2c963f66afa6'

function memoryStorage() {
  const map = new Map<string, string>()
  return {
    map,
    getItem: (k: string) => map.get(k) ?? null,
    setItem: (k: string, v: string) => void map.set(k, v),
    removeItem: (k: string) => void map.delete(k),
    key: (i: number) => [...map.keys()][i] ?? null,
    get length() {
      return map.size
    },
  }
}

type Chat = AskDeps['chat']

function setup(chat: Chat, opts: { storage?: ReturnType<typeof memoryStorage>; userKey?: Ref<string | null> } = {}) {
  const scope = effectScope()
  const storage = opts.storage ?? memoryStorage()
  const userKey = opts.userKey ?? ref<string | null>('7')
  const signOutReason = ref<'logout' | 'expired' | null>(null)
  const city = ref<string | null>('riobamba')
  const ask = scope.run(() => useAskHeritage(city, ref('es'), { chat, storage, userKey, signOutReason }))!
  return { ask, scope, storage, userKey, signOutReason, city }
}

describe('useAskHeritage', () => {
  beforeEach(() => markUnavailable.mockClear())

  it('streams deltas, attaches verified citations and announces once at the end', async () => {
    const chat = vi.fn<Chat>(async (_p, { onEvent }) => {
      const events: SSEMessage[] = [
        { event: 'status', data: { text: 'search_heritage' } },
        { event: 'delta', data: { text: 'La catedral ' } },
        { event: 'delta', data: { text: `[[item:${A}]].` } },
        { event: 'citations', data: { items: [{ id: A, title: 'Catedral' }] } },
        { event: 'done', data: { input_tokens: 1, output_tokens: 2 } },
      ]
      for (const e of events) onEvent(e)
    })
    const { ask } = setup(chat)
    await ask.send('¿Qué hay?')
    const [payload, options] = chat.mock.calls[0]!
    expect(payload).toEqual({ messages: [{ role: 'user', content: '¿Qué hay?' }], language: 'es' })
    expect(options.citySlug).toBe('riobamba')
    const turn = ask.messages.value[1]!
    expect(turn.content).toBe(`La catedral [[item:${A}]].`)
    expect(turn.citations).toEqual([{ id: A, title: 'Catedral' }])
    expect(turn.statuses).toEqual(['search_heritage'])
    expect(turn.pending).toBe(false)
    expect(ask.announcement.value).toEqual({ key: 'ask.answerReady', text: 'La catedral Catedral.' })
  })

  it('a stream without citations links nothing', async () => {
    const { ask } = setup(async (_p, { onEvent }) => {
      onEvent({ event: 'delta', data: { text: `X [[item:${A}]]` } })
      onEvent({ event: 'done', data: {} })
    })
    await ask.send('Hola')
    expect(ask.messages.value[1]!.citations).toEqual([])
  })

  it('one request at a time; stop() aborts and keeps the partial turn as interrupted', async () => {
    let signal: AbortSignal | undefined
    const chat = vi.fn<Chat>((_p, { onEvent, signal: s }) => {
      signal = s
      onEvent({ event: 'delta', data: { text: 'Parcial' } })
      return new Promise<void>((_resolve, reject) => {
        s?.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')))
      })
    })
    const { ask } = setup(chat)
    const running = ask.send('Uno')
    await nextTick()
    expect(ask.streaming.value).toBe(true)
    await ask.send('Dos') // ignored while streaming
    expect(chat).toHaveBeenCalledTimes(1)
    ask.stop()
    await running
    expect(signal?.aborted).toBe(true)
    const turn = ask.messages.value[1]!
    expect(turn).toMatchObject({ content: 'Parcial', interrupted: true, pending: false, errorKey: null })
    expect(ask.announcement.value).toEqual({ key: 'ask.stopped' })
    expect(ask.messages.value).toHaveLength(2)
  })

  it('unmounting (scope dispose) aborts the stream in flight', async () => {
    let signal: AbortSignal | undefined
    const { ask, scope, storage } = setup((_p, { signal: s }) => {
      signal = s
      return new Promise<void>(() => undefined)
    })
    void ask.send('Uno')
    await nextTick()
    scope.stop()
    expect(signal?.aborted).toBe(true)
    const saved = JSON.parse(storage.map.get(askStorageKey('7', 'riobamba'))!)
    expect(saved.messages[1]).toMatchObject({ pending: false, interrupted: true })
  })

  it('maps a mid-stream error event through useAiError', async () => {
    const { ask } = setup(async (_p, { onEvent }) => {
      onEvent({ event: 'error', data: { detail: 'x', code: 'ai_unavailable' } })
    })
    await ask.send('Hola')
    expect(ask.messages.value[1]!.errorKey).toBe('ai.unavailable')
    expect(markUnavailable).toHaveBeenCalled()
  })

  it('a 429 ai_stream_busy before the stream is a per-request error', async () => {
    const { ask } = setup(async () => {
      throw { response: { status: 429, data: { code: 'ai_stream_busy' } } }
    })
    await ask.send('Hola')
    expect(ask.messages.value[1]!.errorKey).toBe('ai.errors.streamBusy')
    expect(markUnavailable).not.toHaveBeenCalled()
  })

  it('persists per user and city, and an explicit logout forgets it', async () => {
    const storage = memoryStorage()
    const userKey = ref<string | null>('7')
    const { ask, signOutReason } = setup(async (_p, { onEvent }) => onEvent({ event: 'done', data: {} }), { storage, userKey })
    await ask.send('Hola')
    await nextTick()
    expect(storage.map.has(`${ASK_STORAGE_PREFIX}7:riobamba`)).toBe(true)
    signOutReason.value = 'logout'
    userKey.value = null
    await nextTick()
    expect(ask.messages.value).toEqual([])
  })

  it('history starts with the user and drops empty turns', () => {
    const base = { statuses: [], citations: null, errorKey: null, pending: false, interrupted: false }
    expect(
      buildAskHistory([
        { id: '1', role: 'assistant', content: 'Hola', ...base },
        { id: '2', role: 'user', content: 'Pregunta', ...base },
        { id: '3', role: 'assistant', content: '  ', ...base },
      ]),
    ).toEqual([{ role: 'user', content: 'Pregunta' }])
  })
})

describe('ask-heritage storage clearing', () => {
  beforeEach(() => {
    sessionStorage.clear()
    localStorage.clear()
    setActivePinia(createPinia())
  })

  it('clearAskConversations keeps only the given user', () => {
    const storage = memoryStorage()
    storage.setItem(askStorageKey('7', 'riobamba'), '{}')
    storage.setItem(askStorageKey('8', 'riobamba'), '{}')
    storage.setItem('other', 'x')
    clearAskConversations('7', storage)
    expect([...storage.map.keys()].sort()).toEqual([askStorageKey('7', 'riobamba'), 'other'].sort())
  })

  it('the auth store purges every conversation on logout, keeps the owner on expiry', () => {
    const auth = useAuthStore()
    auth.setAuth('tok', { id: 7 })
    sessionStorage.setItem(askStorageKey('7', 'riobamba'), '{}')
    sessionStorage.setItem(askStorageKey('8', 'tarragona'), '{}')
    auth.expireSession()
    expect(sessionStorage.getItem(askStorageKey('7', 'riobamba'))).toBe('{}')
    expect(sessionStorage.getItem(askStorageKey('8', 'tarragona'))).toBeNull()

    auth.setAuth('tok2', { id: 7 })
    auth.logout()
    expect(sessionStorage.getItem(askStorageKey('7', 'riobamba'))).toBeNull()
  })

  it('signing in as someone else drops the previous user’s conversation', () => {
    const auth = useAuthStore()
    sessionStorage.setItem(askStorageKey('7', 'riobamba'), '{}')
    auth.setAuth('tok', { id: 9 })
    expect(sessionStorage.getItem(askStorageKey('7', 'riobamba'))).toBeNull()
  })
})
