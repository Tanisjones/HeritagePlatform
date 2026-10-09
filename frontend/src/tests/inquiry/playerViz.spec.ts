import { describe, it, expect, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const play = vi.fn()
const start = vi.fn()
vi.mock('@/services/learning', () => ({
  playService: { get: (...a: unknown[]) => play(...a) },
  attemptService: {
    start: (...a: unknown[]) => start(...a),
    answers: vi.fn().mockResolvedValue({ data: [] }),
    answer: vi.fn(),
    progress: vi.fn(),
    complete: vi.fn(),
  },
  learningLookupService: { heritageItem: vi.fn() },
}))
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { citySlug: 'riobamba', id: 'plan-1' }, query: {} }),
}))
vi.mock('@/composables/useCityPath', () => ({
  useCityPath: () => ({ cityPathFor: (slug: string | null, p = '') => `/${slug || 'riobamba'}${p}` }),
}))
vi.mock('@/components/inquiry/VizRenderer.vue', () => ({
  default: {
    name: 'VizRenderer',
    props: ['visualizationId', 'title', 'citySlug'],
    template: '<div data-testid="viz-renderer-stub">{{ visualizationId }}|{{ citySlug }}</div>',
  },
}))

import LessonPlayerView from '@/views/learning/LessonPlayerView.vue'

describe('LessonPlayerView — data visualization activities', () => {
  it('renders the activity visualization live', async () => {
    play.mockResolvedValue({
      data: {
        id: 'plan-1',
        title: 'Datos de Riobamba',
        summary: '',
        objectives: [],
        status: 'published',
        visibility: 'public',
        city: { slug: 'riobamba', name: 'Riobamba' },
        activities: [
          {
            id: 'act-viz', order: 0, title: 'Mira los siglos', activity_type: 'explore', kind: 'content',
            instructions: '<p>¿Qué siglo domina?</p>', visualization: 'viz-1', visualization_title: 'Fichas por siglo',
          },
        ],
        my_attempts: [],
        my_assignments: [],
      },
    })
    start.mockResolvedValue({
      data: { id: 'att-1', lesson: 'plan-1', assignment: null, status: 'in_progress', completed_activities: [], score: null, max_score: null, pending_review: 0, started_at: '', completed_at: null },
    })
    const w = mount(LessonPlayerView)
    await flushPromises()
    await w.findAll('button').find((b) => b.text() === 'Empezar')!.trigger('click')
    await flushPromises()

    const section = w.find('[data-testid="player-viz"]')
    expect(section.exists()).toBe(true)
    expect(section.text()).toContain('Fichas por siglo')
    expect(section.find('[data-testid="viz-renderer-stub"]').text()).toBe('viz-1|riobamba')
  })
})
