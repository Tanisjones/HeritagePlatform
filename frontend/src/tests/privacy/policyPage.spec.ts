import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const policy = vi.hoisted(() => ({
  version: '1.0',
  updated_at: '2026-10-01',
  controller: { name: 'Plataforma de Patrimonio', contact_email: 'privacidad@example.test' },
  sections: [
    { id: 'quien', title: 'Quién trata tus datos', body_markdown: 'Texto con **negrita** y [un enlace](https://example.test/a).\n\n- uno\n- dos' },
    { id: 'xss', title: 'Seguridad', body_markdown: '<img src=x onerror=alert(1)> [malo](javascript:alert(1))' },
    { id: 'derechos', title: 'Tus derechos', body_markdown: '1. Acceso\n2. Supresión' },
  ],
}))
vi.mock('@/services/api', () => ({ default: { get: vi.fn(async () => ({ data: policy })), post: vi.fn() } }))

import PrivacyPolicyView from '@/views/legal/PrivacyPolicyView.vue'
import { parseSafeMarkdown, safeHref } from '@/utils/safeMarkdown'

describe('privacy policy page', () => {
  it('renders the server sections as safe markup (no HTML injection, no javascript: links)', async () => {
    const w = mount(PrivacyPolicyView, { global: { stubs: { RouterLink: { template: '<a><slot /></a>' } } } })
    await flushPromises()
    expect(w.get('h1').text()).toBe('Política de privacidad')
    expect(w.findAll('section h2').map((h) => h.text())).toEqual(['Quién trata tus datos', 'Seguridad', 'Tus derechos'])
    expect(w.get('strong').text()).toBe('negrita')
    expect(w.get('a[href="https://example.test/a"]').text()).toBe('un enlace')
    expect(w.find('img').exists()).toBe(false)
    expect(w.text()).toContain('<img src=x onerror=alert(1)>')
    expect(w.find('a[href^="javascript"]').exists()).toBe(false)
    expect(w.find('a[href="mailto:privacidad@example.test"]').exists()).toBe(true)
    expect(w.findAll('ol li').length).toBeGreaterThanOrEqual(2)
  })

  it('only allows http(s) and mailto links', () => {
    expect(safeHref('javascript:alert(1)')).toBeNull()
    expect(safeHref('data:text/html,x')).toBeNull()
    expect(safeHref('mailto:a@b.c')).toBe('mailto:a@b.c')
    expect(parseSafeMarkdown('[x](javascript:void(0))')[0]).toEqual({ kind: 'p', inline: [{ text: '[x](javascript:void(0))' }] })
  })
})

describe('privacy policy page — dates and empty controller (F4 review #10)', () => {
  it('shows a YYYY-MM-DD date as that calendar day, whatever the timezone', async () => {
    const tz = process.env.TZ
    process.env.TZ = 'America/Guayaquil' // UTC-5: a UTC parse would show 30 September
    try {
      const { parsePolicyDate } = await import('@/services/privacy')
      const d = parsePolicyDate('2026-10-01')!
      expect([d.getFullYear(), d.getMonth(), d.getDate()]).toEqual([2026, 9, 1])
      expect(parsePolicyDate('nope')).toBeNull()
      const w = mount(PrivacyPolicyView, { global: { stubs: { RouterLink: { template: '<a><slot /></a>' } } } })
      await flushPromises()
      expect(w.get('[data-testid="privacy-meta"]').text()).toContain('1 de octubre de 2026')
    } finally {
      process.env.TZ = tz
    }
  })

  it('hides "Responsable del tratamiento" when the controller is empty, with a neutral line', async () => {
    const { resetPrivacyPolicyCache } = await import('@/services/privacy')
    const saved = { ...policy.controller }
    policy.controller = { name: '', contact_email: '' }
    resetPrivacyPolicyCache()
    try {
      const w = mount(PrivacyPolicyView, { global: { stubs: { RouterLink: { template: '<a><slot /></a>' } } } })
      await flushPromises()
      const line = w.get('[data-testid="privacy-controller"]').text()
      expect(line).not.toContain('Responsable del tratamiento')
      expect(line).toContain('Tus datos')
      expect(w.find('a[href^="mailto:"]').exists()).toBe(false)

      const { default: AccessibilityView } = await import('@/views/legal/AccessibilityView.vue')
      const a = mount(AccessibilityView)
      await flushPromises()
      expect(a.get('[data-testid="a11y-contact"]').text()).toContain('Todavía no hay una dirección de contacto')
      expect(a.find('a[href^="mailto:"]').exists()).toBe(false)
    } finally {
      policy.controller = saved
      resetPrivacyPolicyCache()
    }
  })
})
