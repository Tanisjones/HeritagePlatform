import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import type { Study } from '@/types/research'
import type { StudyAnalysis, StudyCondition } from '@/types/studyAnalysis'
import { formatMean, formatMeanSd, formatProcess, barWidth, effectMagnitudeKey } from '@/utils/studyAnalysis'

const analysisGet = vi.fn()
const instrumentsList = vi.fn(async () => [] as unknown[])
const conditionList = vi.fn()
const setGroup = vi.fn()
const assign = vi.fn()
const groupsSource = vi.fn()
const unitsSource = vi.fn(async () => [{ id: 'plan-1', title: 'Unidad catedral', city: 'riobamba' }])

vi.mock('@/services/research', () => ({
  studyAnalysisService: { get: (...a: unknown[]) => analysisGet(...a) },
  instrumentService: { list: (...a: unknown[]) => instrumentsList(...(a as [])) },
  studyConditionService: {
    list: (...a: unknown[]) => conditionList(...a),
    create: vi.fn(),
    update: vi.fn(),
    remove: vi.fn(),
    setGroup: (...a: unknown[]) => setGroup(...a),
    assign: (...a: unknown[]) => assign(...a),
  },
  studyArmSourcesService: {
    groups: (...a: unknown[]) => groupsSource(...a),
    units: (...a: unknown[]) => unitsSource(...(a as [])),
  },
}))
vi.mock('@/composables/useDialogs', () => ({
  useConfirm: () => ({ confirm: vi.fn(async () => true) }),
  useToast: () => ({ success: vi.fn(), error: vi.fn() }),
}))

import AnalysisTab from '@/components/research/team/AnalysisTab.vue'
import ConditionsTab from '@/components/research/team/ConditionsTab.vue'

const study = (role: Study['my_role']): Study => ({
  id: 'study-1', title: 'Estudio', research_question: '¿?', description: '', cities: ['riobamba'],
  cities_detail: [{ id: 1, slug: 'riobamba', name: 'Riobamba' }], status: 'active', ethics_reference: '',
  starts_at: null, ends_at: null, join_code: 'ABC', my_role: role, created_at: '', updated_at: '',
})

const cell = (n: number, mean: number | null, sd: number | null = null) => ({ n, mean, sd, too_few: mean === null })

const ANALYSIS: StudyAnalysis = {
  participants: 14,
  min_cell: 5,
  conditions: [
    { id: 'c1', code: 'A', label: 'Ruta guiada', lesson: 'plan-1', groups: [], participants: 6 },
    { id: 'c2', code: 'B', label: 'Aula', lesson: null, groups: [], participants: 6 },
  ],
  unassigned_participants: 2,
  prepost: [
    {
      pre: { id: 'i1', code: 'con-pre', title: 'Conocimiento (pre)' },
      post: { id: 'i2', code: 'con-post', title: 'Conocimiento (post)' },
      overall: { condition: 'Total', pre: cell(14, 40), post: cell(14, 60), gain: cell(14, 20, 8), effect_size_dz: 2.5 },
      by_condition: [
        { condition: 'Aula', pre: cell(6, 42), post: cell(6, 52), gain: cell(6, 10, 5), effect_size_dz: 2 },
        { condition: 'Ruta guiada', pre: cell(6, 38), post: cell(6, 68), gain: cell(6, 30, 6), effect_size_dz: 5 },
        { condition: 'Sin condición', pre: cell(2, null), post: cell(2, null), gain: cell(2, null), effect_size_dz: null },
      ],
      contrast: { a: 'Aula', b: 'Ruta guiada', hedges_g: -3.12, mean_gain_difference: -20 },
    },
  ],
  process: [
    {
      condition: 'Aula', participants: 6, too_few: false,
      statements: { mean: 10, sd: 2, share_any: 100 }, attempted: { mean: 1, sd: 0, share_any: 100 },
      answered: { mean: 5, sd: 1, share_any: 100 }, completed: { mean: 1, sd: 0, share_any: 83 },
      'used-ai': { mean: 0, sd: 0, share_any: 0 }, arrived: { mean: 0, sd: 0, share_any: 0 }, submitted: { mean: 0, sd: 0, share_any: 0 },
    },
    {
      condition: 'Sin condición', participants: 2, too_few: true,
      statements: null, attempted: null, answered: null, completed: null, 'used-ai': null, arrived: null, submitted: null,
    },
  ],
  notes: ['Estadística descriptiva.'],
}

describe('analysis formatting', () => {
  it('suppressed cells read "— (n<5)", never 0', () => {
    expect(formatMean(cell(3, null), 5)).toBe('— (n<5)')
    expect(formatMeanSd(cell(3, null), 5)).toBe('— (n<5)')
    expect(formatProcess(null, 5)).toBe('— (n<5)')
    expect(barWidth(cell(3, null))).toBeNull()
  })

  it('formats means, signed gains and effect sizes', () => {
    expect(formatMean(cell(6, 42.25), 5)).toBe('42,3')
    expect(formatMeanSd(cell(6, 10, 5), 5)).toBe('+10,0 ± 5,0')
    expect(formatMeanSd(cell(6, -2.5, 1), 5)).toBe('-2,5 ± 1,0')
    expect(barWidth(cell(6, 120))).toBe(100)
    expect(effectMagnitudeKey(-0.9)).toBe('studyAnalysis.analysis.magnitude.large')
    expect(effectMagnitudeKey(0.1)).toBe('studyAnalysis.analysis.magnitude.negligible')
  })
})

describe('AnalysisTab', () => {
  beforeEach(() => {
    analysisGet.mockReset()
    instrumentsList.mockClear()
  })

  it('renders the pre/post table with too-few cells, the contrast and the process table', async () => {
    analysisGet.mockResolvedValue(ANALYSIS)
    const wrapper = mount(AnalysisTab, { props: { study: study('researcher') } })
    await flushPromises()
    expect(analysisGet).toHaveBeenCalledWith('study-1', { pre: null, post: null })

    const rows = wrapper.find('[data-testid="an-prepost-table"]').findAll('tbody tr')
    expect(rows).toHaveLength(4) // 3 conditions + total
    const unassigned = rows[2]!.text()
    expect(unassigned).toContain('Sin condición')
    expect(unassigned).toContain('— (n<5)')
    expect(rows[1]!.text()).toContain('+30,0 ± 6,0')
    expect(rows[3]!.text()).toContain('Total')

    const contrast = wrapper.find('[data-testid="an-contrast"]')
    expect(contrast.exists()).toBe(true)
    expect(contrast.text()).toContain('-3,12')
    expect(contrast.text()).toContain('efecto grande')

    expect(wrapper.find('[data-testid="an-too-few"]').text()).toContain('— (n<5)')
    expect(wrapper.find('[data-testid="an-process-table"]').text()).toContain('10,0 ± 2,0 · 100%')
    expect(wrapper.find('[data-testid="an-participants"]').text()).toBe('14')
  })

  it('no contrast block when the server sends none', async () => {
    analysisGet.mockResolvedValue({ ...ANALYSIS, prepost: [{ ...ANALYSIS.prepost[0]!, contrast: undefined }] })
    const wrapper = mount(AnalysisTab, { props: { study: study('lead') } })
    await flushPromises()
    expect(wrapper.find('[data-testid="an-contrast"]').exists()).toBe(false)
  })

  it('a Total row suppressed alongside one small arm reads "— (n<5)" with the reason, never a recomputed value', async () => {
    const hidden = { n: null, mean: null, sd: null, too_few: true }
    const suppressed: StudyAnalysis = {
      ...ANALYSIS,
      prepost: [{
        ...ANALYSIS.prepost[0]!,
        overall: { condition: 'Total', pre: hidden, post: hidden, gain: hidden, effect_size_dz: null },
        by_condition: [
          { condition: 'Aula', pre: cell(6, 42), post: cell(6, 52), gain: cell(6, 10, 5), effect_size_dz: 2 },
          { condition: 'Ruta guiada', pre: cell(3, null), post: cell(3, null), gain: cell(3, null), effect_size_dz: null },
        ],
        contrast: undefined,
      }],
      process: [
        { ...ANALYSIS.process[0]! },
        { ...ANALYSIS.process[1]!, condition: 'Total', participants: null },
      ],
    }
    analysisGet.mockResolvedValue(suppressed)
    const wrapper = mount(AnalysisTab, { props: { study: study('lead') } })
    await flushPromises()
    const rows = wrapper.find('[data-testid="an-prepost-table"]').findAll('tbody tr')
    const total = rows[rows.length - 1]!
    expect(total.find('th').text()).toBe('Total')
    const cells = total.findAll('td').map((td) => td.text())
    expect(cells[0]).toContain('—') // n not shown either
    for (const c of cells.slice(1)) expect(c).toBe('— (n<5)')
    // Nothing derived client-side from the visible arm (42 / 52 / +10).
    expect(total.text()).not.toMatch(/\d+,\d/)
    expect(wrapper.find('[data-testid="an-total-hidden"]').text()).toContain('se oculta porque un grupo tiene menos de 5')
    expect(wrapper.find('[data-testid="an-process-total-hidden"]').exists()).toBe(true)
    // The bars of the Total have no width.
    expect(wrapper.text()).not.toContain('NaN')
  })

  it('no "hidden total" note when the Total is shown', async () => {
    analysisGet.mockResolvedValue(ANALYSIS)
    const wrapper = mount(AnalysisTab, { props: { study: study('lead') } })
    await flushPromises()
    expect(wrapper.find('[data-testid="an-total-hidden"]').exists()).toBe(false)
  })

  it('is gated for assistants (no request)', async () => {
    const wrapper = mount(AnalysisTab, { props: { study: study('assistant') } })
    await flushPromises()
    expect(analysisGet).not.toHaveBeenCalled()
    expect(wrapper.find('[data-testid="analysis-gated"]').exists()).toBe(true)
  })

  it('shows instrument pickers when there are several pre/post tests and sends the pair', async () => {
    analysisGet.mockResolvedValue(ANALYSIS)
    instrumentsList.mockResolvedValue([
      { id: 'i1', code: 'a-pre', title: 'A pre', kind: 'pretest' },
      { id: 'i3', code: 'b-pre', title: 'B pre', kind: 'pretest' },
      { id: 'i2', code: 'a-post', title: 'A post', kind: 'posttest' },
    ])
    const wrapper = mount(AnalysisTab, { props: { study: study('lead') } })
    await flushPromises()
    await wrapper.find('#an-pre').setValue('i3')
    await wrapper.find('#an-post').setValue('i2')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(analysisGet).toHaveBeenLastCalledWith('study-1', { pre: 'i3', post: 'i2' })
  })
})

describe('ConditionsTab', () => {
  const condA: StudyCondition = {
    id: 'c1', study: 'study-1', code: 'A', label: 'Ruta guiada', description: '', lesson: 'plan-1',
    lesson_title: 'Unidad catedral', groups: [{ id: 'g1', title: '8.º A', members: 20 }], created_at: '',
  }
  const condB: StudyCondition = {
    id: 'c2', study: 'study-1', code: 'B', label: 'Aula', description: '', lesson: null, lesson_title: null,
    groups: [], created_at: '',
  }

  beforeEach(() => {
    conditionList.mockReset().mockResolvedValue([condA, condB])
    groupsSource.mockReset().mockResolvedValue({
      visible: true,
      groups: [
        { id: 'g1', title: '8.º A', city: 'riobamba', study: 'study-1', condition: 'c1', condition_label: 'Ruta guiada', member_count: 20 },
        { id: 'g2', title: '8.º B', city: 'riobamba', study: 'study-1', condition: null, condition_label: null, member_count: 18 },
      ],
    })
    setGroup.mockReset()
    assign.mockReset()
  })

  it('puts a group into an arm, moving it out of its previous arm', async () => {
    setGroup.mockResolvedValue({ ...condB, groups: [{ id: 'g1', title: '8.º A', members: 20 }] })
    const wrapper = mount(ConditionsTab, { props: { study: study('researcher') } })
    await flushPromises()
    const armB = wrapper.find('[data-testid="condition-c2"]')
    await armB.find('select').setValue('g1')
    await armB.find('[data-testid="add-group-c2"]').trigger('click')
    await flushPromises()
    expect(setGroup).toHaveBeenCalledWith('c2', 'g1')
    expect(wrapper.find('[data-testid="condition-c2"]').text()).toContain('8.º A')
    expect(wrapper.find('[data-testid="condition-c1"]').text()).toContain('Ningún grupo')
  })

  it('removes a group from an arm', async () => {
    setGroup.mockResolvedValue({ ...condA, groups: [] })
    const wrapper = mount(ConditionsTab, { props: { study: study('lead') } })
    await flushPromises()
    await wrapper.find('[data-testid="remove-group-g1"]').trigger('click')
    await flushPromises()
    expect(setGroup).toHaveBeenCalledWith('c1', 'g1', true)
  })

  it('assigns the unit to the arm’s groups and reports how many were created', async () => {
    assign.mockResolvedValue({ created: 1 })
    const wrapper = mount(ConditionsTab, { props: { study: study('lead') } })
    await flushPromises()
    // No unit / no groups → assignment disabled for arm B.
    expect(wrapper.find('[data-testid="assign-c2"]').attributes('disabled')).toBeDefined()
    await wrapper.find('[data-testid="assign-c1"]').trigger('click')
    await flushPromises()
    expect(assign).toHaveBeenCalledWith('c1')
    expect(wrapper.find('[data-testid="condition-c1"]').text()).toContain('1 tareas nuevas')
  })

  it('shows the server message when the group is not a group of the study', async () => {
    setGroup.mockRejectedValue({ response: { status: 400, data: { group: ['Not a learning group of this study.'] } } })
    const wrapper = mount(ConditionsTab, { props: { study: study('lead') } })
    await flushPromises()
    const armB = wrapper.find('[data-testid="condition-c2"]')
    await armB.find('select').setValue('g2')
    await armB.find('[data-testid="add-group-c2"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-testid="condition-c2"] [role="alert"]').text()).toContain('Not a learning group')
  })

  it('assistants read the arms but get no write controls', async () => {
    const wrapper = mount(ConditionsTab, { props: { study: study('assistant') } })
    await flushPromises()
    expect(wrapper.text()).toContain('Ruta guiada')
    expect(wrapper.find('[data-testid="assign-c1"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="remove-group-g1"]').exists()).toBe(false)
    expect(groupsSource).toHaveBeenCalled()
  })
})
