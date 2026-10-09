import { describe, it, expect, vi, beforeEach } from 'vitest'
import { ref, nextTick, effectScope, type Ref } from 'vue'
import {
  useUnitDesigner,
  buildHistory,
  proposalEssence,
  statusKey,
  PROPOSAL_MARKER,
  DESIGNER_STORAGE_PREFIX,
  MAX_MESSAGE_CHARS,
  type DesignerChatMessage,
} from '@/composables/useUnitDesigner'
import type { SSEMessage } from '@/services/aiStream'
import type { DesignerProposal } from '@/types/ai'

const markUnavailable = vi.fn()
vi.mock('@/services/aiAvailability', () => ({
  useAIAvailability: () => ({ markUnavailable }),
}))

const proposal: DesignerProposal = {
  unit: {
    title: 'La catedral',
    summary: 'Unidad breve',
    subject: 'Historia',
    grade_level: '8.º',
    estimated_total_minutes: 90,
    objectives: ['Reconocer el estilo'],
    activities: [
      {
        title: 'Visita',
        activity_type: 'explore',
        kind: 'quiz',
        instructions: '<p>Observa la <b>fachada</b></p>',
        duration_minutes: 45,
        heritage_item_id: 'item-1',
        heritage_item_title: 'Catedral',
        route_id: null,
        route_title: null,
        questions: [{ question_type: 'true_false', prompt: '¿Es colonial?', choices: [], correct_response: 'true' }],
      },
    ],
  },
  warnings: ['«Visita»: una pregunta no válida se ha descartado.'],
}

type ChatFn = (
  payload: { messages: { role: string; content: string }[]; language: string },
  options: { citySlug?: string | null; signal?: AbortSignal; onEvent: (m: SSEMessage) => void },
) => Promise<void>

/** A fake stream that plays the given events, then resolves. */
const playing = (events: SSEMessage[]): ChatFn => async (_payload, { onEvent }) => {
  for (const e of events) onEvent(e)
}

function memoryStorage() {
  const map = new Map<string, string>()
  return {
    map,
    getItem: (k: string) => map.get(k) ?? null,
    setItem: (k: string, v: string) => void map.set(k, v),
    removeItem: (k: string) => void map.delete(k),
  }
}

function setup(
  chat: ChatFn,
  extra: {
    create?: ReturnType<typeof vi.fn>
    storage?: ReturnType<typeof memoryStorage>
    userKey?: Ref<string | null>
    signOutReason?: Ref<'logout' | 'expired' | null>
  } = {},
) {
  const city = ref<string | null>('riobamba')
  const storage = extra.storage ?? memoryStorage()
  const create = extra.create ?? vi.fn()
  const userKey = extra.userKey ?? ref<string | null>('7')
  const signOutReason = extra.signOutReason ?? ref<'logout' | 'expired' | null>(null)
  const d = useUnitDesigner(city, ref('es'), {
    chat: chat as never,
    create: create as never,
    storage,
    userKey,
    signOutReason,
  })
  return { d, city, storage, create, userKey, signOutReason }
}

describe('unit designer chat state machine', () => {
  beforeEach(() => markUnavailable.mockReset())

  it('accumulates deltas, records tool chips, attaches the proposal and ends idle', async () => {
    const chat = vi.fn(
      playing([
        { event: 'status', data: { text: 'search_heritage' } },
        { event: 'delta', data: { text: 'Te propongo ' } },
        { event: 'delta', data: { text: 'esta unidad.' } },
        { event: 'proposal', data: proposal },
        { event: 'done', data: { input_tokens: 10, output_tokens: 20 } },
      ]),
    )
    const { d } = setup(chat)
    await d.send('  Una unidad sobre la catedral  ')

    expect(chat).toHaveBeenCalledTimes(1)
    const [payload, options] = chat.mock.calls[0]!
    expect(payload).toEqual({ messages: [{ role: 'user', content: 'Una unidad sobre la catedral' }], language: 'es' })
    expect(options.citySlug).toBe('riobamba')

    const [user, assistant] = d.messages.value
    expect(user!.role).toBe('user')
    expect(assistant).toMatchObject({
      role: 'assistant',
      content: 'Te propongo esta unidad.',
      statuses: ['search_heritage'],
      pending: false,
      errorKey: null,
      interrupted: false,
    })
    expect(d.latestProposal.value).toEqual(proposal)
    expect(d.phase.value).toBe('idle')
    expect(d.announcement.value.key).toBe('ai.designer.proposalReady')
  })

  it('a typed SSE error marks the turn (and only an outage disables AI)', async () => {
    const { d } = setup(playing([
      { event: 'delta', data: { text: 'Parcial' } },
      { event: 'error', data: { detail: 'x', code: 'ai_timeout' } },
    ]))
    await d.send('hola')
    expect(d.messages.value[1]).toMatchObject({ content: 'Parcial', errorKey: 'ai.errors.timeout', pending: false })
    expect(markUnavailable).not.toHaveBeenCalled()

    const { d: d2 } = setup(playing([{ event: 'error', data: { code: 'ai_unavailable' } }]))
    await d2.send('hola')
    expect(d2.messages.value[1]!.errorKey).toBe('ai.unavailable')
    expect(markUnavailable).toHaveBeenCalledTimes(1)
  })

  it('an HTTP failure before the stream maps through useAiError; a cut stream is flagged', async () => {
    const { d } = setup(async () => {
      throw { response: { status: 429, data: { code: 'ai_budget_exceeded' } } }
    })
    await d.send('hola')
    expect(d.messages.value[1]!.errorKey).toBe('ai.errors.budgetExceeded')

    const { d: d2 } = setup(playing([{ event: 'delta', data: { text: 'a medias' } }]))
    await d2.send('hola')
    expect(d2.messages.value[1]!.errorKey).toBe('ai.designer.errors.incomplete')
  })

  it('"Detener" aborts: the partial text stays, marked stopped, and retry re-sends', async () => {
    let seen: AbortSignal | undefined
    const chat = vi.fn<ChatFn>(
      (_p, { signal, onEvent }) =>
        new Promise<void>((_resolve, reject) => {
          seen = signal
          onEvent({ event: 'delta', data: { text: 'Empiezo…' } })
          signal!.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')))
        }),
    )
    const { d } = setup(chat)
    const pending = d.send('hola')
    await nextTick()
    expect(d.streaming.value).toBe(true)
    expect(d.messages.value[1]!.pending).toBe(true)
    d.stop()
    await pending
    expect(seen!.aborted).toBe(true)
    expect(d.messages.value[1]).toMatchObject({ content: 'Empiezo…', interrupted: true, errorKey: null, pending: false })
    expect(d.phase.value).toBe('idle')

    chat.mockImplementation(playing([{ event: 'delta', data: { text: 'Ahora sí' } }, { event: 'done', data: {} }]))
    await d.retry()
    expect(d.messages.value).toHaveLength(2)
    expect(d.messages.value[1]!.content).toBe('Ahora sí')
  })

  it('"Pedir cambios" sends the proposal essence back as the assistant turn', async () => {
    const chat = vi.fn(playing([{ event: 'delta', data: { text: 'Aquí está.' } }, { event: 'proposal', data: proposal }, { event: 'done', data: {} }]))
    const { d } = setup(chat)
    await d.send('Una unidad')
    chat.mockImplementation(playing([{ event: 'done', data: {} }]))
    await d.send('Más corta, por favor')

    const history = chat.mock.calls[1]![0].messages
    expect(history.map((m) => m.role)).toEqual(['user', 'assistant', 'user'])
    expect(history[1]!.content).toContain('Aquí está.')
    expect(history[1]!.content).toContain(PROPOSAL_MARKER)
    const essence = JSON.parse(history[1]!.content.split(PROPOSAL_MARKER + '\n')[1]!)
    expect(essence.activities[0]).toMatchObject({ heritage_item_id: 'item-1', instructions: 'Observa la fachada', questions: ['¿Es colonial?'] })
    expect(history[2]).toEqual({ role: 'user', content: 'Más corta, por favor' })
  })

  it('"Crear borrador" posts the latest unit for the city and remembers the plan id', async () => {
    const create = vi.fn(async () => ({ id: 'plan-9', warnings: [] }))
    const { d } = setup(playing([{ event: 'proposal', data: proposal }, { event: 'done', data: {} }]), { create })
    expect(await d.createDraft()).toBeNull() // nothing to create yet
    await d.send('Una unidad')
    const res = await d.createDraft()
    // No token on this (legacy) proposal: null travels, the server answers 400.
    expect(create).toHaveBeenCalledWith(proposal.unit, null, 'riobamba')
    expect(res).toEqual({ id: 'plan-9', warnings: [] })
    expect(d.createdPlanId.value).toBe('plan-9')
    expect(d.phase.value).toBe('idle')
  })

  it('create errors propagate and leave the phase idle', async () => {
    const create = vi.fn(async () => {
      throw { response: { status: 400, data: { unit: 'bad' } } }
    })
    const { d } = setup(playing([{ event: 'proposal', data: proposal }, { event: 'done', data: {} }]), { create })
    await d.send('x')
    await expect(d.createDraft()).rejects.toMatchObject({ response: { status: 400 } })
    expect(d.phase.value).toBe('idle')
  })

  it('keeps the conversation per city in sessionStorage; a mid-stream turn comes back as stopped', async () => {
    const storage = memoryStorage()
    const { d } = setup(playing([{ event: 'delta', data: { text: 'Hola' } }, { event: 'done', data: {} }]), { storage })
    await d.send('Primera')
    await nextTick()
    const key = `${DESIGNER_STORAGE_PREFIX}7:riobamba`
    expect(JSON.parse(storage.map.get(key)!).messages).toHaveLength(2)

    // Simulate a reload that happened while a turn was streaming.
    const saved = JSON.parse(storage.map.get(key)!)
    saved.messages[1].pending = true
    storage.map.set(key, JSON.stringify(saved))
    const { d: reloaded, city } = setup(playing([]), { storage })
    expect(reloaded.messages.value[1]).toMatchObject({ pending: false, interrupted: true })

    // Another city has its own (empty) conversation.
    city.value = 'tarragona'
    await nextTick()
    expect(reloaded.messages.value).toEqual([])

    // Blocked storage never breaks the chat.
    const throwing = { getItem: () => { throw new Error('denied') }, setItem: () => { throw new Error('denied') }, removeItem: () => {} }
    const d3 = useUnitDesigner(ref('x'), ref('es'), {
      chat: playing([{ event: 'done', data: {} }]) as never,
      storage: throwing,
      userKey: ref('7'),
    })
    await d3.send('hola')
    expect(d3.messages.value).toHaveLength(2)
  })
})

describe('designer helpers', () => {
  const msg = (role: 'user' | 'assistant', content: string, extra: Partial<DesignerChatMessage> = {}): DesignerChatMessage => ({
    id: Math.random().toString(36), role, content, statuses: [], proposal: null, errorKey: null, pending: false, interrupted: false, ...extra,
  })

  it('buildHistory drops empty turns and stays within the server bounds', () => {
    const history = buildHistory([msg('user', 'a'), msg('assistant', ''), msg('user', 'b')])
    expect(history).toEqual([{ role: 'user', content: 'a' }, { role: 'user', content: 'b' }])

    const many = Array.from({ length: 30 }, (_, i) => msg(i % 2 ? 'assistant' : 'user', 'x'.repeat(5000)))
    many.push(msg('user', 'final'))
    const bounded = buildHistory(many)
    expect(bounded.length).toBeLessThanOrEqual(20)
    expect(bounded.reduce((n, m) => n + m.content.length, 0)).toBeLessThanOrEqual(28000)
    expect(bounded[bounded.length - 1]).toEqual({ role: 'user', content: 'final' })
    expect(bounded[0]!.role).toBe('user')
  })

  it('proposalEssence is bounded and statusKey maps tools to plain-language chips', () => {
    expect(proposalEssence(proposal).length).toBeLessThanOrEqual(6000)
    expect(statusKey('search_heritage')).toBe('ai.designer.status.search_heritage')
    expect(statusKey('something_new')).toBe('ai.designer.status.working')
  })
})

/** A stream that stays open until aborted (after an optional first event). */
const hanging = (first?: SSEMessage): ChatFn => (_p, { signal, onEvent }) =>
  new Promise<void>((_resolve, reject) => {
    if (first) onEvent(first)
    signal!.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')))
  })

describe('unit designer — review fixes (V3 Fase 2)', () => {
  beforeEach(() => markUnavailable.mockReset())

  it('keys the conversation by user AND city: another user never sees it', async () => {
    const storage = memoryStorage()
    const { d, userKey, signOutReason } = setup(
      playing([{ event: 'delta', data: { text: 'Hola' } }, { event: 'done', data: {} }]),
      { storage },
    )
    await d.send('De la usuaria 7')
    await nextTick()
    expect([...storage.map.keys()]).toEqual([`${DESIGNER_STORAGE_PREFIX}7:riobamba`])

    // Session expires (keeps it), then ANOTHER user signs in on this tab.
    signOutReason.value = 'expired'
    userKey.value = null
    await nextTick()
    expect(d.messages.value).toHaveLength(2) // still on screen for user 7
    expect(d.sessionExpired.value).toBe(true)
    signOutReason.value = null
    userKey.value = '8'
    await nextTick()
    expect(d.messages.value).toEqual([])
    expect(d.sessionExpired.value).toBe(false)

    // A fresh designer for user 8 starts empty; user 7 gets theirs back.
    expect(setup(playing([]), { storage, userKey: ref('8') }).d.messages.value).toEqual([])
    expect(setup(playing([]), { storage, userKey: ref('7') }).d.messages.value).toHaveLength(2)
  })

  it('an explicit logout wipes the conversation on screen; signed-out designers persist nothing', async () => {
    const storage = memoryStorage()
    const { d, userKey, signOutReason } = setup(playing([{ event: 'done', data: {} }]), { storage })
    await d.send('hola')
    signOutReason.value = 'logout'
    userKey.value = null
    await nextTick()
    expect(d.messages.value).toEqual([])

    const anon = setup(playing([{ event: 'done', data: {} }]), { storage: memoryStorage(), userKey: ref(null) })
    await anon.d.send('hola')
    await nextTick()
    expect(anon.storage.map.size).toBe(0)
  })

  it('a 401 is a session expiry: conversation kept, no retry, nothing sent until sign-in', async () => {
    const chat = vi.fn(async () => {
      throw { response: { status: 401, data: { detail: 'expired' } } }
    })
    const storage = memoryStorage()
    const { d, userKey } = setup(chat, { storage })
    await d.send('hola')
    await nextTick()
    expect(d.messages.value[1]!.errorKey).toBe('ai.designer.errors.sessionExpired')
    expect(d.sessionExpired.value).toBe(true)
    // Persisted for the same user, with the failed turn.
    expect(JSON.parse(storage.map.get(`${DESIGNER_STORAGE_PREFIX}7:riobamba`)!).messages).toHaveLength(2)

    await d.retry()
    await d.send('otra')
    expect(chat).toHaveBeenCalledTimes(1) // no unauthenticated requests

    // Same user signs in again: retry works.
    userKey.value = null
    await nextTick()
    userKey.value = '7'
    await nextTick()
    expect(d.sessionExpired.value).toBe(false)
    chat.mockImplementation(playing([{ event: 'done', data: {} }]) as never)
    await d.retry()
    expect(chat).toHaveBeenCalledTimes(2)
  })

  it('never runs two streams at once', async () => {
    const chat = vi.fn<ChatFn>(hanging())
    const { d } = setup(chat)
    const first = d.send('uno')
    await nextTick()
    await d.send('dos')
    expect(chat).toHaveBeenCalledTimes(1)
    d.stop()
    await first
  })

  it('leaving the page mid-stream aborts it and saves the turn as interrupted', async () => {
    let seen: AbortSignal | undefined
    const chat = vi.fn<ChatFn>((p, o) => {
      seen = o.signal
      return hanging({ event: 'delta', data: { text: 'Empiezo' } })(p, o)
    })
    const storage = memoryStorage()
    const scope = effectScope()
    const d = scope.run(() =>
      useUnitDesigner(ref('riobamba'), ref('es'), { chat: chat as never, storage, userKey: ref('7') }),
    )!
    const pending = d.send('hola')
    await nextTick()
    scope.stop()
    await pending
    expect(seen!.aborted).toBe(true)
    const saved = JSON.parse(storage.map.get(`${DESIGNER_STORAGE_PREFIX}7:riobamba`)!)
    expect(saved.messages[1]).toMatchObject({ content: 'Empiezo', pending: false, interrupted: true })
  })

  it('a stream cut after `proposal` keeps the proposal (no "incomplete" error)', async () => {
    const { d } = setup(playing([{ event: 'delta', data: { text: 'Aquí' } }, { event: 'proposal', data: proposal }]))
    await d.send('hola')
    expect(d.messages.value[1]!.errorKey).toBeNull()
    expect(d.latestProposal.value?.unit.title).toBe('La catedral')

    // A network error after the proposal: same.
    const { d: d2 } = setup(async (_p, { onEvent }) => {
      onEvent({ event: 'proposal', data: proposal })
      throw new TypeError('network error')
    })
    await d2.send('hola')
    expect(d2.messages.value[1]!.errorKey).toBeNull()
    expect(d2.latestProposal.value).not.toBeNull()
  })

  it('maps the new 429 codes before the stream starts', async () => {
    const { d } = setup(async () => {
      throw { response: { status: 429, data: { code: 'ai_stream_busy' } } }
    })
    await d.send('hola')
    expect(d.messages.value[1]!.errorKey).toBe('ai.errors.streamBusy')
    const { d: d2 } = setup(async () => {
      throw { response: { status: 429, data: { code: 'ai_capacity' } } }
    })
    await d2.send('hola')
    expect(d2.messages.value[1]!.errorKey).toBe('ai.errors.capacity')
  })

  it('"Crear borrador" sends the proposal_token from the proposal event', async () => {
    const create = vi.fn(async () => ({ id: 'plan-1', warnings: [] }))
    const { d } = setup(
      playing([{ event: 'proposal', data: { ...proposal, proposal_token: 'tok-123' } }, { event: 'done', data: {} }]),
      { create },
    )
    await d.send('Una unidad')
    expect(d.latestProposal.value?.proposal_token).toBe('tok-123')
    await d.createDraft()
    expect(create).toHaveBeenCalledWith(proposal.unit, 'tok-123', 'riobamba')

    // A 401 on create flags the session.
    create.mockRejectedValueOnce({ response: { status: 401 } })
    await expect(d.createDraft()).rejects.toBeTruthy()
    expect(d.sessionExpired.value).toBe(true)
  })
})

describe('"Pedir cambios" with a large proposal', () => {
  const bigUnit = (): DesignerProposal => ({
    unit: {
      ...proposal.unit,
      summary: 'R'.repeat(2000),
      objectives: Array.from({ length: 8 }, (_, i) => `Objetivo ${i} ${'o'.repeat(200)}`),
      activities: Array.from({ length: 15 }, (_, i) => ({
        title: `Actividad ${i} ${'t'.repeat(60)}`,
        activity_type: 'explore' as const,
        kind: 'quiz' as const,
        instructions: `<p>${'Instrucciones largas. '.repeat(100)}</p>`,
        duration_minutes: 10,
        heritage_item_id: `item-${i}`,
        heritage_item_title: `Ficha ${i}`,
        route_id: i % 3 ? null : `route-${i}`,
        route_title: i % 3 ? null : `Ruta ${i}`,
        questions: Array.from({ length: 20 }, (_, q) => ({
          question_type: 'short_answer' as const,
          prompt: `Pregunta ${q} ${'p'.repeat(150)}`,
          choices: [],
          correct_response: '',
        })),
      })),
    },
    warnings: [],
  })

  it('stays under the per-message limit with valid JSON, keeping every id', () => {
    const essence = proposalEssence(bigUnit())
    expect(essence.length).toBeLessThanOrEqual(MAX_MESSAGE_CHARS)
    const json = JSON.parse(essence.slice(PROPOSAL_MARKER.length + 1))
    expect(json.activities).toHaveLength(15)
    expect(json.activities.map((a: { heritage_item_id: string }) => a.heritage_item_id)).toEqual(
      Array.from({ length: 15 }, (_, i) => `item-${i}`),
    )
    expect(json.activities[0].route_id).toBe('route-0')
    // Question prompts are the first thing dropped when it doesn't fit.
    expect(json.activities[0].questions).toBeUndefined()
  })

  it('drops question prompts before instructions', () => {
    const small: DesignerProposal = { ...proposal }
    const rich = JSON.parse(proposalEssence(small).slice(PROPOSAL_MARKER.length + 1))
    expect(rich.activities[0]).toMatchObject({ questions: ['¿Es colonial?'], instructions: 'Observa la fachada', kind: 'quiz', activity_type: 'explore' })
    const tight = proposalEssence(small, 420)
    expect(tight.length).toBeLessThanOrEqual(420)
    const lean = JSON.parse(tight.slice(PROPOSAL_MARKER.length + 1))
    expect(lean.activities[0].questions).toBeUndefined()
    expect(lean.activities[0].heritage_item_id).toBe('item-1')
  })

  it('the assistant turn (prose + essence) fits one message, essence never cut', () => {
    const msg: DesignerChatMessage = {
      id: 'a', role: 'assistant', content: 'Texto del asistente. '.repeat(600), statuses: [], proposal: bigUnit(),
      errorKey: null, pending: false, interrupted: false,
    }
    const history = buildHistory([
      { ...msg, id: 'u', role: 'user', content: 'Una unidad larga', proposal: null },
      msg,
      { ...msg, id: 'u2', role: 'user', content: 'Más corta', proposal: null },
    ])
    const turn = history[1]!
    expect(turn.role).toBe('assistant')
    expect(turn.content.length).toBeLessThanOrEqual(MAX_MESSAGE_CHARS)
    const json = JSON.parse(turn.content.split(PROPOSAL_MARKER + '\n')[1]!)
    expect(json.activities).toHaveLength(15)
  })
})
