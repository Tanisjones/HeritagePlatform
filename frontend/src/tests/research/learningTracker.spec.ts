import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  BATCH_SIZE,
  MAX_QUEUE,
  QUEUE_STORAGE_KEY,
  createLearningTracker,
  type KeyValueStorage,
  type SendResult,
  type TrackerDeps,
} from '@/composables/useLearningTracker'
import { EXTENSIONS, VERBS, activityId } from '@/constants/xapiProfile'
import type { PublicStudy, XAPIStatement } from '@/types/research'

function memoryStorage(): KeyValueStorage & { map: Map<string, string> } {
  const map = new Map<string, string>()
  return {
    map,
    getItem: (k) => map.get(k) ?? null,
    setItem: (k, v) => void map.set(k, String(v)),
    removeItem: (k) => void map.delete(k),
  }
}

function study(over: Partial<PublicStudy> = {}): PublicStudy {
  return {
    id: 's1', title: 'S', research_question: 'Q', description: '', status: 'active', cities: ['riobamba'],
    ethics_reference: '', consent_form: null, my_consent: { version: 1, accepted_at: '2026-01-01T00:00:00Z' },
    needs_reconsent: false, instruments: [], campaigns: [], ...over,
  }
}

interface Harness {
  deps: TrackerDeps
  storage: ReturnType<typeof memoryStorage>
  sent: XAPIStatement[][]
  send: ReturnType<typeof vi.fn>
  fetchParticipation: ReturnType<typeof vi.fn>
  setToken: (t: string | null) => void
  setUser: (u: string | null) => void
  setCity: (c: string | null) => void
}

function harness(opts: { studies?: PublicStudy[]; sendResult?: SendResult } = {}): Harness {
  const storage = memoryStorage()
  let token: string | null = 'tok'
  let user: string | null = '7'
  let city: string | null = 'riobamba'
  let n = 0
  const sent: XAPIStatement[][] = []
  const send = vi.fn(async (batch: XAPIStatement[]) => {
    sent.push(batch)
    return opts.sendResult ?? { ok: true, status: 200 }
  })
  const fetchParticipation = vi.fn(async () => opts.studies ?? [study()])
  const deps: TrackerDeps = {
    storage: () => storage,
    getToken: () => token,
    getUserKey: () => user,
    getCitySlug: () => city,
    getLocale: () => 'es',
    fetchParticipation,
    send,
    now: () => new Date('2026-10-08T10:00:00.000Z'),
    uuid: () => `00000000-0000-4000-8000-${String(++n).padStart(12, '0')}`,
  }
  return {
    deps, storage, sent, send, fetchParticipation,
    setToken: (t) => { token = t },
    setUser: (u) => { user = u },
    setCity: (c) => { city = c },
  }
}

const ITEM = { id: activityId('heritage-item', 42), name: 'Catedral' }

function queued(storage: ReturnType<typeof memoryStorage>): XAPIStatement[] {
  const raw = storage.getItem(QUEUE_STORAGE_KEY)
  return raw ? JSON.parse(raw).items : []
}

describe('learning tracker — privacy gate', () => {
  let fetchSpy: ReturnType<typeof vi.fn>
  beforeEach(() => {
    fetchSpy = vi.fn()
    vi.stubGlobal('fetch', fetchSpy)
  })
  afterEach(() => vi.unstubAllGlobals())

  it('records nothing and asks nothing when signed out', async () => {
    const h = harness()
    h.setToken(null)
    const tracker = createLearningTracker(h.deps)
    expect(await tracker.track('experienced', ITEM)).toBe(false)
    await tracker.flush()
    expect(h.fetchParticipation).not.toHaveBeenCalled()
    expect(h.send).not.toHaveBeenCalled()
    expect(fetchSpy).not.toHaveBeenCalled()
    expect(h.storage.map.size).toBe(0)
  })

  it('records nothing without an active consent (participation/mine is empty)', async () => {
    const h = harness({ studies: [] })
    const tracker = createLearningTracker(h.deps)
    expect(await tracker.track('experienced', ITEM)).toBe(false)
    expect(await tracker.track('searched', ITEM)).toBe(false)
    await tracker.flush()
    expect(h.fetchParticipation).toHaveBeenCalledTimes(1) // cached
    expect(h.send).not.toHaveBeenCalled()
    expect(fetchSpy).not.toHaveBeenCalled()
    expect(h.storage.getItem(QUEUE_STORAGE_KEY)).toBeNull()
    expect(tracker.state.status).toBe('inactive')
  })

  it('treats a failed participation check as no consent', async () => {
    const h = harness()
    h.fetchParticipation.mockRejectedValueOnce(new Error('offline'))
    const tracker = createLearningTracker(h.deps)
    expect(await tracker.track('experienced', ITEM)).toBe(false)
    expect(h.storage.map.size).toBe(0)
  })

  it('ignores studies without my_consent', async () => {
    const h = harness({ studies: [study({ my_consent: null })] })
    const tracker = createLearningTracker(h.deps)
    expect(await tracker.track('experienced', ITEM)).toBe(false)
  })

  it('skips a city none of the consented studies covers', async () => {
    const h = harness()
    h.setCity('tarragona')
    const tracker = createLearningTracker(h.deps)
    expect(await tracker.track('experienced', ITEM)).toBe(false)
    expect(await tracker.track('experienced', ITEM, { city: 'riobamba' })).toBe(true)
  })

  it('drops a queue that belongs to another user', async () => {
    const h = harness()
    const tracker = createLearningTracker(h.deps)
    await tracker.track('experienced', ITEM)
    h.setUser('8')
    await tracker.flush()
    expect(h.send).not.toHaveBeenCalled()
    expect(h.storage.getItem(QUEUE_STORAGE_KEY)).toBeNull()
  })
})

describe('learning tracker — statements, queue and flush', () => {
  it('builds profile statements with uuid, ISO timestamp and city extension', async () => {
    const h = harness()
    const tracker = createLearningTracker(h.deps)
    expect(await tracker.track('experienced', { ...ITEM, type: 'https://heritageplatform.ddns.net/xapi/activities/heritage-item' })).toBe(true)
    const [statement] = queued(h.storage)
    expect(statement).toBeDefined()
    expect(statement!.id).toMatch(/^[0-9a-f-]{36}$/)
    expect(statement!.verb.id).toBe(VERBS.experienced)
    expect(statement!.object.id).toBe('https://heritageplatform.ddns.net/xapi/activities/heritage-item/42')
    expect(statement!.object.definition?.name).toEqual({ es: 'Catedral' })
    expect(statement!.timestamp).toBe('2026-10-08T10:00:00.000Z')
    expect(statement!.context?.extensions?.[EXTENSIONS.city]).toBe('riobamba')
    // No identity in the statement: the server swaps in the pseudonym.
    expect(JSON.stringify(statement!.actor)).not.toMatch(/@|7/)
  })

  it('omits the city extension in the all-cities context', async () => {
    const h = harness()
    h.setCity(null)
    const tracker = createLearningTracker(h.deps)
    await tracker.track('searched', ITEM, { result: { response: 'iglesia' } })
    const [statement] = queued(h.storage)
    expect(statement!.context?.extensions).toBeUndefined()
    expect(statement!.result).toEqual({ response: 'iglesia' })
  })

  it('flushes in batches of at most 50 and empties the queue', async () => {
    const h = harness()
    const tracker = createLearningTracker(h.deps)
    for (let i = 0; i < 120; i++) await tracker.track('experienced', ITEM)
    await tracker.flush()
    await tracker.flush()
    const sizes = h.sent.map((b) => b.length)
    expect(sizes.every((s) => s <= BATCH_SIZE)).toBe(true)
    expect(sizes.reduce((a, b) => a + b, 0)).toBe(120)
    expect(new Set(h.sent.flat().map((s) => s.id)).size).toBe(120)
    expect(h.storage.getItem(QUEUE_STORAGE_KEY)).toBeNull()
    expect(tracker.state.queued).toBe(0)
  })

  it('keeps the queue on network/server errors and retries later', async () => {
    const h = harness({ sendResult: { ok: false, status: 503 } })
    const tracker = createLearningTracker(h.deps)
    await tracker.track('experienced', ITEM)
    await tracker.track('experienced', ITEM)
    await tracker.flush()
    expect(queued(h.storage)).toHaveLength(2)
    h.send.mockResolvedValue({ ok: true, status: 200 })
    await tracker.flush()
    expect(queued(h.storage)).toHaveLength(0)
  })

  it('drops a batch the server rejects for good (400) and everything on 401', async () => {
    const h = harness({ sendResult: { ok: false, status: 400 } })
    const tracker = createLearningTracker(h.deps)
    await tracker.track('experienced', ITEM)
    await tracker.flush()
    expect(queued(h.storage)).toHaveLength(0)

    await tracker.track('experienced', ITEM)
    h.send.mockResolvedValue({ ok: false, status: 401 })
    await tracker.flush()
    expect(h.storage.getItem(QUEUE_STORAGE_KEY)).toBeNull()
  })

  it('sends a single keepalive batch when the page is hidden', async () => {
    const h = harness()
    const tracker = createLearningTracker(h.deps)
    for (let i = 0; i < 30; i++) await tracker.track('experienced', ITEM)
    tracker.start()
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' })
    try {
      document.dispatchEvent(new Event('visibilitychange'))
      await tracker.flush() // joins the in-flight hidden-page flush
    } finally {
      tracker.stop()
      Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'visible' })
    }
    expect(h.send).toHaveBeenCalledTimes(1)
    expect(h.send.mock.calls[0]![2]).toEqual({ keepalive: true })
    expect(h.sent[0]).toHaveLength(30)
  })

  it('caps the queue, dropping the oldest', async () => {
    const h = harness({ sendResult: { ok: false, status: 0 } })
    const tracker = createLearningTracker(h.deps)
    for (let i = 0; i < MAX_QUEUE + 5; i++) await tracker.track('experienced', ITEM)
    const items = queued(h.storage)
    expect(items).toHaveLength(MAX_QUEUE)
    expect(items[0]!.id.endsWith(String(6).padStart(12, '0'))).toBe(true)
  })

  it('survives unusable storage without throwing', async () => {
    const h = harness()
    h.deps.storage = () => ({
      getItem: () => { throw new Error('blocked') },
      setItem: () => { throw new Error('blocked') },
      removeItem: () => { throw new Error('blocked') },
    })
    const tracker = createLearningTracker(h.deps)
    await expect(tracker.track('experienced', ITEM)).resolves.toBeTypeOf('boolean')
    await expect(tracker.flush()).resolves.toBeUndefined()
  })
})

describe('learning tracker — auth changes', () => {
  it('logout drops the queue and stops recording', async () => {
    const h = harness()
    const tracker = createLearningTracker(h.deps)
    await tracker.track('experienced', ITEM)
    expect(queued(h.storage)).toHaveLength(1)
    h.setToken(null)
    tracker.onAuthChange(null)
    expect(h.storage.getItem(QUEUE_STORAGE_KEY)).toBeNull()
    expect(await tracker.track('experienced', ITEM)).toBe(false)
    await tracker.flush()
    expect(h.send).not.toHaveBeenCalled()
  })

  it('login re-checks participation; revoking (refresh → none) clears the queue', async () => {
    const h = harness()
    const tracker = createLearningTracker(h.deps)
    await tracker.track('experienced', ITEM)
    h.fetchParticipation.mockResolvedValue([])
    await tracker.refreshParticipation(true)
    expect(tracker.state.status).toBe('inactive')
    expect(h.storage.getItem(QUEUE_STORAGE_KEY)).toBeNull()

    h.setToken('tok2')
    h.fetchParticipation.mockResolvedValue([study()])
    tracker.onAuthChange('tok2')
    await tracker.refreshParticipation()
    expect(tracker.state.status).toBe('active')
    expect(await tracker.track('experienced', ITEM)).toBe(true)
  })
})
