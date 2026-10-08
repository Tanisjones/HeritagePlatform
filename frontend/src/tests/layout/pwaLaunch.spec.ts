import { describe, expect, it, vi } from 'vitest'

vi.mock('@/services/api', () => ({
  CITY_STORAGE_KEY: 'hp_city',
  ALL_CITIES: '__all__',
}))

import { catalogSlugsWithin, pwaLaunchRedirect } from '@/router/pwaLaunch'

describe('pwaLaunchRedirect', () => {
  const base = { isFirstNavigation: true, standalone: true, chosenSlug: 'tarragona', knownSlugs: ['riobamba', 'tarragona'] }

  it('opens an installed app in the last chosen city', () => {
    expect(pwaLaunchRedirect(base)).toBe('/tarragona')
  })

  it('maps the all-cities choice to its URL segment', () => {
    expect(pwaLaunchRedirect({ ...base, chosenSlug: '__all__' })).toBe('/all')
  })

  it('keeps the gateway on the normal web', () => {
    expect(pwaLaunchRedirect({ ...base, standalone: false })).toBeNull()
  })

  it('keeps the gateway when no city was ever chosen', () => {
    expect(pwaLaunchRedirect({ ...base, chosenSlug: null })).toBeNull()
  })

  it('only acts on the launch navigation (the logo still reaches the gateway)', () => {
    expect(pwaLaunchRedirect({ ...base, isFirstNavigation: false })).toBeNull()
  })

  it('never launches into a city the catalogue does not know (stale hp_city → gateway, not 404)', () => {
    expect(pwaLaunchRedirect({ ...base, chosenSlug: 'atlantis' })).toBeNull()
  })

  it('stays on the gateway when the catalogue is unavailable', () => {
    expect(pwaLaunchRedirect({ ...base, knownSlugs: null })).toBeNull()
    // The all-cities sentinel needs no catalogue entry.
    expect(pwaLaunchRedirect({ ...base, chosenSlug: '__all__', knownSlugs: null })).toBe('/all')
  })
})

describe('catalogSlugsWithin', () => {
  it('returns the loaded slugs', async () => {
    let slugs: string[] = []
    const load = vi.fn(async () => { slugs = ['riobamba'] })
    expect(await catalogSlugsWithin(load, () => slugs, 100)).toEqual(['riobamba'])
  })

  it('gives up after the timeout', async () => {
    vi.useFakeTimers()
    try {
      const pending = catalogSlugsWithin(() => new Promise(() => {}), () => ['riobamba'], 100)
      await vi.advanceTimersByTimeAsync(150)
      expect(await pending).toBeNull()
    } finally {
      vi.useRealTimers()
    }
  })

  it('treats a failed or empty catalogue as unavailable', async () => {
    expect(await catalogSlugsWithin(async () => { throw new Error('offline') }, () => ['x'], 100)).toBeNull()
    expect(await catalogSlugsWithin(async () => {}, () => [], 100)).toBeNull()
  })
})
