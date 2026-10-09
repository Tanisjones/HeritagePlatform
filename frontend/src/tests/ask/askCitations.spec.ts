import { describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import {
  answerPlainText,
  hidePartialMarker,
  splitCitations,
  visibleAnswer,
} from '@/utils/askCitations'
import type { AskChatMessage } from '@/types/askHeritage'

vi.mock('@/composables/useCityPath', () => ({
  useCityPath: () => ({
    cityPathFor: (slug: string | null | undefined, path = '') => `/${slug || 'riobamba'}${path}`,
  }),
}))

import AskAnswer from '@/components/ask/AskAnswer.vue'

const A = '3fa85f64-5717-4562-b3fc-2c963f66afa6'
const B = '9b2d1c0e-1111-4222-8333-444455556666'
const FAKE = '00000000-0000-4000-8000-000000000000'

describe('hidePartialMarker', () => {
  it('drops a marker still being typed at the end', () => {
    expect(hidePartialMarker('La catedral [')).toBe('La catedral ')
    expect(hidePartialMarker('La catedral [[')).toBe('La catedral ')
    expect(hidePartialMarker('La catedral [[ite')).toBe('La catedral ')
    expect(hidePartialMarker(`La catedral [[item:${A.slice(0, 10)}`)).toBe('La catedral ')
    expect(hidePartialMarker(`La catedral [[item:${A}]`)).toBe('La catedral ')
  })

  it('keeps complete markers and ordinary brackets', () => {
    expect(hidePartialMarker(`La catedral [[item:${A}]]`)).toBe(`La catedral [[item:${A}]]`)
    expect(hidePartialMarker('Un dato [nota] más')).toBe('Un dato [nota] más')
    expect(hidePartialMarker('Sin marcas')).toBe('Sin marcas')
  })

  it('only applies while streaming', () => {
    expect(visibleAnswer('Texto [[ite', true)).toBe('Texto ')
    expect(visibleAnswer('Texto [[ite', false)).toBe('Texto [[ite')
  })
})

describe('splitCitations', () => {
  const citations = [{ id: A, title: 'Catedral' }, { id: B, title: 'Parque Maldonado' }]

  it('links only verified ids, in citation order', () => {
    const segs = splitCitations(`Se reconstruyó [[item:${A}]] junto al parque [[item:${B}]].`, citations)
    expect(segs).toEqual([
      { kind: 'text', text: 'Se reconstruyó ' },
      { kind: 'cite', id: A, title: 'Catedral', n: 1 },
      { kind: 'text', text: ' junto al parque ' },
      { kind: 'cite', id: B, title: 'Parque Maldonado', n: 2 },
      { kind: 'text', text: '.' },
    ])
  })

  it('drops unknown, draft or malformed markers (no orphan space before punctuation)', () => {
    const segs = splitCitations(`Otra [[item:${FAKE}]]. Y [[item:no-es-uuid]] fin`, citations)
    expect(segs).toEqual([{ kind: 'text', text: 'Otra. Y  fin' }])
  })

  it('matches ids case-insensitively', () => {
    const segs = splitCitations(`X [[item:${A.toUpperCase()}]]`, citations)
    expect(segs[1]).toMatchObject({ kind: 'cite', id: A })
  })

  it('hides every marker before the verified list arrives', () => {
    expect(splitCitations(`X [[item:${A}]] y`, null)).toEqual([{ kind: 'text', text: 'X  y' }])
  })

  it('plain text replaces markers with titles', () => {
    expect(answerPlainText(`La **catedral** [[item:${A}]] y [[item:${FAKE}]]`, citations)).toBe('La catedral Catedral y')
  })
})

function message(over: Partial<AskChatMessage>): AskChatMessage {
  return {
    id: 'm1', role: 'assistant', content: '', statuses: [], citations: null, errorKey: null, pending: false, interrupted: false,
    ...over,
  }
}

describe('AskAnswer', () => {
  it('renders verified citations as links and cards; drops the rest', () => {
    const wrapper = mount(AskAnswer, {
      props: {
        citySlug: 'riobamba',
        message: message({
          content: `La catedral [[item:${A}]] y un invento [[item:${FAKE}]].\n\n- El parque [[item:${B}]]`,
          citations: [{ id: A, title: 'Catedral' }, { id: B, title: 'Parque Maldonado' }],
        }),
      },
      global: { stubs: { RouterLink: { props: ['to'], template: '<a :href="to"><slot /></a>' } } },
    })
    const cites = wrapper.findAll('[data-testid="ask-cite"]')
    expect(cites.map((c) => c.attributes('href'))).toEqual([`/riobamba/heritage/${A}`, `/riobamba/heritage/${B}`])
    expect(wrapper.text()).not.toContain('[[item:')
    expect(wrapper.text()).not.toContain(FAKE)
    const cards = wrapper.find('[data-testid="ask-cards"]').findAll('a')
    expect(cards.map((c) => c.text())).toEqual([expect.stringContaining('Catedral'), expect.stringContaining('Parque Maldonado')])
  })

  it('while streaming shows no links and hides a partial marker', () => {
    const wrapper = mount(AskAnswer, {
      props: {
        citySlug: 'riobamba',
        message: message({ pending: true, content: `La catedral [[item:${A}]] y el parque [[item:9b2d` }),
      },
    })
    expect(wrapper.findAll('[data-testid="ask-cite"]')).toHaveLength(0)
    expect(wrapper.find('[data-testid="ask-cards"]').exists()).toBe(false)
    const text = wrapper.find('[data-testid="ask-answer-text"]').text()
    expect(text).toContain('La catedral')
    expect(text).toContain('y el parque')
    expect(text).not.toContain('[[')
    expect(text).not.toContain('9b2d')
  })
})
