import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

/**
 * The app-wide singleton and its helpers: with a signed-in user who has no
 * consent, nothing reaches the network (only the participation check).
 */
const mineMock = vi.fn()
vi.mock('@/services/research', () => ({
  participationService: { mine: (...a: unknown[]) => mineMock(...a) },
}))

const backing = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (k: string) => backing.get(k) ?? null,
  setItem: (k: string, v: string) => void backing.set(k, String(v)),
  removeItem: (k: string) => void backing.delete(k),
  clear: () => backing.clear(),
})

describe('learning tracker singleton', () => {
  let fetchSpy: ReturnType<typeof vi.fn>
  beforeEach(() => {
    backing.clear()
    vi.resetModules()
    setActivePinia(createPinia())
    mineMock.mockReset()
    fetchSpy = vi.fn(async () => ({ ok: true, status: 200 }))
    vi.stubGlobal('fetch', fetchSpy)
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.stubGlobal('localStorage', {
      getItem: (k: string) => backing.get(k) ?? null,
      setItem: (k: string, v: string) => void backing.set(k, String(v)),
      removeItem: (k: string) => void backing.delete(k),
      clear: () => backing.clear(),
    })
  })

  it('signed out: helpers do nothing at all', async () => {
    const mod = await import('@/composables/useLearningTracker')
    mod.trackHeritageItemViewed({ id: 1, title: 'Catedral' })
    mod.trackCatalogueSearch()
    await mod.useLearningTracker().flush()
    expect(mineMock).not.toHaveBeenCalled()
    expect(fetchSpy).not.toHaveBeenCalled()
    expect(backing.has(mod.QUEUE_STORAGE_KEY)).toBe(false)
    mod.useLearningTracker().stop()
  })

  it('signed in without consent: only the participation check, no statements', async () => {
    backing.set('token', 'jwt')
    backing.set('user', JSON.stringify({ id: 7, email: 'ana@example.com' }))
    mineMock.mockResolvedValue([])
    const mod = await import('@/composables/useLearningTracker')
    const tracker = mod.useLearningTracker()
    expect(await tracker.track('experienced', { id: 'https://heritageplatform.ddns.net/xapi/activities/heritage-item/1' })).toBe(false)
    await tracker.flush()
    expect(mineMock).toHaveBeenCalledTimes(1)
    expect(fetchSpy).not.toHaveBeenCalled()
    expect(backing.has(mod.QUEUE_STORAGE_KEY)).toBe(false)
    tracker.stop()
  })

  it('signed in with consent: flushes to /xapi/statements with the JWT and no X-City', async () => {
    backing.set('token', 'jwt')
    backing.set('user', JSON.stringify({ id: 7 }))
    backing.set('hp_city', 'riobamba')
    mineMock.mockResolvedValue([{ id: 's', cities: ['riobamba'], my_consent: { version: 1, accepted_at: '' } }])
    const mod = await import('@/composables/useLearningTracker')
    const tracker = mod.useLearningTracker()
    expect(await tracker.track('experienced', { id: 'https://heritageplatform.ddns.net/xapi/activities/heritage-item/1' })).toBe(true)
    await tracker.flush()
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [url, init] = fetchSpy.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toMatch(/\/xapi\/statements$/)
    const headers = init.headers as Record<string, string>
    expect(headers.Authorization).toBe('Bearer jwt')
    expect(headers['X-City']).toBeUndefined()
    expect(headers['X-Experience-API-Version']).toBe('1.0.3')
    const body = JSON.parse(String(init.body))
    expect(body).toHaveLength(1)
    expect(JSON.stringify(body)).not.toContain('example.com')
    tracker.stop()
  })

  it('a catalogue search records no free text at all', async () => {
    backing.set('token', 'jwt')
    backing.set('user', JSON.stringify({ id: 7 }))
    backing.set('hp_city', 'riobamba')
    mineMock.mockResolvedValue([{ id: 's', cities: ['riobamba'], my_consent: { version: 1, accepted_at: '' } }])
    const mod = await import('@/composables/useLearningTracker')
    const tracker = mod.useLearningTracker()
    // The helper takes no query; even a stray argument must not be sent.
    ;(mod.trackCatalogueSearch as unknown as (q: string) => void)('iglesia secreta')
    await vi.waitFor(() => expect(backing.has(mod.QUEUE_STORAGE_KEY)).toBe(true))
    const raw = backing.get(mod.QUEUE_STORAGE_KEY)!
    expect(raw).not.toContain('iglesia')
    const [st] = JSON.parse(raw).items
    expect(st.result).toBeUndefined()
    expect(st.context.extensions['https://heritageplatform.ddns.net/xapi/extensions/city']).toBe('riobamba')
    tracker.stop()
  })
})

describe('createSearchCommitTracker', () => {
  it('one statement per committed search: idle settle + results loaded, deduped, Enter commits', async () => {
    const { createSearchCommitTracker } = await import('@/composables/useLearningTracker')
    vi.useFakeTimers()
    try {
      const track = vi.fn()
      const c = createSearchCommitTracker({ track, settleMs: 1000 })
      // Typing: every keystroke + intermediate result loads → nothing yet.
      for (const q of ['i', 'ig', 'igl', 'iglesia']) {
        c.input(q)
        vi.advanceTimersByTime(400)
        c.loaded(q)
      }
      expect(track).not.toHaveBeenCalled()
      vi.advanceTimersByTime(1000)
      expect(track).toHaveBeenCalledTimes(1)
      expect(track).toHaveBeenCalledWith() // never the query
      // Refetch for a filter change with the same query: no new statement.
      c.loaded('iglesia')
      c.submit('iglesia')
      expect(track).toHaveBeenCalledTimes(1)
      // Enter on a new query commits as soon as its results load.
      c.input('plaza')
      c.submit('plaza')
      expect(track).toHaveBeenCalledTimes(1)
      c.loaded('plaza')
      expect(track).toHaveBeenCalledTimes(2)
      // Settled but results never loaded (error) → nothing.
      c.input('xyz')
      vi.advanceTimersByTime(2000)
      expect(track).toHaveBeenCalledTimes(2)
    } finally {
      vi.useRealTimers()
    }
  })
})
