import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import type { HeritageRoute } from '@/types/heritage'

const backing = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (key: string) => backing.get(key) ?? null,
  setItem: (key: string, value: string) => void backing.set(key, String(value)),
  removeItem: (key: string) => void backing.delete(key),
  clear: () => backing.clear(),
})

const push = vi.fn()
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { id: 'r1', citySlug: 'riobamba' }, fullPath: '/riobamba/routes/r1/paseo' }),
  useRouter: () => ({ push }),
}))
vi.mock('@/composables/useCityPath', () => ({
  useCityPath: () => ({ cityPathFor: (slug: string | null | undefined, path = '') => `/${slug || 'riobamba'}${path}` }),
}))
const trackArrived = vi.fn()
vi.mock('@/composables/useLearningTracker', () => ({
  trackRouteStopArrived: (...a: unknown[]) => trackArrived(...a),
  trackRouteCompleted: vi.fn(),
}))

const ROUTE = {
  id: 'r1',
  title: 'Centro histórico',
  description: '',
  status: 'published',
  city: { id: 1, slug: 'riobamba', name: 'Riobamba' },
  stops: [
    { id: 's1', order: 1, arrival_instructions: 'Frente a la puerta', suggested_time: null,
      heritage_item: { id: 'i1', title: 'Catedral', description: 'Templo reconstruido.', location: { type: 'Point', coordinates: [-78.65, -1.67] } } },
    { id: 's2', order: 2, arrival_instructions: '', suggested_time: null,
      heritage_item: { id: 'i2', title: 'Parque Maldonado', description: '', location: { type: 'Point', coordinates: [-78.651, -1.671] } } },
  ],
} as unknown as HeritageRoute

const getRoute = vi.fn(async () => ({ data: JSON.parse(JSON.stringify(ROUTE)) }))
vi.mock('@/services/api', async (orig) => ({
  ...(await orig<typeof import('@/services/api')>()),
  routeService: {
    get: () => getRoute(),
    start: vi.fn(),
    checkIn: vi.fn(),
    skipStop: vi.fn(),
    complete: vi.fn(),
    similar: vi.fn(async () => ({ data: [] })),
  },
}))

import RouteWalkView from '@/views/routes/RouteWalkView.vue'

describe('RouteWalkView', () => {
  const release = vi.fn(async () => undefined)
  beforeEach(() => {
    setActivePinia(createPinia())
    sessionStorage.clear()
    trackArrived.mockClear()
    push.mockClear()
    release.mockClear()
    Object.defineProperty(navigator, 'wakeLock', {
      configurable: true,
      value: { request: vi.fn(async () => ({ release, addEventListener: vi.fn() })) },
    })
    Object.defineProperty(navigator, 'geolocation', {
      configurable: true,
      value: { watchPosition: vi.fn(() => 1), clearWatch: vi.fn() },
    })
  })

  it('shows the next stop, arrives manually once, then exits releasing the wake lock', async () => {
    const wrapper = mount(RouteWalkView, {
      global: { stubs: { RouteMap: true, RouterLink: { props: ['to'], template: '<a :href="to"><slot /></a>' } } },
    })
    await flushPromises()
    expect(wrapper.find('[data-testid="walk-next-name"]').text()).toBe('Catedral')
    expect(wrapper.find('[data-testid="walk-progress"]').text()).toContain('0/2')

    await wrapper.find('[data-action="arrived"]').trigger('click')
    await flushPromises()
    expect(trackArrived).toHaveBeenCalledTimes(1)
    // The arrival opens the stop sheet, with a link to the item.
    expect(wrapper.find('[role="dialog"]').text()).toContain('Catedral')
    expect(wrapper.find('[role="dialog"] a').attributes('href')).toBe('/riobamba/heritage/i1')
    await wrapper.find('[data-action="close-sheet"]').trigger('click')
    expect(wrapper.find('[data-testid="walk-next-name"]').text()).toBe('Parque Maldonado')
    expect(wrapper.find('[data-testid="walk-live"]').text()).toContain('Parque Maldonado')

    await wrapper.find('[data-action="skip"]').trigger('click')
    expect(trackArrived).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('¡Paseo completado!')

    await wrapper.find('[data-action="exit"]').trigger('click')
    await flushPromises()
    expect(release).toHaveBeenCalled()
    expect(push).toHaveBeenCalledWith('/riobamba/routes/r1')
  })
})
