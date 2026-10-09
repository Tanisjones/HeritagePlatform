import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'

const UUID = '0123abcd-0123-4567-89ab-0123456789ab'

// App.vue's stores and theming, reduced to what its template reads.
const loadUserIfNeeded = vi.fn(() => Promise.resolve())
const refreshUserOnce = vi.fn(() => Promise.resolve())
const cityLoad = vi.fn()
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ loadUserIfNeeded, refreshUserOnce }),
}))
vi.mock('@/stores/city', () => ({ useCityStore: () => ({ load: cityLoad, cities: [], activeCity: null }) }))
vi.mock('@/utils/cityTheme', () => ({ applyCityTheme: vi.fn() }))

// Whether the app runs inside an iframe (the real check reads window.top).
const framing = vi.hoisted(() => ({ framed: false }))
vi.mock('@/utils/framing', async (orig) => ({
  ...(await orig<typeof import('@/utils/framing')>()),
  isFramed: () => framing.framed,
}))

import App from '@/App.vue'

const stubs = {
  AppHeader: { template: '<header data-testid="app-header" />' },
  AppFooter: { template: '<footer data-testid="app-footer" />' },
  BottomTabBar: { template: '<nav data-testid="tab-bar" />' },
  OfflineBanner: true,
  AppDialogHost: true,
}

async function mountAt(path: string) {
  const { default: realRouter } = await import('@/router')
  // Same route meta as the real embed route, with light components.
  const embed = realRouter.getRoutes().find((r) => r.name === 'viz-embed')!
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/embed/viz/:id', name: 'viz-embed', meta: embed.meta, component: { template: '<div data-testid="embed-page" />' } },
      { path: '/login', component: { template: '<form data-testid="login-form" />' } },
      { path: '/:citySlug/preguntas', component: { template: '<div data-testid="questions-page" />' } },
    ],
  })
  await router.push(path)
  await router.isReady()
  const w = mount(App, { global: { plugins: [router], stubs } })
  await flushPromises()
  return w
}

beforeEach(() => {
  framing.framed = false
  loadUserIfNeeded.mockClear()
  refreshUserOnce.mockClear()
  cityLoad.mockClear()
})

describe('embed route', () => {
  it('lives outside the city shell, without chrome, for a visualization UUID only', async () => {
    const { default: router } = await import('@/router')
    const resolved = router.resolve(`/embed/viz/${UUID}`)
    expect(resolved.name).toBe('viz-embed')
    expect(resolved.matched).toHaveLength(1)
    expect(resolved.meta.bare).toBe(true)
    // Same rule as nginx: anything else under /embed is not an embed.
    expect(router.resolve('/embed/viz/abc').name).toBe('not-found')
    expect(router.resolve('/embed/foo').name).toBe('not-found')
    // The city-scoped inquiry pages do live in the shell.
    expect(router.resolve('/riobamba/preguntas/q1').name).toBe('inquiry-question')
    expect(router.resolve('/riobamba/historias/nueva').name).toBe('inquiry-story-new')
    expect(router.resolve('/riobamba/historias/s1').name).toBe('inquiry-story')
  })

  it('renders no header, footer or tab bar on /embed, and makes no app-level calls', async () => {
    const w = await mountAt(`/embed/viz/${UUID}`)
    expect(w.find('[data-testid="embed-page"]').exists()).toBe(true)
    expect(w.find('[data-testid="app-header"]').exists()).toBe(false)
    expect(w.find('[data-testid="app-footer"]').exists()).toBe(false)
    expect(w.find('[data-testid="tab-bar"]').exists()).toBe(false)
    expect(loadUserIfNeeded).not.toHaveBeenCalled()
    expect(refreshUserOnce).not.toHaveBeenCalled()
    expect(cityLoad).not.toHaveBeenCalled()
  })

  it('keeps the chrome (and loads user + cities) on regular pages', async () => {
    const w = await mountAt('/riobamba/preguntas')
    expect(w.find('[data-testid="questions-page"]').exists()).toBe(true)
    expect(w.find('[data-testid="app-header"]').exists()).toBe(true)
    expect(loadUserIfNeeded).toHaveBeenCalled()
    expect(cityLoad).toHaveBeenCalled()
  })
})

describe('framed (iframe) guard', () => {
  it('detects frames, treating an inaccessible parent as framed', async () => {
    const { isFramed: realIsFramed, isEmbedPath } = await vi.importActual<typeof import('@/utils/framing')>('@/utils/framing')
    const w = {} as { self: unknown; top: unknown }
    w.self = w
    w.top = w
    expect(realIsFramed(w)).toBe(false)
    expect(realIsFramed({ self: {}, top: {} })).toBe(true)
    const throwing = { self: {}, get top(): unknown { throw new Error('cross-origin') } }
    expect(realIsFramed(throwing)).toBe(true)
    expect(isEmbedPath(`/embed/viz/${UUID}`)).toBe(true)
    expect(isEmbedPath('/embed/viz/abc')).toBe(false)
  })

  it('renders only an "open the platform" link outside the embed route (no chrome, no login form)', async () => {
    framing.framed = true
    for (const path of ['/login', '/riobamba/preguntas']) {
      const w = await mountAt(path)
      const blocked = w.find('[data-testid="framed-blocked"]')
      expect(blocked.exists()).toBe(true)
      const link = blocked.find('a')
      expect(link.text()).toBe('Abre la plataforma')
      expect(link.attributes('target')).toBe('_top')
      expect(w.find('[data-testid="login-form"]').exists()).toBe(false)
      expect(w.find('[data-testid="questions-page"]').exists()).toBe(false)
      expect(w.find('[data-testid="app-header"]').exists()).toBe(false)
      expect(loadUserIfNeeded).not.toHaveBeenCalled()
      expect(cityLoad).not.toHaveBeenCalled()
      w.unmount()
    }
  })

  it('still renders the viz embed when framed', async () => {
    framing.framed = true
    const w = await mountAt(`/embed/viz/${UUID}`)
    expect(w.find('[data-testid="embed-page"]').exists()).toBe(true)
    expect(w.find('[data-testid="framed-blocked"]').exists()).toBe(false)
  })

  it('the router refuses to leave the embed while framed', async () => {
    framing.framed = true
    const { default: router } = await import('@/router')
    await router.push(`/embed/viz/${UUID}`)
    expect(router.currentRoute.value.name).toBe('viz-embed')
    await router.push('/login')
    expect(router.currentRoute.value.name).toBe('viz-embed')
    await router.push('/riobamba/preguntas')
    expect(router.currentRoute.value.name).toBe('viz-embed')
  })
})
