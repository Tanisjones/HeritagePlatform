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
    mod.trackCatalogueSearch('iglesia')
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
    const body = JSON.parse(String(init.body))
    expect(body).toHaveLength(1)
    expect(JSON.stringify(body)).not.toContain('example.com')
    tracker.stop()
  })
})
