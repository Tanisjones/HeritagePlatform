import { describe, expect, it } from 'vitest'
import {
  OTHER_COLOR,
  PALETTE,
  assembleSpec,
  buildChartOption,
  categoryColors,
  dimRange,
  errorMessages,
  pivot,
  rendererFor,
  sequentialScale,
  specProblems,
  tableModel,
  type BuilderState,
} from '@/utils/inquiryViz'
import { htmlToText, isSimpleHtml, textToHtml } from '@/utils/inquiryStory'
import type { CatalogueSource, RowsData } from '@/types/inquiry'

const items: CatalogueSource = {
  label: 'Fichas',
  dims: [
    { key: 'heritage_category', label: 'Categoría' },
    { key: 'parish', label: 'Parroquia' },
    { key: 'century', label: 'Siglo' },
  ],
  measures: ['count', 'share', 'per_1000'],
  charts: ['bar', 'stacked_bar', 'pie', 'line', 'table', 'map_points', 'choropleth', 'terms'],
  filters: ['heritage_category', 'parish', 'year_from', 'year_to'],
  study: false,
}

const state = (extra: Partial<BuilderState> = {}): BuilderState => ({
  source: 'heritage_items',
  chart: 'bar',
  measure: 'count',
  dims: ['heritage_category'],
  filters: {},
  yearFrom: null,
  yearTo: null,
  compareCities: [],
  baseCity: 'riobamba',
  limit: null,
  study: null,
  instrument: null,
  valueItem: null,
  ...extra,
})

const labels = { measure: 'Recuento', title: 'Título', category: 'Categoría', latitude: 'Lat', longitude: 'Lng', connections: 'Conexiones', parish: 'Parroquia', population: 'Población' }

describe('assembleSpec', () => {
  it('keeps only what the chart and source accept', () => {
    const spec = assembleSpec(
      state({
        chart: 'pie',
        dims: ['heritage_category', 'parish'],
        filters: { heritage_category: ['arquitectura'], tag: ['x'], parish: [] },
        yearFrom: '1500',
        yearTo: '',
      }),
      items,
    )
    expect(spec).toEqual({
      source: 'heritage_items',
      chart: 'pie',
      measure: 'count',
      group_by: ['heritage_category'],
      filters: { heritage_category: ['arquitectura'], year_from: 1500 },
    })
  })

  it('prepends the owner city when comparing, and fixes choropleth to parish', () => {
    const spec = assembleSpec(state({ chart: 'choropleth', dims: [], compareCities: ['tarragona', 'riobamba'], limit: 50 }), items)
    expect(spec.group_by).toEqual(['parish'])
    expect(spec.cities).toEqual(['riobamba', 'tarragona'])
    expect(spec.options).toEqual({ limit: 50 })
  })

  it('carries study and instrument for study sources only', () => {
    const study = { ...items, study: true }
    const spec = assembleSpec(state({ source: 'instrument_responses', study: 's-1', instrument: 'i-1', measure: 'mean', valueItem: 'q1' }), study)
    expect(spec).toMatchObject({ study: 's-1', instrument: 'i-1', options: { value_item: 'q1' } })
    expect(assembleSpec(state({ study: 's-1' }), items).study).toBeUndefined()
  })
})

describe('specProblems / dimRange', () => {
  it('flags what blocks a preview', () => {
    expect(specProblems(state({ chart: 'stacked_bar' }), items)).toContain('inquiry.builder.problems.twoDims')
    expect(specProblems(state({ dims: [] }), items)).toContain('inquiry.builder.problems.oneDim')
    expect(specProblems(state({ measure: 'per_1000' }), items)).toContain('inquiry.builder.problems.perThousand')
    expect(specProblems(state({ measure: 'per_1000', dims: ['parish'] }), items)).toEqual([])
    expect(specProblems(state({ source: 'instrument_responses' }), { ...items, study: true })).toEqual([
      'inquiry.builder.problems.study',
      'inquiry.builder.problems.instrument',
    ])
  })

  it('knows each chart dimension range', () => {
    expect(dimRange('network')).toEqual([0, 0])
    expect(dimRange('stacked_bar')).toEqual([2, 2])
    expect(dimRange('pie')).toEqual([1, 1])
    expect(dimRange('table')).toEqual([0, 2])
    expect(dimRange('bar')).toEqual([1, 2])
  })
})

describe('result helpers', () => {
  const rows: RowsData = {
    kind: 'rows',
    dims: [{ key: 'century', label: 'Siglo' }],
    measure: 'share',
    rows: [['s. XVIII', 12.5], ['s. XIX', 87.5]],
    truncated: false,
  }

  it('dispatches renderers by data kind and chart', () => {
    expect(rendererFor('bar', rows)).toBe('echarts')
    expect(rendererFor('table', rows)).toBe('table')
    expect(rendererFor('map_points', { kind: 'points', points: [] })).toBe('map')
    expect(rendererFor('choropleth', null)).toBe('map')
    expect(rendererFor('network', { kind: 'network', nodes: [], edges: [] })).toBe('echarts')
    expect(rendererFor('table', { ...rows, dims: [], rows: [[4]] })).toBe('table')
  })

  it('builds an accessible table model with formatted values', () => {
    const model = tableModel(rows, { ...labels, measure: 'Porcentaje' }, 'es')
    expect(model.columns).toEqual(['Siglo', 'Porcentaje'])
    expect(model.numeric).toEqual([1])
    expect(model.rows).toEqual([['s. XVIII', '12,5 %'], ['s. XIX', '87,5 %']])
  })

  it('folds a 9th series into "Otros" with a neutral colour', () => {
    const many = Array.from({ length: 10 }, (_, i) => ['A', `S${i}`, 10 - i])
    const out = pivot(many, 'Otros')
    expect(out.series).toHaveLength(8)
    expect(out.series[7]).toEqual({ name: 'Otros', values: [3 + 2 + 1] })
    const cats = categoryColors(['a', 'a', 'b', ...Array.from({ length: 9 }, (_, i) => `c${i}`)], 'Otros')
    expect(cats.legend).toHaveLength(8)
    expect(cats.colorOf('a')).toBe(PALETTE[0])
    expect(cats.colorOf('c8')).toBe(OTHER_COLOR)
  })

  it('makes horizontal bars and a force graph', () => {
    const bar = buildChartOption('bar', rows, { other: 'Otros', measure: 'share', locale: 'es' })!
    expect((bar.option.series as Array<{ type: string }>)[0]!.type).toBe('bar')
    expect((bar.option.yAxis as { type: string }).type).toBe('category')
    const graph = buildChartOption('network', {
      kind: 'network',
      nodes: [{ id: 'n1', title: 'Catedral', category: 'Arquitectura', degree: 2 }, { id: 'n2', title: 'Parque', category: null, degree: 1 }],
      edges: [{ source: 'n1', target: 'n2', type: 'near' }],
    }, { other: 'Otros', measure: 'count', locale: 'es' })!
    const series = (graph.option.series as Array<{ type: string; layout: string; data: Array<{ symbolSize: number }> }>)[0]!
    expect(series.type).toBe('graph')
    expect(series.layout).toBe('force')
    expect(series.data[0]!.symbolSize).toBeGreaterThan(series.data[1]!.symbolSize)
    expect(buildChartOption('table', { ...rows, dims: [], rows: [[3]] }, { other: 'Otros', measure: 'count', locale: 'es' })).toBeNull()
  })

  it('bins values on a one-hue scale', () => {
    const scale = sequentialScale([0, 2, 4, 10])
    expect(scale.colorOf(0)).toBe('#f0efec')
    expect(scale.colorOf(10)).not.toBe(scale.colorOf(2))
    expect(scale.bins.length).toBeGreaterThan(1)
  })

  it('flattens DRF error bodies', () => {
    expect(errorMessages({ spec: ['A stacked bar chart needs two dimensions.'] })).toEqual(['A stacked bar chart needs two dimensions.'])
    expect(errorMessages({ detail: 'Nope', code: 'x' })).toEqual(['Nope'])
    expect(errorMessages('<html>502</html>')).toEqual([])
  })
})

describe('story text blocks', () => {
  it('round-trips plain paragraphs', () => {
    const html = textToHtml('Hola <b>\nmundo\n\nSegundo')
    expect(html).toBe('<p>Hola &lt;b&gt;<br>mundo</p><p>Segundo</p>')
    expect(htmlToText(html)).toBe('Hola <b>\nmundo\n\nSegundo')
    expect(isSimpleHtml(html)).toBe(true)
    expect(isSimpleHtml('<p><strong>x</strong></p>')).toBe(false)
  })
})
