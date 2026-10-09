import { describe, expect, it, vi, beforeEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'

const catalogue = vi.fn()
const preview = vi.fn()
const create = vi.fn()
const listQuestions = vi.fn()
vi.mock('@/services/inquiry', () => ({
  inquiryService: { catalogue: (...a: unknown[]) => catalogue(...a), preview: (...a: unknown[]) => preview(...a) },
  questionService: { list: (...a: unknown[]) => listQuestions(...a) },
  visualizationService: { create: (...a: unknown[]) => create(...a) },
}))
vi.mock('@/services/research', () => ({
  studyService: { list: vi.fn().mockResolvedValue([]) },
  instrumentService: { list: vi.fn().mockResolvedValue([]) },
}))

vi.mock('@/stores/city', () => ({
  useCityStore: () => ({ cities: [{ slug: 'riobamba', name: 'Riobamba' }, { slug: 'tarragona', name: 'Tarragona' }], load: vi.fn() }),
}))
vi.mock('@/composables/useResearchRole', () => ({
  useResearchRole: () => ({ canSeeTeamArea: ref(false), canCreateStudy: ref(false) }),
  canWriteData: () => true,
}))

import VizBuilder from '@/components/inquiry/VizBuilder.vue'

const CATALOGUE = {
  charts: ['bar', 'stacked_bar', 'pie', 'table'],
  sources: {
    heritage_items: {
      label: 'Fichas de patrimonio publicadas',
      dims: [
        { key: 'city', label: 'Ciudad' },
        { key: 'heritage_category', label: 'Categoría' },
        { key: 'century', label: 'Siglo' },
      ],
      measures: ['count', 'share'],
      charts: ['bar', 'stacked_bar', 'pie', 'table'],
      filters: ['heritage_category', 'year_from', 'year_to'],
      study: false,
    },
    field_evidence: { label: 'Evidencias (estudio)', dims: [], measures: ['count'], charts: ['bar'], filters: [], study: true },
  },
  values: { heritage_category: [{ value: 'arquitectura', label: 'Arquitectura' }] },
}

const ROWS = { kind: 'rows', dims: [{ key: 'heritage_category', label: 'Categoría' }], measure: 'count', rows: [['Arquitectura', 4]], truncated: false }

const tick = async () => {
  await flushPromises()
  await new Promise((r) => setTimeout(r, 0))
  await flushPromises()
}

function mountBuilder() {
  return mount(VizBuilder, {
    props: { citySlug: 'riobamba', question: { id: 'q-1', group: null } as never, previewDelay: 0 },
    global: { stubs: { VizRenderer: { props: ['spec', 'data'], template: '<div data-testid="preview-stub">{{ data.rows.length }}</div>' } } },
  })
}

beforeEach(() => {
  for (const fn of [catalogue, preview, create, listQuestions]) fn.mockReset()
  catalogue.mockResolvedValue(CATALOGUE)
  preview.mockImplementation(async (spec: unknown) => ({ spec, data: ROWS }))
  listQuestions.mockResolvedValue({ count: 0, results: [] })
})

describe('VizBuilder', () => {
  it('assembles the spec from the catalogue and previews it live', async () => {
    const w = mountBuilder()
    await tick()
    expect(catalogue).toHaveBeenCalledWith('riobamba')
    expect(preview).toHaveBeenLastCalledWith(
      { source: 'heritage_items', chart: 'bar', measure: 'count', group_by: ['heritage_category'] },
      'riobamba',
      expect.anything(),
    )
    expect(w.find('[data-testid="preview-stub"]').exists()).toBe(true)
    // Study sources are not offered outside a research team.
    expect(w.findAll('option').map((o) => o.text())).not.toContain('Evidencias (estudio)')

    // A stacked bar needs two dimensions: the builder fills the second.
    const chart = w.findAll('select')[1]!
    await chart.setValue('stacked_bar')
    await tick()
    expect(preview.mock.lastCall![0]).toMatchObject({ chart: 'stacked_bar', group_by: ['heritage_category', 'city'] })

    // Filters from the catalogue values.
    await w.find('input[type="checkbox"]').setValue(true)
    await tick()
    expect(preview.mock.lastCall![0]).toMatchObject({ filters: { heritage_category: ['arquitectura'] } })
  })

  it('shows the server validation of an invalid spec inline', async () => {
    preview.mockRejectedValue({ response: { status: 400, data: { spec: ['A pie chart takes one dimension.'] } } })
    const w = mountBuilder()
    await tick()
    const errors = w.find('[data-testid="builder-errors"]')
    expect(errors.attributes('role')).toBe('alert')
    expect(errors.text()).toBe('A pie chart takes one dimension.')
  })

  it('validates the title, saves with the question, and shows 400s', async () => {
    const w = mountBuilder()
    await tick()
    await w.find('form').trigger('submit')
    expect(create).not.toHaveBeenCalled()
    expect(w.text()).toContain('Ponle un título.')

    create.mockRejectedValueOnce({ response: { status: 400, data: { spec: ['Unknown dimension "x" for heritage_items.'] } } })
    await w.find('input[type="text"]').setValue('Fichas por categoría')
    await w.find('form').trigger('submit')
    await flushPromises()
    expect(create).toHaveBeenCalledWith(
      expect.objectContaining({ title: 'Fichas por categoría', question: 'q-1', visibility: 'private', spec: expect.objectContaining({ source: 'heritage_items' }) }),
      'riobamba',
    )
    expect(w.text()).toContain('Unknown dimension "x" for heritage_items.')

    create.mockResolvedValueOnce({ id: 'v-1', title: 'Fichas por categoría' })
    await w.find('form').trigger('submit')
    await flushPromises()
    expect(w.emitted('saved')?.[0]?.[0]).toMatchObject({ id: 'v-1' })
  })
})
