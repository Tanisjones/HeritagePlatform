import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'

// App.vue's stores and theming, reduced to what its template reads.
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ loadUserIfNeeded: () => Promise.resolve(), refreshUserOnce: () => Promise.resolve() }),
}))
vi.mock('@/stores/city', () => ({ useCityStore: () => ({ load: vi.fn(), cities: [], activeCity: null }) }))
vi.mock('@/utils/cityTheme', () => ({ applyCityTheme: vi.fn() }))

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
      { path: '/:citySlug/preguntas', component: { template: '<div data-testid="questions-page" />' } },
    ],
  })
  await router.push(path)
  await router.isReady()
  const w = mount(App, { global: { plugins: [router], stubs } })
  await flushPromises()
  return w
}

describe('embed route', () => {
  it('lives outside the city shell, without chrome', async () => {
    const { default: router } = await import('@/router')
    const resolved = router.resolve('/embed/viz/abc')
    expect(resolved.name).toBe('viz-embed')
    expect(resolved.matched).toHaveLength(1)
    expect(resolved.meta.bare).toBe(true)
    // The city-scoped inquiry pages do live in the shell.
    expect(router.resolve('/riobamba/preguntas/q1').name).toBe('inquiry-question')
    expect(router.resolve('/riobamba/historias/nueva').name).toBe('inquiry-story-new')
    expect(router.resolve('/riobamba/historias/s1').name).toBe('inquiry-story')
  })

  it('renders no header, footer or tab bar on /embed', async () => {
    const w = await mountAt('/embed/viz/abc')
    expect(w.find('[data-testid="embed-page"]').exists()).toBe(true)
    expect(w.find('[data-testid="app-header"]').exists()).toBe(false)
    expect(w.find('[data-testid="app-footer"]').exists()).toBe(false)
    expect(w.find('[data-testid="tab-bar"]').exists()).toBe(false)
  })

  it('keeps the chrome on regular pages', async () => {
    const w = await mountAt('/riobamba/preguntas')
    expect(w.find('[data-testid="questions-page"]').exists()).toBe(true)
    expect(w.find('[data-testid="app-header"]').exists()).toBe(true)
  })
})
