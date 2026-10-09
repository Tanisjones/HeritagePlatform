import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'

// App.vue's stores and theming, reduced to what its template reads.
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ loadUserIfNeeded: () => Promise.resolve(), refreshUserOnce: () => Promise.resolve() }),
}))
vi.mock('@/stores/city', () => ({ useCityStore: () => ({ load: vi.fn(), cities: [], activeCity: null }) }))
vi.mock('@/utils/cityTheme', () => ({ applyCityTheme: vi.fn() }))

import App from '@/App.vue'
import { focusPageStart, pageTitleFor, MAIN_ID } from '@/utils/a11y'

const stubs = {
  // A real focusable control in the header, so "first focusable" is meaningful.
  AppHeader: { template: '<header><a href="/" data-testid="brand">Patrimonio</a></header>' },
  AppFooter: { template: '<footer />' },
  BottomTabBar: true,
  OfflineBanner: true,
  AppDialogHost: true,
}

const Page = (title: string) => ({ template: `<section><h1>${title}</h1><a href="#x">enlace</a></section>` })

let wrapper: VueWrapper | null = null
let router: Router

async function mountApp(path = '/uno') {
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/uno', component: Page('Página uno') },
      { path: '/dos', component: Page('Página dos') },
      { path: '/sin-titulo', component: { template: '<p>Sin encabezado</p>' } },
    ],
  })
  await router.push(path)
  await router.isReady()
  wrapper = mount(App, { global: { plugins: [router], stubs }, attachTo: document.body })
  await flushPromises()
  return wrapper
}

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms))

beforeEach(() => {
  document.title = 'Plataforma de Patrimonio'
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

describe('skip link', () => {
  it('is the first focusable element and targets <main id="main" tabindex="-1">', async () => {
    const w = await mountApp()
    const focusables = Array.from(
      document.body.querySelectorAll<HTMLElement>('a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"])'),
    )
    const skip = w.get('[data-testid="skip-link"]')
    expect(focusables[0]).toBe(skip.element)
    expect(skip.text()).toBe('Saltar al contenido')
    expect(skip.attributes('href')).toBe(`#${MAIN_ID}`)
    const main = document.getElementById(MAIN_ID)!
    expect(main.tagName).toBe('MAIN')
    expect(main.getAttribute('tabindex')).toBe('-1')
  })

  it('moves focus to <main> without changing the route', async () => {
    const w = await mountApp()
    await w.get('[data-testid="skip-link"]').trigger('click')
    expect(document.activeElement).toBe(document.getElementById(MAIN_ID))
    expect(router.currentRoute.value.fullPath).toBe('/uno')
  })
})

describe('focus and title after navigation', () => {
  it('gives the first page a title without stealing focus', async () => {
    await mountApp()
    await wait(20)
    expect(document.title).toBe('Página uno · Plataforma de Patrimonio')
    expect(document.activeElement).toBe(document.body)
  })

  it('moves focus to the new h1, updates document.title and announces it', async () => {
    const w = await mountApp()
    await router.push('/dos')
    await flushPromises()
    await wait(80)
    const h1 = document.querySelector('main h1') as HTMLElement
    expect(h1.textContent).toBe('Página dos')
    expect(document.activeElement).toBe(h1)
    expect(h1.getAttribute('tabindex')).toBe('-1')
    expect(document.title).toBe('Página dos · Plataforma de Patrimonio')
    const live = w.get('[data-testid="route-announcer"]')
    expect(live.attributes('aria-live')).toBe('polite')
    expect(live.text()).toBe('Página cargada: Página dos · Plataforma de Patrimonio')
  })

  it('falls back to <main> when the page has no h1', async () => {
    await mountApp()
    await router.push('/sin-titulo')
    await flushPromises()
    await wait(1700) // waitForHeading gives up after 1.5 s
    expect(document.activeElement).toBe(document.getElementById(MAIN_ID))
    expect(document.title).toBe('Plataforma de Patrimonio')
  })

  it('does not move focus on an in-place query change (filters)', async () => {
    await mountApp()
    const link = document.querySelector<HTMLElement>('main a')!
    link.focus()
    await router.push('/uno?q=iglesia')
    await flushPromises()
    await wait(80)
    expect(document.activeElement).toBe(link)
  })
})

describe('a11y helpers', () => {
  it('pageTitleFor joins heading and brand, collapsing whitespace', () => {
    expect(pageTitleFor('  Rutas\n patrimoniales ', 'Plataforma')).toBe('Rutas patrimoniales · Plataforma')
    expect(pageTitleFor('', 'Plataforma')).toBe('Plataforma')
    expect(pageTitleFor('Plataforma', 'Plataforma')).toBe('Plataforma')
  })

  it('focusPageStart prefers the h1 inside main', () => {
    document.body.innerHTML = '<header><h1>Fuera</h1></header><main id="main" tabindex="-1"><h1>Dentro</h1></main>'
    const target = focusPageStart(document)
    expect(target?.textContent).toBe('Dentro')
    expect(document.activeElement).toBe(target)
    document.body.innerHTML = ''
  })
})
