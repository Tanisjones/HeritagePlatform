import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const UUID = '0123abcd-0123-4567-89ab-0123456789ab'
const dataFn = vi.fn()
const questionGet = vi.fn()
vi.mock('@/services/inquiry', () => ({
  visualizationService: { data: (...a: unknown[]) => dataFn(...a) },
  questionService: { get: (...a: unknown[]) => questionGet(...a) },
}))
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { id: UUID } }),
  useRouter: () => ({ push: vi.fn(), resolve: (p: string) => ({ href: p }) }),
}))
vi.mock('@/composables/useCityPath', () => ({
  useCityPath: () => ({ cityPathFor: (slug: string | null, p = '') => `/${slug || 'riobamba'}${p}` }),
}))

import VizEmbedView from '@/views/inquiry/VizEmbedView.vue'

const viz = (question: string | null) => ({
  visualization: { id: UUID, title: 'Fichas', description: '', city: 'tarragona', question, author: { name: 'Ana' }, spec: { source: 'heritage_items', chart: 'table' } },
  data: { kind: 'rows', dims: [{ key: 'c', label: 'C' }], measure: 'count', rows: [['A', 1]], truncated: false, notes: [] },
})

beforeEach(() => {
  dataFn.mockReset()
  questionGet.mockReset()
})

describe('VizEmbedView', () => {
  it('a missing visualization reads "no disponible", without a retry button', async () => {
    dataFn.mockRejectedValue({ response: { status: 404, data: {} } })
    const w = mount(VizEmbedView)
    await flushPromises()
    expect(w.find('[data-testid="viz-embed-unavailable"]').text()).toBe('Esta visualización no está disponible.')
    expect(w.find('button').exists()).toBe(false)
  })

  it('links the source to the question only when the question is public', async () => {
    dataFn.mockResolvedValue(viz('q1'))
    questionGet.mockResolvedValue({ id: 'q1', visibility: 'public' })
    const w = mount(VizEmbedView)
    await flushPromises()
    expect(questionGet).toHaveBeenCalledWith('q1')
    expect(w.find('[data-testid="viz-embed-source"]').attributes('href')).toBe(`${window.location.origin}/tarragona/preguntas/q1`)
  })

  it('falls back to the city home for a private or unreadable question', async () => {
    dataFn.mockResolvedValue(viz('q1'))
    questionGet.mockResolvedValue({ id: 'q1', visibility: 'group' })
    const w = mount(VizEmbedView)
    await flushPromises()
    expect(w.find('[data-testid="viz-embed-source"]').attributes('href')).toBe(`${window.location.origin}/tarragona`)

    questionGet.mockRejectedValue({ response: { status: 404 } })
    const w2 = mount(VizEmbedView)
    await flushPromises()
    expect(w2.find('[data-testid="viz-embed-source"]').attributes('href')).toBe(`${window.location.origin}/tarragona`)
  })
})
