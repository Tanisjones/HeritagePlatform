import { describe, it, expect, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

/**
 * The "Diseñar con IA" calls to action on /teach and /teach/plans appear only
 * when the AI actually answers (GET /ai/status/), like the editor hint does.
 */
const ai = vi.hoisted(() => ({ available: true, refresh: vi.fn() }))
vi.mock('@/services/aiAvailability', async () => {
  const { computed } = await import('vue')
  return {
    useAIAvailability: () => ({
      isAvailable: computed(() => ai.available),
      isKnown: computed(() => true),
      refresh: ai.refresh,
      markUnavailable: vi.fn(),
    }),
  }
})
const empty = async () => ({ data: [] })
vi.mock('@/services/api', () => ({
  routeService: { list: empty },
  teacherService: { downloadRoutePackage: vi.fn() },
  lessonPlanService: { list: empty },
  educationService: { listLom: empty },
  curriculumService: { list: empty },
  ALL_CITIES: '__all__',
  default: {},
}))
vi.mock('@/stores/city', () => ({
  useCityStore: () => ({ activeCitySlug: 'riobamba', cities: [], loaded: true, load: vi.fn() }),
}))
vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn() }),
  useRoute: () => ({ params: {}, query: {} }),
  RouterLink: { props: ['to'], template: '<a :data-to="JSON.stringify(to)"><slot /></a>' },
}))
vi.mock('@/composables/useDialogs', () => ({
  useToast: () => ({ success: vi.fn(), error: vi.fn() }),
  useConfirm: () => ({ confirm: vi.fn() }),
}))

const stubs = { RouterLink: { props: ['to'], template: '<a :data-to="JSON.stringify(to)"><slot /></a>' }, AssignLessonDialog: true }
const designerLinks = (w: ReturnType<typeof mount>) =>
  w.findAll('a').filter((a) => (a.attributes('data-to') || '').includes('unit-designer'))

describe('designer CTAs follow AI availability', () => {
  it.each([
    ['TeacherResourcesView', () => import('@/views/education/TeacherResourcesView.vue')],
    ['LessonPlanListView', () => import('@/views/education/LessonPlanListView.vue')],
  ])('%s', async (_name, load) => {
    const { default: View } = await load()
    ai.available = true
    ai.refresh.mockClear()
    const w = mount(View, { global: { stubs } })
    await flushPromises()
    expect(ai.refresh).toHaveBeenCalled()
    expect(designerLinks(w).length).toBeGreaterThan(0)
    w.unmount()

    ai.available = false
    const off = mount(View, { global: { stubs } })
    await flushPromises()
    expect(designerLinks(off)).toHaveLength(0)
    off.unmount()
  })
})
