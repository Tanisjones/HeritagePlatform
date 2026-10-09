import { afterEach, describe, expect, it } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { defineComponent, h, onMounted, ref } from 'vue'
import { RouterLink, RouterView, createMemoryHistory, createRouter, type Router } from 'vue-router'
import { markInPlaceNavigation, useRouteAnnouncer } from '@/composables/useRouteAnnouncer'

// F4 review #6 — late h1s, focus the user placed, in-place replaces and the
// account hub tabs. The policy: focus moves to the h1 OR the live region
// speaks, never both.
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms))

const Page = (title: string) => defineComponent({ render: () => h('section', [h('h1', title), h('a', { href: '#x', 'data-testid': 'in-page' }, 'enlace')]) })
const Slow = (title: string, delay: number) =>
  defineComponent({
    setup() {
      const ready = ref(false)
      onMounted(() => setTimeout(() => (ready.value = true), delay))
      return () => h('section', ready.value ? [h('h1', title)] : [h('p', 'Cargando…')])
    },
  })
const Editor = defineComponent({ render: () => h('section', [h('h1', 'Editor'), h('input', { 'data-testid': 'field' })]) })
const Hub = defineComponent({
  render: () =>
    h('section', [
      h('h1', 'Mi cuenta'),
      h(RouterLink, { to: '/hub', 'data-testid': 'tab-activity' }, () => 'Actividad'),
      h(RouterLink, { to: '/hub/perfil', 'data-testid': 'tab-profile' }, () => 'Perfil'),
      h(RouterView),
    ]),
})

let wrapper: VueWrapper | null = null
let router: Router

async function mountHarness(start = '/uno') {
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/uno', component: Page('Uno') },
      { path: '/lento', component: Slow('Lento', 300) },
      { path: '/vacio', component: defineComponent({ render: () => h('p', 'sin título') }) },
      { path: '/nuevo', component: Editor },
      { path: '/:id/editar', component: Editor },
      {
        path: '/hub',
        component: Hub,
        meta: { tabGroup: 'hub' },
        children: [
          { path: '', component: defineComponent({ render: () => h('p', 'actividad') }), meta: { titleKey: 'tabs.activity' } },
          { path: 'perfil', component: defineComponent({ render: () => h('p', 'perfil') }), meta: { titleKey: 'tabs.profile' } },
        ],
      },
    ],
  })
  await router.push(start)
  await router.isReady()
  const Shell = defineComponent({
    setup() {
      const { announcement } = useRouteAnnouncer(router, {
        brand: () => 'Marca',
        message: (title) => `Cargada: ${title}`,
        translate: (key) => ({ 'tabs.activity': 'Actividad', 'tabs.profile': 'Perfil' })[key] ?? key,
        timeoutMs: 1000,
      })
      return () =>
        h('div', [
          h('header', [h('button', { 'data-testid': 'header-btn' }, 'Menú'), h(RouterLink, { to: '/uno', 'data-testid': 'header-link' }, () => 'Uno')]),
          h('main', { id: 'main', tabindex: '-1' }, [h(RouterView)]),
          h('p', { 'data-testid': 'live', 'aria-live': 'polite' }, announcement.value),
        ])
    },
  })
  wrapper = mount(Shell, { global: { plugins: [router] }, attachTo: document.body })
  await flushPromises()
  await wait(10)
  return wrapper
}

const live = () => wrapper!.get('[data-testid="live"]').text()

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

describe('route announcer', () => {
  it('a late h1 still sets the title and gets focus — and focus is the only signal', async () => {
    await mountHarness()
    await router.push('/lento')
    await flushPromises()
    await wait(100)
    expect(document.querySelector('main h1')).toBeNull()
    await wait(300)
    const h1 = document.querySelector('main h1') as HTMLElement
    expect(document.title).toBe('Lento · Marca')
    expect(document.activeElement).toBe(h1)
    await wait(80)
    expect(live()).toBe('') // focus already reads it: no double announcement
  })

  it('never steals focus the user placed while the page was loading; announces instead', async () => {
    await mountHarness()
    await router.push('/lento')
    await flushPromises()
    const btn = document.querySelector<HTMLElement>('[data-testid="header-btn"]')!
    btn.focus()
    await wait(450)
    expect(document.title).toBe('Lento · Marca')
    expect(document.activeElement).toBe(btn)
    expect(live()).toBe('Cargada: Lento · Marca')
  })

  it('moves focus when it is still on the header link that triggered the navigation', async () => {
    await mountHarness('/lento')
    await wait(350)
    const link = document.querySelector<HTMLElement>('[data-testid="header-link"]')!
    link.focus()
    await router.push('/uno')
    await flushPromises()
    await wait(20)
    expect(document.activeElement?.textContent).toBe('Uno')
  })

  it('falls back to <main> when no h1 ever appears', async () => {
    await mountHarness()
    await router.push('/vacio')
    await flushPromises()
    await wait(1100)
    expect(document.activeElement).toBe(document.getElementById('main'))
    expect(document.title).toBe('Marca')
  })

  it('a replace marked in-place (/nuevo → /:id/editar) is not a page change', async () => {
    await mountHarness('/nuevo')
    const field = document.querySelector<HTMLInputElement>('[data-testid="field"]')!
    field.focus()
    markInPlaceNavigation()
    await router.replace('/42/editar')
    await flushPromises()
    await wait(80)
    expect(document.activeElement).toBe(document.querySelector('[data-testid="field"]'))
    expect(live()).toBe('')
  })

  it('account hub tabs: distinct titles, tab switches keep focus on the tab and announce it', async () => {
    await mountHarness('/hub')
    expect(document.title).toBe('Actividad · Mi cuenta · Marca')
    const tab = document.querySelector<HTMLElement>('[data-testid="tab-profile"]')!
    tab.focus()
    await router.push('/hub/perfil')
    await flushPromises()
    await wait(80)
    expect(document.title).toBe('Perfil · Mi cuenta · Marca')
    expect(document.activeElement).toBe(tab)
    expect(live()).toBe('Cargada: Perfil · Mi cuenta · Marca')
  })

  it('stays quiet while a modal dialog owns focus', async () => {
    await mountHarness()
    const dialog = document.createElement('div')
    dialog.setAttribute('role', 'dialog')
    dialog.setAttribute('aria-modal', 'true')
    dialog.tabIndex = -1
    document.body.appendChild(dialog)
    await router.push('/lento')
    await flushPromises()
    dialog.focus()
    await wait(450)
    expect(document.activeElement).toBe(dialog)
    expect(live()).toBe('')
    dialog.remove()
  })
})
