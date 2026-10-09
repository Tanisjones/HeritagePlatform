import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { defineComponent, h, watch } from 'vue'

// F4 review #1 — a non-Spanish browser flipped the locale during the first
// catalog load; the forced refetch cleared `loaded` and the shell rendered
// "catalog error" on every city page. The shell must re-check after any
// in-flight load instead.
const backing = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (key: string) => backing.get(key) ?? null,
  setItem: (key: string, value: string) => void backing.set(key, String(value)),
  removeItem: (key: string) => void backing.delete(key),
  clear: () => backing.clear(),
})

const listMock = vi.fn()
vi.mock('@/services/api', () => ({
  cityService: { list: (...args: unknown[]) => listMock(...args) },
  setRequestCity: vi.fn(),
  CITY_STORAGE_KEY: 'hp_city',
  ALL_CITIES: '__all__',
}))
vi.mock('@/utils/swCache', () => ({ clearApiCache: () => Promise.resolve() }))

import CityShellView from '@/views/CityShellView.vue'
import { useCityStore } from '@/stores/city'

const CITY = {
  id: 1, slug: 'riobamba', name: 'Riobamba', country: 'EC', country_name: 'Ecuador',
  timezone: 'America/Guayaquil', center: { type: 'Point', coordinates: [-78.6, -1.6] },
  default_zoom: 13, default_language: 'es', is_active: true,
}

describe('CityShellView — locale change during the first catalog load', () => {
  it('ends ready (not error) once the newer catalog request lands', async () => {
    setActivePinia(createPinia())
    let resolveFirst!: (v: unknown) => void
    let resolveSecond!: (v: unknown) => void
    listMock
      .mockReturnValueOnce(new Promise((r) => { resolveFirst = r }))
      .mockReturnValueOnce(new Promise((r) => { resolveSecond = r }))
    const Child = defineComponent({ render: () => h('p', { 'data-testid': 'child' }, 'ok') })
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/:citySlug', component: CityShellView, children: [{ path: '', component: Child }] }],
    })
    await router.push('/riobamba')
    await router.isReady()
    const wrapper = mount(CityShellView, { global: { plugins: [router], stubs: { RouterView: Child } } })
    const store = useCityStore()
    // Worst case of App.vue: the catalog lands → the city language flips the
    // locale → watch(locale) forces a refetch before the shell's await resumes.
    let forced: Promise<void> | null = null
    const stop = watch(() => store.loaded, (loaded) => {
      if (loaded && !forced) forced = store.load(true)
    }, { flush: 'sync' })
    resolveFirst({ data: [CITY] })
    await flushPromises()
    expect(forced).not.toBeNull()
    expect(wrapper.find('[data-testid="child"]').exists()).toBe(true)
    resolveSecond({ data: [{ ...CITY, name: 'Riobamba EN' }] })
    await forced
    await flushPromises()
    stop()
    expect(wrapper.find('[data-testid="child"]').exists()).toBe(true)
    expect(store.cities[0]?.name).toBe('Riobamba EN')
  })
})
