import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { ref } from 'vue'

const backing = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (key: string) => backing.get(key) ?? null,
  setItem: (key: string, value: string) => void backing.set(key, String(value)),
  removeItem: (key: string) => void backing.delete(key),
  clear: () => backing.clear(),
})

const questionGet = vi.fn()
const questionList = vi.fn()
const vizListAll = vi.fn()
const storyList = vi.fn()
vi.mock('@/services/inquiry', () => ({
  questionService: { get: (...a: unknown[]) => questionGet(...a), list: (...a: unknown[]) => questionList(...a) },
  visualizationService: { listAll: (...a: unknown[]) => vizListAll(...a) },
  storyService: { list: (...a: unknown[]) => storyList(...a) },
}))
const routeState = { params: { id: 'q1', citySlug: 'riobamba' } as Record<string, string>, query: {}, fullPath: '/riobamba/preguntas/q1' }
vi.mock('vue-router', () => ({
  useRoute: () => routeState,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}))
vi.mock('@/composables/useCityPath', () => ({
  useCityPath: () => ({
    citySegment: ref('riobamba'),
    cityPath: (p = '') => `/riobamba${p}`,
    cityPathFor: (slug: string | null, p = '') => `/${slug || 'riobamba'}${p}`,
  }),
}))
vi.mock('@/composables/useInquiryAi', () => ({ useInquiryAi: () => ({ show: ref(false), refresh: vi.fn(async () => undefined) }) }))
vi.mock('@/composables/useResearchRole', () => ({ useResearchRole: () => ({ canSeeTeamArea: ref(false) }) }))

import QuestionDetailView from '@/views/inquiry/QuestionDetailView.vue'
import QuestionListView from '@/views/inquiry/QuestionListView.vue'

const stubs = { VizCard: { props: ['visualization'], template: '<div data-testid="viz-card">{{ visualization.title }}</div>' }, VizBuilder: true, ResearchAssistBox: true, QuestionForm: true }

const question = (city: string) => ({
  id: 'q1', city, compare_cities: [], title: 'Pregunta', description: '', group: null, status: 'open', visibility: 'public',
  author: { name: 'Ana' }, is_mine: false, visualization_count: 1, story_count: 0,
})

/** A promise resolved from outside (to order responses). */
function deferred<T>() {
  let resolve!: (v: T) => void
  let reject!: (e: unknown) => void
  const promise = new Promise<T>((res, rej) => ((resolve = res), (reject = rej)))
  return { promise, resolve, reject }
}

beforeEach(() => {
  setActivePinia(createPinia())
  questionGet.mockReset()
  questionList.mockReset()
  vizListAll.mockReset()
  storyList.mockReset()
})

describe('QuestionDetailView', () => {
  it("lists visualizations and stories in the question's own city (cross-city deep link)", async () => {
    routeState.params = { id: 'q1', citySlug: 'riobamba' }
    questionGet.mockResolvedValue(question('tarragona'))
    vizListAll.mockResolvedValue([{ id: 'v1', title: 'Anfiteatros' }])
    storyList.mockResolvedValue({ count: 0, results: [] })
    const w = mount(QuestionDetailView, { global: { stubs } })
    await flushPromises()
    expect(vizListAll).toHaveBeenCalledWith({ question: 'q1', city: 'tarragona' })
    expect(storyList).toHaveBeenCalledWith({ question: 'q1', city: 'tarragona' })
    expect(w.find('[data-testid="viz-card"]').text()).toBe('Anfiteatros')
  })
})

describe('QuestionListView', () => {
  const story = (id: string) => ({ id, city: 'riobamba', title: `Historia ${id}`, summary: '', status: 'published', author: { name: 'Ana' }, published_at: null })
  const q = (id: string) => ({ ...question('riobamba'), id, title: `Pregunta ${id}` })

  it('a late answer for the previous tab does not overwrite the list or the count', async () => {
    const slow = deferred<unknown>()
    questionList.mockReturnValueOnce(slow.promise)
    storyList.mockResolvedValue({ count: 1, results: [story('s1')] })
    const w = mount(QuestionListView, { global: { stubs } })
    await flushPromises()
    await w.findAll('button').find((b) => b.text() === 'Historias')!.trigger('click')
    await flushPromises()
    slow.resolve({ count: 50, results: [q('a'), q('b')] })
    await flushPromises()
    expect(w.text()).toContain('Historia s1')
    expect(w.text()).not.toContain('Pregunta a')
    // count is still the stories' one: nothing more to load.
    expect(w.findAll('button').some((b) => b.text() === 'Cargar más')).toBe(false)
  })

  it('a failed "load more" keeps the loaded list and offers a retry', async () => {
    questionList.mockResolvedValueOnce({ count: 3, results: [q('a')] })
    questionList.mockRejectedValueOnce({ response: { status: 500, data: {} } })
    const w = mount(QuestionListView, { global: { stubs } })
    await flushPromises()
    expect(w.text()).toContain('Pregunta a')
    await w.findAll('button').find((b) => b.text() === 'Cargar más')!.trigger('click')
    await flushPromises()
    expect(w.text()).toContain('Pregunta a')
    expect(w.find('[data-testid="load-more-error"]').exists()).toBe(true)
    questionList.mockResolvedValueOnce({ count: 3, results: [q('b'), q('c')] })
    await w.findAll('button').find((b) => b.text() === 'Reintentar')!.trigger('click')
    await flushPromises()
    expect(w.text()).toContain('Pregunta c')
    expect(w.find('[data-testid="load-more-error"]').exists()).toBe(false)
    expect(questionList).toHaveBeenLastCalledWith({ mine: false, page: 2 })
  })
})
