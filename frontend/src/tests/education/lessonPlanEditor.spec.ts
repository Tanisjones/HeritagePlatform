import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

// F4 review #9 — the lesson-plan editor: standards only for the plan's
// country (and no stale answers), keyboard reorder keeps focus and says where
// the activity went, and the AI alignment works on the saved version.
const backing = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (k: string) => backing.get(k) ?? null,
  setItem: (k: string, v: string) => void backing.set(k, String(v)),
  removeItem: (k: string) => void backing.delete(k),
  clear: () => backing.clear(),
})

const PLAN = {
  id: 'p1', title: 'Plan', summary: '', subject: '', grade_level: '', audience: '', curriculum_alignment: '',
  pedagogical_approach: '', license: 'CC-BY-SA-4.0', status: 'draft', visibility: 'private', objectives: [],
  standards: [], related_route: null, city: { slug: 'tarragona' },
  activities: [
    { id: 'a1', order: 0, title: 'Primera', activity_type: 'explore', kind: 'content' },
    { id: 'a2', order: 1, title: 'Segunda', activity_type: 'explore', kind: 'content' },
    { id: 'a3', order: 2, title: 'Tercera', activity_type: 'explore', kind: 'content' },
  ],
}
const standards = vi.fn()
vi.mock('@/services/api', () => ({
  lessonPlanService: { get: vi.fn(async () => ({ data: JSON.parse(JSON.stringify(PLAN)) })) },
  aiService: {},
  curriculumService: { standards: (...a: unknown[]) => standards(...a), align: vi.fn() },
  routeService: { get: vi.fn() },
}))
vi.mock('@/services/learning', () => ({ activityQuestionService: {}, learningLookupService: { openCampaigns: vi.fn(async () => []) } }))
vi.mock('@/services/inquiry', () => ({ visualizationService: { listAll: vi.fn(async () => []) } }))
vi.mock('@/services/aiAvailability', async () => {
  const { ref } = await import('vue')
  return { useAIAvailability: () => ({ isAvailable: ref(true), refresh: vi.fn(), markUnavailable: vi.fn() }) }
})
vi.mock('@/stores/city', () => ({
  useCityStore: () => ({
    // Browsing Riobamba (EC) while editing a Tarragona (ES) plan.
    activeCity: { slug: 'riobamba', country: 'EC' },
    cities: [{ slug: 'riobamba', country: 'EC' }, { slug: 'tarragona', country: 'ES' }],
  }),
}))
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { id: 'p1' }, query: {} }),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}))
vi.mock('@/composables/useCityPath', async () => {
  const { ref } = await import('vue')
  return { useCityPath: () => ({ citySegment: ref('tarragona'), cityPath: (p: string) => p, cityPathFor: (_s: string, p: string) => p }) }
})

import LessonPlanEditView from '@/views/education/LessonPlanEditView.vue'

const stubs = {
  ActivityContentPicker: true, ActivityQuestionEditor: true, PackageExportDialog: true, PlanExportMenu: true,
  AiActionButton: true, AiBadge: true,
}

let wrapper: VueWrapper | null = null
async function mountEditor() {
  wrapper = mount(LessonPlanEditView, { global: { stubs }, attachTo: document.body })
  await flushPromises()
  return wrapper
}

describe('LessonPlanEditView', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    standards.mockReset()
    standards.mockResolvedValue({ data: [{ id: 's1', code: 'CE1', description: 'Patrimonio', subject: 'Historia', grade_level: 'ESO', country: 'ES' }] })
    wrapper?.unmount()
    wrapper = null
  })

  it('loads standards only for the PLAN’s country, once it is known', async () => {
    await mountEditor()
    expect(standards).toHaveBeenCalledTimes(1)
    expect(standards).toHaveBeenCalledWith({ country: 'ES' })
  })

  it('ignores a stale standards answer that lands after a newer one', async () => {
    let resolveOld!: (v: unknown) => void
    standards
      .mockReset()
      .mockReturnValueOnce(new Promise((r) => { resolveOld = r }))
      .mockResolvedValue({ data: [{ id: 'es-new', code: 'NEW', description: 'Nuevo', country: 'ES' }] })
    const w = await mountEditor()
    // A second load (e.g. the AI alignment found an unknown standard).
    await (w.vm as unknown as { loadStandards: () => Promise<void> }).loadStandards()
    resolveOld({ data: [{ id: 'old', code: 'OLD', description: 'Viejo', country: 'EC' }] })
    await flushPromises()
    expect(w.text()).toContain('NEW')
    expect(w.text()).not.toContain('OLD')
  })

  it('moves an activity with the keyboard: focus follows it and the move is announced', async () => {
    const w = await mountEditor()
    const titles = () => w.findAll('input[aria-label="Título de la actividad"]').map((i) => (i.element as HTMLInputElement).value)
    const down = w.findAll('[data-move="down"]')[0]!
    ;(down.element as HTMLElement).focus()
    await down.trigger('click')
    await flushPromises()
    expect(titles()).toEqual(['Segunda', 'Primera', 'Tercera'])
    // Still on the moved activity's "down" arrow (now activity 2).
    expect(document.activeElement?.getAttribute('aria-label')).toBe('Bajar la actividad 2')
    expect(w.get('[data-testid="activity-move-live"]').text()).toBe('Actividad movida a la posición 2 de 3')
    // Reaching the end: "down" is disabled, focus goes to its "up".
    await w.findAll('[data-move="down"]')[1]!.trigger('click')
    await flushPromises()
    expect(titles()).toEqual(['Segunda', 'Tercera', 'Primera'])
    expect(document.activeElement?.getAttribute('aria-label')).toBe('Subir la actividad 3')
    expect(w.get('[data-testid="activity-move-live"]').text()).toBe('Actividad movida a la posición 3 de 3')
  })

  it('the AI alignment says it uses the saved version and is disabled with unsaved changes', async () => {
    const w = await mountEditor()
    expect(w.get('[data-testid="align-ai-saved"]').text()).toMatch(/última versión guardada/)
    expect(w.get('[data-testid="align-ai-button"]').attributes('disabled')).toBeUndefined()
    await w.findAll('[data-move="down"]')[0]!.trigger('click')
    await flushPromises()
    expect(w.get('[data-testid="align-ai-saved"]').text()).toMatch(/cambios sin guardar/)
    expect(w.get('[data-testid="align-ai-button"]').attributes('disabled')).toBeDefined()
  })
})
