import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import AnnotationItem from '@/components/annotations/AnnotationItem.vue'

// The API no longer returns user_email on annotations: show the display name.
describe('AnnotationItem author', () => {
  const base = { id: 'a1', heritage_item: 'h1', content: 'Hola', created_at: '2026-01-02T10:00:00Z', updated_at: '2026-01-02T10:00:00Z' }

  it('shows user_name and never an e-mail address', () => {
    const w = mount(AnnotationItem, { props: { annotation: { ...base, user_name: 'Ana P.' } } })
    expect(w.text()).toContain('Ana P.')
    expect(w.text()).toContain('A')
    expect(w.text()).not.toContain('@')
  })

  it('falls back to a neutral label when the name is missing', () => {
    const w = mount(AnnotationItem, { props: { annotation: { ...base, user_name: null } } })
    expect(w.text()).toContain('Participante')
  })
})
