import { describe, expect, it, vi } from 'vitest'

vi.mock('@/services/api', () => ({
  CITY_STORAGE_KEY: 'hp_city',
  ALL_CITIES: '__all__',
}))

import { pwaLaunchRedirect } from '@/router/pwaLaunch'

describe('pwaLaunchRedirect', () => {
  const base = { isFirstNavigation: true, standalone: true, chosenSlug: 'tarragona' }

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
})
