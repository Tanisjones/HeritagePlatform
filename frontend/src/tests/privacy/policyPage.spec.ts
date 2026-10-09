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
