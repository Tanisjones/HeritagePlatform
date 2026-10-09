import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const listLom = vi.fn()
vi.mock('@/services/api', () => ({
  educationService: { listLom: (...args: any[]) => listLom(...args) },
  lessonPlanService: { list: () => Promise.resolve({ data: { results: [] } }) },
  curriculumService: { standards: () => Promise.resolve({ data: [] }) },
  teacherService: {},
}))

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { citySlug: 'riobamba' }, query: {}, fullPath: '/riobamba/learn' }),
}))

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ isAuthenticated: false }),
}))

vi.mock('@/composables/useCityPath', () => ({
  useCityPath: () => ({ cityPath: (p = '') => `/riobamba${p}` }),
}))

import LearnView from '@/views/education/LearnView.vue'

const lom = (id: string, extra: Record<string, unknown> = {}) => ({
  id,
  heritage_item_id: `item-${id}`,
  title: `Recurso ${id}`,
  description: '',
  keywords: 'iglesia, colonial',
  educational: { difficulty: 'easy' },
  ...extra,
})

const page = (results: unknown[], next: string | null, count = results.length) => ({
  data: { count, next, previous: null, results },
})

describe('LearnView catalogue', () => {
  beforeEach(() => {
    listLom.mockReset()
    vi.useFakeTimers()
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('renders comma-separated keywords, links to the item and hides SCORM for guests', async () => {
    listLom.mockResolvedValue(page([lom('1')], null))
    const wrapper = mount(LearnView)
    await flushPromises()

    expect(listLom).toHaveBeenCalledWith({ page: 1 })
    expect(wrapper.text()).toContain('iglesia, colonial')
    expect(wrapper.text()).toContain('Inicia sesión para descargar')
    expect(wrapper.text()).not.toContain('Descargar Paquete SCORM')
  })

  it('sends filters to the server (debounced search, level → difficulty__in) and loads more pages', async () => {
    listLom.mockResolvedValue(page([lom('1')], 'http://api/lom/?page=2', 2))
    const wrapper = mount(LearnView)
    await flushPromises()

    listLom.mockResolvedValueOnce(page([lom('2')], null, 2))
    const loadMore = wrapper.findAll('button').find((b) => b.text() === 'Cargar más')
    await loadMore!.trigger('click')
    await flushPromises()
    expect(listLom).toHaveBeenLastCalledWith({ page: 2 })
    expect(wrapper.findAll('article')).toHaveLength(2)

    listLom.mockResolvedValue(page([lom('3')], null, 1))
    const selects = wrapper.findAll('select')
    await selects[0]!.setValue('beginner') // level
    await flushPromises()
    expect(listLom).toHaveBeenLastCalledWith({ educational__difficulty__in: 'very_easy,easy', page: 1 })
    expect(wrapper.findAll('article')).toHaveLength(1)

    await wrapper.find('input[type="text"]').setValue('catedral')
    expect(listLom).toHaveBeenCalledTimes(3) // not yet: debounced
    vi.advanceTimersByTime(300)
    await flushPromises()
    expect(listLom).toHaveBeenLastCalledWith({
      search: 'catedral',
      educational__difficulty__in: 'very_easy,easy',
      page: 1,
    })
  })
})
