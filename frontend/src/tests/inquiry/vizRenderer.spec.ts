import { describe, expect, it, vi, beforeEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

// ECharts is loaded lazily: mock the setup module the renderer imports.
const setOption = vi.fn()
const on = vi.fn()
const init = vi.fn(() => ({ setOption, on, resize: vi.fn(), dispose: vi.fn() }))
vi.mock('@/utils/echartsSetup', () => ({ echarts: { init: (...a: unknown[]) => init(...(a as [])) } }))

// Leaflet surface: a stub (the dispatch is what matters here).
vi.mock('@/components/inquiry/VizMap.vue', () => ({
  __esModule: true,
  default: { name: 'VizMap', props: ['chart', 'data', 'spec', 'label', 'itemHref', 'newTab'], template: '<div data-testid="viz-map-stub">{{ chart }}</div>' },
}))

const dataFn = vi.fn()
vi.mock('@/services/inquiry', () => ({ visualizationService: { data: (...a: unknown[]) => dataFn(...a) } }))

const push = vi.fn()
vi.mock('vue-router', () => ({
  useRouter: () => ({ push, resolve: (p: string) => ({ href: p }) }),
  useRoute: () => ({ params: { citySlug: 'riobamba' }, query: {} }),
}))
vi.mock('@/composables/useCityPath', () => ({
  useCityPath: () => ({ cityPathFor: (slug: string | null, p = '') => `/${slug || 'riobamba'}${p}` }),
}))

import VizRenderer from '@/components/inquiry/VizRenderer.vue'
import type { RowsData } from '@/types/inquiry'

const rows: RowsData = {
  kind: 'rows',
  dims: [{ key: 'heritage_category', label: 'Categoría' }],
  measure: 'count',
  rows: [['Arquitectura', 12], ['Fiestas', 3]],
  truncated: true,
  notes: ['Solo parroquias con población registrada.'],
}

/** Let the lazy chunks (ECharts, the async map) resolve. */
async function settle() {
  await flushPromises()
  await vi.dynamicImportSettled()
  await flushPromises()
}

beforeEach(() => {
  init.mockClear()
  setOption.mockClear()
  on.mockClear()
  dataFn.mockReset()
  push.mockReset()
})

describe('VizRenderer', () => {
  it('draws rows with ECharts and always offers the data table, notes and truncation', async () => {
    const w = mount(VizRenderer, { props: { spec: { source: 'heritage_items', chart: 'bar' }, data: rows, title: 'Fichas por categoría' } })
    await settle()
    expect(w.attributes('data-family')).toBe('echarts')
    expect(init).toHaveBeenCalledTimes(1)
    const option = setOption.mock.calls[0]![0] as { series: Array<{ type: string; data: number[] }> }
    expect(option.series[0]!.type).toBe('bar')
    expect(option.series[0]!.data).toEqual([12, 3])
    expect(w.find('[data-testid="viz-echart"]').attributes('aria-label')).toBe('Fichas por categoría')

    const details = w.find('details')
    expect(details.find('summary').text()).toContain('Ver datos')
    const table = w.find('[data-testid="viz-table"]')
    expect(table.findAll('th[scope="col"]').map((th) => th.text())).toEqual(['Categoría', 'Recuento'])
    expect(table.findAll('tbody tr').map((tr) => tr.text())).toEqual(['Arquitectura12', 'Fiestas3'])

    const notes = w.find('[data-testid="viz-notes"]').text()
    expect(notes).toContain('Solo parroquias con población registrada.')
    expect(notes).toContain('Se muestran solo los primeros resultados.')
  })

  it('renders a plain table (no chart) for the table chart', async () => {
    const w = mount(VizRenderer, { props: { spec: { source: 'heritage_items', chart: 'table' }, data: { ...rows, truncated: false, notes: [] } } })
    await settle()
    expect(init).not.toHaveBeenCalled()
    expect(w.find('details').exists()).toBe(false)
    expect(w.find('[data-testid="viz-table"]').exists()).toBe(true)
  })

  it('says so when there is no data', async () => {
    const w = mount(VizRenderer, { props: { spec: { source: 'heritage_items', chart: 'bar' }, data: { ...rows, rows: [], notes: [], truncated: false } } })
    await settle()
    expect(w.find('[data-testid="viz-empty"]').exists()).toBe(true)
    expect(w.find('[data-testid="viz-table"]').exists()).toBe(false)
    expect(init).not.toHaveBeenCalled()
  })

  it('draws a parish map without boundaries as bars, with a note', async () => {
    const w = mount(VizRenderer, {
      props: {
        spec: { source: 'heritage_items', chart: 'choropleth' },
        data: { kind: 'regions', measure: 'count', regions: { type: 'FeatureCollection', features: [] },
                rows: [['Centro', 3], ['Lizarzaburu', 1]], notes: [] } as never,
      },
    })
    await flushPromises()
    expect(w.find('[data-testid="viz-renderer"]').attributes('data-family')).toBe('echarts')
    expect(w.text()).toContain('límites de las parroquias')
    expect(w.findAll('tbody tr')).toHaveLength(2)
  })

  it('sends points to the map and keeps the coordinates table', async () => {
    const w = mount(VizRenderer, {
      props: {
        spec: { source: 'heritage_items', chart: 'heatmap' },
        data: { kind: 'points', points: [{ id: 'i1', title: 'Catedral', lat: -1.67, lng: -78.65, category: 'Arquitectura' }] },
      },
    })
    await settle()
    expect(w.attributes('data-family')).toBe('map')
    expect(w.find('[data-testid="viz-map-stub"]').text()).toBe('heatmap')
    expect(w.find('[data-testid="viz-table"]').text()).toContain('-78.65')
  })

  it('draws a network as a graph and opens a node in its city', async () => {
    const w = mount(VizRenderer, {
      props: {
        spec: { source: 'relations', chart: 'network' },
        citySlug: 'tarragona',
        data: { kind: 'network', nodes: [{ id: 'n1', title: 'Anfiteatro', category: null, degree: 1 }, { id: 'n2', title: 'Circo', category: null, degree: 1 }], edges: [{ source: 'n1', target: 'n2', type: 'related' }] },
      },
    })
    await settle()
    const option = setOption.mock.calls[0]![0] as { series: Array<{ type: string }> }
    expect(option.series[0]!.type).toBe('graph')
    const handler = on.mock.calls.find((c) => c[0] === 'click')![1] as (p: unknown) => void
    handler({ dataType: 'node', data: { id: 'n1' } })
    expect(push).toHaveBeenCalledWith('/tarragona/heritage/n1')
    expect(w.find('[data-testid="viz-table"]').text()).toContain('Anfiteatro')
  })

  it('fetches a saved visualization by id', async () => {
    dataFn.mockResolvedValue({
      visualization: { id: 'v1', title: 'Siglos', city: 'riobamba', spec: { source: 'heritage_items', chart: 'pie' } },
      data: { ...rows, truncated: false, notes: [] },
    })
    const w = mount(VizRenderer, { props: { visualizationId: 'v1' } })
    await settle()
    expect(dataFn).toHaveBeenCalledWith('v1')
    expect(w.emitted('loaded')?.[0]?.[0]).toMatchObject({ id: 'v1' })
    const option = setOption.mock.calls[0]![0] as { series: Array<{ type: string }> }
    expect(option.series[0]!.type).toBe('pie')
  })

  it('shows a retryable error when the data cannot be loaded', async () => {
    dataFn.mockRejectedValue({ response: { status: 500, data: {} } })
    const w = mount(VizRenderer, { props: { visualizationId: 'v1' } })
    await settle()
    expect(w.text()).toContain('No se pudo cargar la visualización.')
  })
})

describe('VizRenderer — item links and stale responses', () => {
  const RouterLink = { props: ['to'], template: '<a :href="to" data-router-link><slot /></a>' }
  const network = {
    kind: 'network' as const,
    nodes: [
      { id: 'n1', title: 'Catedral', category: null, degree: 2 },
      { id: 'n2', title: 'Anfiteatro', category: null, degree: 1, city: 'tarragona' },
    ],
    edges: [{ source: 'n1', target: 'n2', type: 'related' }],
  }

  it('the network table links every node (keyboard path), in the item\'s own city', async () => {
    const w = mount(VizRenderer, {
      props: { spec: { source: 'relations', chart: 'network' }, citySlug: 'riobamba', data: network },
      global: { stubs: { RouterLink } },
    })
    await settle()
    const links = w.findAll('[data-testid="viz-table-link"]')
    expect(links.map((a) => [a.text(), a.attributes('href')])).toEqual([
      ['Catedral', '/riobamba/heritage/n1'],
      ['Anfiteatro', '/tarragona/heritage/n2'],
    ])
    // A click on the canvas node goes to the same place.
    const handler = on.mock.calls.find((c) => c[0] === 'click')![1] as (p: unknown) => void
    handler({ dataType: 'node', data: { id: 'n2' } })
    expect(push).toHaveBeenCalledWith('/tarragona/heritage/n2')
  })

  it('the points table links items (new tab on the embed), but not non-item sources', async () => {
    const points = { kind: 'points' as const, points: [{ id: 'i1', title: 'Catedral', lat: -1.67, lng: -78.65, city: 'tarragona' }] }
    const w = mount(VizRenderer, {
      props: { spec: { source: 'heritage_items', chart: 'map_points' }, data: points, newTab: true },
      global: { stubs: { RouterLink } },
    })
    await settle()
    const a = w.find('[data-testid="viz-table-link"]')
    expect(a.attributes('target')).toBe('_blank')
    expect(a.attributes('href')).toBe(`${window.location.origin}/tarragona/heritage/i1`)

    const evidence = mount(VizRenderer, {
      props: { spec: { source: 'field_evidence', chart: 'map_points' }, data: points },
      global: { stubs: { RouterLink } },
    })
    await settle()
    expect(evidence.find('[data-testid="viz-table-link"]').exists()).toBe(false)
  })

  it('ignores a late answer for a previous visualizationId', async () => {
    let resolveFirst: (v: unknown) => void = () => {}
    dataFn.mockImplementationOnce(() => new Promise((r) => (resolveFirst = r)))
    dataFn.mockResolvedValueOnce({
      visualization: { id: 'v2', title: 'Nueva', city: 'riobamba', spec: { source: 'heritage_items', chart: 'table' } },
      data: { ...rows, rows: [['Nueva', 1]], truncated: false, notes: [] },
    })
    const w = mount(VizRenderer, { props: { visualizationId: 'v1' } })
    await w.setProps({ visualizationId: 'v2' })
    await settle()
    resolveFirst({
      visualization: { id: 'v1', title: 'Vieja', city: 'riobamba', spec: { source: 'heritage_items', chart: 'table' } },
      data: { ...rows, rows: [['Vieja', 9]], truncated: false, notes: [] },
    })
    await settle()
    expect(w.find('[data-testid="viz-table"]').text()).toContain('Nueva')
    expect(w.find('[data-testid="viz-table"]').text()).not.toContain('Vieja')
    expect(w.emitted('loaded')!.map((e) => (e[0] as { id: string }).id)).toEqual(['v2'])
  })
})

describe('VizRenderer — suppressed parishes', () => {
  it('a parish map without boundaries leaves hidden parishes out of the bars and names them', async () => {
    const w = mount(VizRenderer, {
      props: {
        spec: { source: 'field_evidence', chart: 'choropleth' },
        data: {
          kind: 'regions', measure: 'count', notes: [],
          regions: { type: 'FeatureCollection', features: [
            { type: 'Feature', geometry: null, properties: { name: 'Centro', value: 7, population: null } },
            { type: 'Feature', geometry: null, properties: { name: 'Yaruquíes', value: null, population: null, hidden: true } },
          ] },
          rows: [['Centro', 7], ['Yaruquíes', null]],
        } as never,
      },
    })
    await flushPromises()
    expect(w.findAll('tbody tr').map((tr) => tr.text())).toEqual(['Centro7'])
    expect(w.find('[data-testid="viz-notes"]').text()).toContain('Oculto por privacidad: Yaruquíes')
  })
})
