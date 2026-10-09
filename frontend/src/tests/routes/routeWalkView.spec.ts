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

const getRoute = vi.fn(async (): Promise<{ data: unknown }> => ({ data: JSON.parse(JSON.stringify(ROUTE)) }))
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
import { useAuthStore } from '@/stores/auth'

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

describe('RouteWalkView — retry, stop sheet focus, chained arrivals', () => {
  const stubs = { RouteMap: true, RouterLink: { props: ['to'], template: '<a :href="to"><slot /></a>' } }
  let geoOk: PositionCallback | null = null
  const watchPosition = vi.fn((ok: PositionCallback) => ((geoOk = ok), 1))
  const wakeRequest = vi.fn(async () => ({ release: vi.fn(async () => undefined), addEventListener: vi.fn() }))

  beforeEach(() => {
    setActivePinia(createPinia())
    sessionStorage.clear()
    getRoute.mockReset()
    getRoute.mockImplementation(async () => ({ data: JSON.parse(JSON.stringify(ROUTE)) }))
    watchPosition.mockClear()
    wakeRequest.mockClear()
    geoOk = null
    Object.defineProperty(navigator, 'wakeLock', { configurable: true, value: { request: wakeRequest } })
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { watchPosition, clearWatch: vi.fn() } })
  })

  it('"Reintentar" after a failed load starts location and the wake lock', async () => {
    getRoute.mockRejectedValueOnce({ response: { status: 500 } })
    const wrapper = mount(RouteWalkView, { global: { stubs } })
    await flushPromises()
    expect(watchPosition).not.toHaveBeenCalled()
    await wrapper.find('[data-action="retry"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-testid="walk-next-name"]').text()).toBe('Catedral')
    expect(watchPosition).toHaveBeenCalledTimes(1)
    expect(wakeRequest).toHaveBeenCalled()
    wrapper.unmount()
  })

  it('the stop sheet traps Tab, closes on Escape and returns focus to its trigger', async () => {
    const wrapper = mount(RouteWalkView, { global: { stubs }, attachTo: document.body })
    await flushPromises()
    const details = wrapper.findAll('button').find((b) => b.text() === 'Ver parada')!
    ;(details.element as HTMLElement).focus()
    await details.trigger('click')
    await flushPromises()
    const dialog = wrapper.find('[role="dialog"]')
    expect(document.activeElement).toBe(dialog.element)
    const focusable = dialog.findAll('a[href], button')
    const first = focusable[0]!.element as HTMLElement
    const last = focusable[focusable.length - 1]!.element as HTMLElement

    last.focus()
    await dialog.trigger('keydown', { key: 'Tab' })
    expect(document.activeElement).toBe(first)
    await dialog.trigger('keydown', { key: 'Tab', shiftKey: true })
    expect(document.activeElement).toBe(last)

    await dialog.trigger('keydown', { key: 'Escape' })
    await flushPromises()
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    expect(document.activeElement).toBe(details.element)
    wrapper.unmount()
  })

  it('chained auto-arrivals (stops < 30 m apart) show each sheet in turn', async () => {
    const close = JSON.parse(JSON.stringify(ROUTE))
    // s2 ~10 m from s1: one fix reaches both.
    close.stops[1].heritage_item.location = { type: 'Point', coordinates: [-78.65, -1.67009] }
    getRoute.mockImplementation(async () => ({ data: close }))
    const wrapper = mount(RouteWalkView, { global: { stubs }, attachTo: document.body })
    await flushPromises()
    geoOk!({ coords: { longitude: -78.65, latitude: -1.670045, accuracy: 5 } } as GeolocationPosition)
    await flushPromises()
    expect(wrapper.find('[data-testid="walk-progress"]').text()).toContain('2/2')
    expect(wrapper.find('[role="dialog"] h2').text()).toBe('Catedral')
    await wrapper.find('[data-action="close-sheet"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="dialog"] h2').text()).toBe('Parque Maldonado')
    await wrapper.find('[data-action="close-sheet"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    wrapper.unmount()
  })
})

describe('walk progress and the session', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    sessionStorage.clear()
  })

  it('logout clears every walk; sign-in keeps only that user\'s', () => {
    const auth = useAuthStore()
    sessionStorage.setItem('hp_walk:7:r1', '{}')
    sessionStorage.setItem('hp_walk:8:r1', '{}')
    sessionStorage.setItem('hp_walk:anon:r1', '{}')
    auth.setAuth('tok', { id: 7 })
    expect(sessionStorage.getItem('hp_walk:7:r1')).toBe('{}')
    expect(sessionStorage.getItem('hp_walk:8:r1')).toBeNull()
    expect(sessionStorage.getItem('hp_walk:anon:r1')).toBeNull()
    auth.expireSession()
    expect(sessionStorage.getItem('hp_walk:7:r1')).toBe('{}')
    auth.setAuth('tok2', { id: 7 })
    auth.logout()
    expect(sessionStorage.getItem('hp_walk:7:r1')).toBeNull()
  })
})

describe('RouteWalkView — one live message per arrival (F4 review #10)', () => {
  const stubs = { RouteMap: true, RouterLink: { props: ['to'], template: '<a :href="to"><slot /></a>' } }
  beforeEach(() => {
    setActivePinia(createPinia())
    sessionStorage.clear()
    getRoute.mockReset()
    getRoute.mockImplementation(async () => ({ data: JSON.parse(JSON.stringify(ROUTE)) }))
    Object.defineProperty(navigator, 'wakeLock', { configurable: true, value: { request: vi.fn(async () => ({ release: vi.fn(async () => undefined), addEventListener: vi.fn() })) } })
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { watchPosition: vi.fn(() => 1), clearWatch: vi.fn() } })
  })

  it('the arrival sheet speaks first (focused dialog); the live region waits until it closes', async () => {
    const wrapper = mount(RouteWalkView, { global: { stubs }, attachTo: document.body })
    await flushPromises()
    await wrapper.find('[data-action="arrived"]').trigger('click')
    await flushPromises()
    const dialog = wrapper.get('[role="dialog"]')
    expect(document.activeElement).toBe(dialog.element)
    expect(dialog.attributes('aria-describedby')).toBe('walk-sheet-arrived')
    // Not three voices at once: nothing in the live region while the sheet is read.
    expect(wrapper.get('[data-testid="walk-live"]').text()).toBe('')
    await wrapper.find('[data-action="close-sheet"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="walk-live"]').text()).toContain('Parque Maldonado')
    wrapper.unmount()
  })
})
