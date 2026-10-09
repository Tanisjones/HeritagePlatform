/**
 * Pure helpers for the inquiry visualizations: which renderer a chart needs,
 * the accessible table model of any result, and the ECharts option objects.
 * No ECharts/Leaflet import here (types only), so it is unit-testable and
 * costs nothing in the main bundle.
 */
import type {
  CatalogueSource,
  ChartKind,
  InquirySpec,
  NetworkData,
  PointsData,
  RowsData,
  VizData,
  VizPoint,
} from '@/types/inquiry'
import { escapeHtml } from '@/utils/html'

/**
 * Categorical palette, assigned in fixed order (never cycled): a 9th category
 * folds into "Otros". Validated for colour-vision deficiencies as a set — the
 * ORDER is part of that, do not shuffle it.
 */
export const PALETTE = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#4a3aa7', '#e34948'] as const
/** "Otros" / no category: neutral, never a categorical hue. */
export const OTHER_COLOR = '#8c8a83'
/** Sequential ramp (one hue, light → dark) for magnitude: heat grid, choropleth. */
export const SEQUENTIAL = ['#cde2fb', '#9ec5f4', '#6da7ec', '#3987e5', '#256abf', '#184f95', '#0d366b'] as const
/** Region / cell with no value: recedes toward the surface. */
export const EMPTY_FILL = '#f0efec'
/** Region suppressed for privacy (small study cell): neutral, dashed outline. */
export const HIDDEN_FILL = '#d6d3d1'
export const HIDDEN_STROKE = '#78716c'
export const INK = '#1c1917'
export const INK_MUTED = '#57534e'
export const GRID_LINE = '#e7e5e4'

export const MAX_CATEGORIES = PALETTE.length

export type RendererFamily = 'echarts' | 'map' | 'table'

const MAP_CHARTS: readonly string[] = ['map_points', 'heatmap', 'choropleth']

/** Which renderer draws this chart+data. Data kind wins over the spec. */
export function rendererFor(chart: string | undefined, data: VizData | null | undefined): RendererFamily {
  if (data?.kind === 'points' || data?.kind === 'regions') return 'map'
  if (data?.kind === 'network') return 'echarts'
  if (chart && MAP_CHARTS.includes(chart)) return 'map'
  if (!chart || chart === 'table') return 'table'
  if (data?.kind === 'rows' && !data.dims.length) return 'table'
  return 'echarts'
}

/** True when the result has nothing to draw. */
export function isEmptyData(data: VizData | null | undefined): boolean {
  if (!data) return true
  switch (data.kind) {
    case 'rows':
      return !data.rows.length
    case 'points':
      return !data.points.length
    case 'regions':
      return !data.regions?.features?.length && !data.rows?.length
    case 'network':
      return !data.nodes.length
    default:
      return true
  }
}

// --- value formatting -----------------------------------------------------------

export function formatValue(value: unknown, measure: string | undefined, locale = 'es'): string {
  if (value === null || value === undefined || value === '') return '—'
  const n = typeof value === 'number' ? value : Number(value)
  if (!Number.isFinite(n)) return String(value)
  const digits = measure === 'share' ? 1 : measure === 'per_1000' || measure === 'mean' ? 2 : 0
  const text = new Intl.NumberFormat(locale, { maximumFractionDigits: digits }).format(n)
  return measure === 'share' ? `${text} %` : text
}

// --- table model ------------------------------------------------------------------

export interface TableLabels {
  /** Header of the value column (the measure's label). */
  measure: string
  title: string
  category: string
  latitude: string
  longitude: string
  connections: string
  parish: string
  population: string
  /** Value of a region suppressed for privacy (defaults to "—"). */
  hidden?: string
}

/** The heritage item a table row stands for (points / network nodes). */
export interface TableItemRef {
  id: string
  city: string | null
}

export interface TableModel {
  columns: string[]
  /** Index of the numeric column(s), right-aligned. */
  numeric: number[]
  rows: string[][]
  /** Per row, the item its first cell names (points / network only). */
  items?: TableItemRef[]
}

/** The accessible table behind every chart (always rendered). */
export function tableModel(data: VizData, labels: TableLabels, locale = 'es'): TableModel {
  switch (data.kind) {
    case 'rows': {
      const dims = data.dims.map((d) => d.label)
      return {
        columns: [...dims, labels.measure],
        numeric: [dims.length],
        rows: data.rows.map((row) => {
          const value = row[row.length - 1]
          return [...row.slice(0, -1).map((c) => String(c ?? '')), formatValue(value, data.measure, locale)]
        }),
      }
    }
    case 'points':
      return {
        columns: [labels.title, labels.category, labels.latitude, labels.longitude],
        numeric: [2, 3],
        rows: data.points.map((p) => [p.title || '', p.category || '', String(p.lat), String(p.lng)]),
        items: data.points.map((p) => ({ id: p.id, city: p.city ?? null })),
      }
    case 'regions': {
      const features = data.regions?.features ?? []
      if (features.length) {
        return {
          columns: [labels.parish, labels.measure, labels.population],
          numeric: [1, 2],
          rows: features
            .map((f) => f.properties)
            .sort((a, b) => (b.value ?? 0) - (a.value ?? 0))
            .map((p) => [
              p.name,
              p.hidden ? (labels.hidden ?? '—') : formatValue(p.value, data.measure, locale),
              p.population != null ? formatValue(p.population, 'count', locale) : '—',
            ]),
        }
      }
      return {
        columns: [labels.parish, labels.measure],
        numeric: [1],
        rows: (data.rows ?? []).map((r) => [String(r[0] ?? ''), formatValue(r[r.length - 1], data.measure, locale)]),
      }
    }
    case 'network': {
      const nodes = [...data.nodes].sort((a, b) => b.degree - a.degree)
      return {
        columns: [labels.title, labels.category, labels.connections],
        numeric: [2],
        rows: nodes.map((n) => [n.title, n.category || '', String(n.degree)]),
        items: nodes.map((n) => ({ id: n.id, city: n.city ?? null })),
      }
    }
  }
}

// --- categories ----------------------------------------------------------------------

/**
 * Stable colour per category: the first MAX_CATEGORIES-1 most frequent get a
 * palette slot (in that order), the rest fold into "Otros". With at most
 * MAX_CATEGORIES categories there is no "Otros".
 */
export function categoryColors(categories: Array<string | null | undefined>, otherLabel: string) {
  const counts = new Map<string, number>()
  for (const c of categories) {
    const key = c || otherLabel
    counts.set(key, (counts.get(key) ?? 0) + 1)
  }
  const ordered = [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([k]) => k)
  const named = ordered.filter((k) => k !== otherLabel)
  const fits = ordered.length <= MAX_CATEGORIES
  const kept = fits ? named : named.slice(0, MAX_CATEGORIES - 1)
  const colors = new Map<string, string>()
  kept.forEach((k, i) => colors.set(k, PALETTE[i]!))
  const hasOther = ordered.length > kept.length
  return {
    /** Legend entries, in palette order (+ "Otros" last). */
    legend: [...kept.map((k) => ({ label: k, color: colors.get(k)! })), ...(hasOther ? [{ label: otherLabel, color: OTHER_COLOR }] : [])],
    colorOf: (c: string | null | undefined) => colors.get(c || otherLabel) ?? OTHER_COLOR,
    labelOf: (c: string | null | undefined) => (colors.has(c || otherLabel) ? (c || otherLabel) : otherLabel),
  }
}

// --- sequential scale ---------------------------------------------------------------

export interface SequentialScale {
  colorOf: (value: number | null | undefined) => string
  /** Legend bins: lower bound (inclusive) → upper bound, and their colour. */
  bins: Array<{ from: number; to: number; color: string }>
}

/** Equal-interval classes over (0, max]; 0 / missing → EMPTY_FILL. */
export function sequentialScale(values: number[], classes = 5): SequentialScale {
  const positive = values.filter((v) => Number.isFinite(v) && v > 0)
  const max = positive.length ? Math.max(...positive) : 0
  const min = positive.length ? Math.min(...positive) : 0
  const steps = Math.max(1, Math.min(classes, positive.length ? new Set(positive).size : 1))
  // Spread the used steps across the whole ramp (skip its very lightest step
  // so a small value still reads against the map).
  const ramp = SEQUENTIAL.slice(1)
  const colorFor = (i: number) => ramp[Math.round((i * (ramp.length - 1)) / Math.max(1, steps - 1))]!
  const span = max - min
  const bins = Array.from({ length: steps }, (_, i) => ({
    from: span ? min + (span * i) / steps : min,
    to: span ? min + (span * (i + 1)) / steps : max,
    color: steps === 1 ? ramp[ramp.length - 2]! : colorFor(i),
  }))
  return {
    bins: max ? bins : [],
    colorOf(value) {
      if (value === null || value === undefined || !Number.isFinite(value) || value <= 0) return EMPTY_FILL
      if (!span) return bins[0]!.color
      const i = Math.min(steps - 1, Math.floor(((value - min) / span) * steps))
      return bins[i]!.color
    },
  }
}

// --- heat grid -------------------------------------------------------------------------

export interface HeatCell {
  south: number
  west: number
  north: number
  east: number
  count: number
}

/** Bin points into a square-ish grid over their bounds (no plugin needed). */
export function heatGrid(points: VizPoint[], columns?: number): HeatCell[] {
  if (!points.length) return []
  // Coarser grids for fewer points, so cells aggregate instead of 1-per-point.
  columns = columns ?? Math.max(4, Math.min(20, Math.round(Math.sqrt(points.length) / 1.5)))
  const lats = points.map((p) => p.lat)
  const lngs = points.map((p) => p.lng)
  const south = Math.min(...lats)
  const north = Math.max(...lats)
  const west = Math.min(...lngs)
  const east = Math.max(...lngs)
  const size = Math.max((east - west) / columns, (north - south) / columns, 0.0005)
  const cells = new Map<string, HeatCell>()
  for (const p of points) {
    const x = Math.floor((p.lng - west) / size)
    const y = Math.floor((p.lat - south) / size)
    const key = `${x}:${y}`
    const cell = cells.get(key)
    if (cell) cell.count++
    else
      cells.set(key, {
        south: south + y * size,
        north: south + (y + 1) * size,
        west: west + x * size,
        east: west + (x + 1) * size,
        count: 1,
      })
  }
  return [...cells.values()]
}

// --- ECharts options -----------------------------------------------------------------

export interface ChartBuild {
  option: Record<string, unknown>
  /** CSS pixel height the chart needs (horizontal bars grow with the rows). */
  height: number
}

export interface ChartLabels {
  other: string
  measure: string
  locale: string
}

type Cell = string | number | null

function label(v: Cell): string {
  return v === null || v === undefined || v === '' ? '—' : String(v)
}

function num(v: Cell): number {
  const n = typeof v === 'number' ? v : Number(v)
  return Number.isFinite(n) ? n : 0
}

/**
 * Two-dimension rows → categories (dim 1, in row order) × series (dim 2).
 * Series past MAX_CATEGORIES-1 fold into "Otros" (summed: only offered for
 * additive measures by the builder, and the table keeps every value).
 */
export function pivot(rows: Cell[][], otherLabel: string) {
  const categories: string[] = []
  const totals = new Map<string, number>()
  for (const r of rows) {
    const c = label(r[0] ?? null)
    if (!categories.includes(c)) categories.push(c)
    const s = label(r[1] ?? null)
    totals.set(s, (totals.get(s) ?? 0) + num(r[2] ?? null))
  }
  const seriesOrder = [...totals.entries()].sort((a, b) => b[1] - a[1]).map(([k]) => k)
  const fits = seriesOrder.length <= MAX_CATEGORIES
  const kept = fits ? seriesOrder : seriesOrder.slice(0, MAX_CATEGORIES - 1)
  const names = fits ? kept : [...kept, otherLabel]
  const matrix = new Map<string, number[]>(names.map((n) => [n, categories.map(() => 0)]))
  for (const r of rows) {
    const c = categories.indexOf(label(r[0] ?? null))
    const s0 = label(r[1] ?? null)
    const s = kept.includes(s0) ? s0 : otherLabel
    matrix.get(s)![c]! += num(r[2] ?? null)
  }
  return { categories, series: names.map((name) => ({ name, values: matrix.get(name)! })) }
}

function baseOption(labels: ChartLabels, extra: Record<string, unknown>) {
  return {
    animationDuration: 300,
    aria: { enabled: true, decal: { show: false } },
    color: [...PALETTE],
    textStyle: { fontFamily: 'Inter, system-ui, sans-serif', color: INK },
    tooltip: {
      confine: true,
      valueFormatter: (v: unknown) => formatValue(v, labels.measure, labels.locale),
    },
    ...extra,
  }
}

const AXIS = {
  axisLine: { lineStyle: { color: GRID_LINE } },
  axisTick: { show: false },
  axisLabel: { color: INK_MUTED },
  splitLine: { lineStyle: { color: GRID_LINE } },
}

function legend(names: string[]) {
  return names.length > 1
    ? { legend: { type: 'scroll', bottom: 0, data: names, textStyle: { color: INK_MUTED }, itemWidth: 12, itemHeight: 12 } }
    : {}
}

function rowsOption(chart: string, data: RowsData, labels: ChartLabels): ChartBuild {
  const rows = data.rows
  const twoDims = data.dims.length >= 2
  const measure = data.measure
  const fmt = (v: unknown) => formatValue(v, measure, labels.locale)
  const valueAxis = {
    type: 'value',
    ...AXIS,
    axisLabel: { color: INK_MUTED, formatter: (v: number) => fmt(v) },
  }

  if (chart === 'pie') {
    const sorted = [...rows].sort((a, b) => num(b[1] ?? null) - num(a[1] ?? null))
    const kept = sorted.length <= MAX_CATEGORIES ? sorted : sorted.slice(0, MAX_CATEGORIES - 1)
    const rest = sorted.slice(kept.length)
    const items: Array<{ name: string; value: number; itemStyle: { color: string } }> = kept.map((r, i) => ({ name: label(r[0] ?? null), value: num(r[1] ?? null), itemStyle: { color: PALETTE[i]! } }))
    if (rest.length) {
      items.push({ name: labels.other, value: rest.reduce((s, r) => s + num(r[1] ?? null), 0), itemStyle: { color: OTHER_COLOR } })
    }
    return {
      height: 340,
      option: baseOption(labels, {
        tooltip: { trigger: 'item', confine: true, valueFormatter: fmt },
        ...legend(items.map((i) => i.name)),
        series: [
          {
            type: 'pie',
            radius: ['38%', '68%'],
            center: ['50%', '45%'],
            itemStyle: { borderColor: '#fff', borderWidth: 2 },
            label: { show: items.length <= 5, color: INK, formatter: '{b}' },
            data: items,
          },
        ],
      }),
    }
  }

  if (chart === 'treemap') {
    return {
      height: 360,
      option: baseOption(labels, {
        tooltip: { trigger: 'item', confine: true, valueFormatter: fmt },
        series: [
          {
            type: 'treemap',
            roam: false,
            nodeClick: false,
            breadcrumb: { show: false },
            width: '100%',
            height: '100%',
            top: 0,
            left: 0,
            // One hue (magnitude is the area, not the colour).
            color: [PALETTE[0]],
            levels: [{ color: [PALETTE[0]], itemStyle: { borderColor: '#fff', borderWidth: 2, gapWidth: 2 } }],
            label: { show: true, color: '#fff', formatter: '{b}', overflow: 'truncate' },
            data: rows.map((r) => ({ name: label(r[0] ?? null), value: num(r[1] ?? null), itemStyle: { color: PALETTE[0] } })),
          },
        ],
      }),
    }
  }

  if (chart === 'line' || chart === 'timeline') {
    const series = twoDims
      ? pivot(rows, labels.other)
      : { categories: rows.map((r) => label(r[0] ?? null)), series: [{ name: labels.measure, values: rows.map((r) => num(r[1] ?? null)) }] }
    return {
      height: 320,
      option: baseOption(labels, {
        tooltip: { trigger: 'axis', confine: true, valueFormatter: fmt },
        grid: { left: 8, right: 16, top: 16, bottom: series.series.length > 1 ? 48 : 16, containLabel: true },
        ...legend(twoDims ? series.series.map((s) => s.name) : []),
        xAxis: { type: 'category', data: series.categories, boundaryGap: chart === 'timeline', ...AXIS, axisLabel: { color: INK_MUTED, hideOverlap: true } },
        yAxis: valueAxis,
        series: series.series.map((s, i) => ({
          type: chart === 'timeline' ? 'bar' : 'line',
          name: s.name,
          data: s.values,
          showSymbol: s.values.length <= 40,
          symbolSize: 8,
          lineStyle: { width: 2 },
          barMaxWidth: 28,
          itemStyle: {
            color: s.name === labels.other ? OTHER_COLOR : PALETTE[i % PALETTE.length],
            borderRadius: chart === 'timeline' ? [4, 4, 0, 0] : undefined,
          },
        })),
      }),
    }
  }

  // bar, stacked_bar, terms → horizontal bars (long labels fit on a phone).
  const stacked = chart === 'stacked_bar'
  const shaped = twoDims
    ? pivot(rows, labels.other)
    : { categories: rows.map((r) => label(r[0] ?? null)), series: [{ name: labels.measure, values: rows.map((r) => num(r[1] ?? null)) }] }
  const multi = shaped.series.length > 1
  const perCategory = multi && !stacked ? shaped.series.length : 1
  const height = Math.min(1400, Math.max(220, shaped.categories.length * (16 + 14 * perCategory) + (multi ? 96 : 48)))
  return {
    height,
    option: baseOption(labels, {
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, confine: true, valueFormatter: fmt },
      grid: { left: 8, right: 24, top: 8, bottom: multi ? 48 : 8, containLabel: true },
      ...legend(multi ? shaped.series.map((s) => s.name) : []),
      xAxis: valueAxis,
      yAxis: {
        type: 'category',
        inverse: true,
        data: shaped.categories,
        ...AXIS,
        axisLabel: { color: INK, width: 120, overflow: 'truncate' },
      },
      series: shaped.series.map((s, i) => ({
        type: 'bar',
        name: s.name,
        data: s.values,
        stack: stacked ? 'total' : undefined,
        barMaxWidth: 22,
        itemStyle: {
          color: s.name === labels.other ? OTHER_COLOR : PALETTE[i % PALETTE.length],
          borderRadius: stacked ? 0 : [0, 4, 4, 0],
          borderColor: stacked ? '#fff' : undefined,
          borderWidth: stacked ? 1 : 0,
        },
        // Direct labels only for a single short series.
        label: { show: !multi && shaped.categories.length <= 12, position: 'right', color: INK_MUTED, formatter: (p: { value: number }) => fmt(p.value) },
      })),
    }),
  }
}

/** Tooltip of a network node (escaped: the result is inserted as HTML). */
export function networkTooltip(p: { dataType?: string; data?: { name?: unknown; degree?: unknown } }): string {
  if (p?.dataType !== 'node') return ''
  return `${escapeHtml(p.data?.name ?? '')} · ${escapeHtml(p.data?.degree ?? 0)}`
}

function networkOption(data: NetworkData, labels: ChartLabels): ChartBuild {
  const cats = categoryColors(data.nodes.map((n) => n.category), labels.other)
  const categoryNames = cats.legend.map((l) => l.label)
  const maxDegree = Math.max(1, ...data.nodes.map((n) => n.degree))
  const labelled = new Set([...data.nodes].sort((a, b) => b.degree - a.degree).slice(0, 12).map((n) => n.id))
  return {
    height: data.nodes.length > 60 ? 520 : 420,
    option: baseOption(labels, {
      // A function formatter's return value becomes the tooltip's innerHTML
      // (ECharts escapes only its own templates): node titles are user content.
      tooltip: { trigger: 'item', confine: true, formatter: networkTooltip },
      ...legend(categoryNames),
      series: [
        {
          type: 'graph',
          layout: 'force',
          roam: false,
          draggable: false,
          // Keep the graph inside a phone-width canvas: repulsion shrinks
          // with the node count, gravity pulls stragglers back in.
          force: { repulsion: Math.max(25, Math.min(110, Math.round(2400 / Math.max(1, data.nodes.length)))), edgeLength: [20, 60], gravity: 0.3 },
          left: 16,
          right: 16,
          top: 16,
          bottom: categoryNames.length > 1 ? 48 : 16,
          categories: cats.legend.map((l) => ({ name: l.label, itemStyle: { color: l.color } })),
          lineStyle: { color: '#b8b6ae', width: 1, opacity: 0.8 },
          emphasis: { focus: 'adjacency', lineStyle: { width: 2 } },
          label: { position: 'right', color: INK, fontSize: 11 },
          data: data.nodes.map((n) => ({
            id: n.id,
            name: n.title,
            degree: n.degree,
            category: categoryNames.indexOf(cats.labelOf(n.category)),
            symbolSize: 8 + Math.round(18 * Math.sqrt(n.degree / maxDegree)),
            itemStyle: { borderColor: '#fff', borderWidth: 1 },
            label: { show: labelled.has(n.id) },
          })),
          links: data.edges.map((e) => ({ source: e.source, target: e.target })),
        },
      ],
    }),
  }
}

/** The ECharts option for rows/terms/network data; null when not an ECharts chart. */
export function buildChartOption(chart: string | undefined, data: VizData, labels: ChartLabels): ChartBuild | null {
  if (data.kind === 'network') return networkOption(data, labels)
  if (data.kind !== 'rows' || !data.dims.length) return null
  return rowsOption(chart === 'terms' ? 'bar' : chart || 'bar', data, labels)
}

// --- builder helpers -------------------------------------------------------------------

/** Charts that take no dimension; choropleth's is fixed (parish). */
export const NO_DIM_CHARTS: readonly string[] = ['map_points', 'heatmap', 'network', 'terms', 'choropleth']
export const ONE_DIM_CHARTS: readonly string[] = ['pie', 'treemap', 'timeline']

/** How many dimensions a chart accepts: [min, max]. */
export function dimRange(chart: string): [number, number] {
  if (NO_DIM_CHARTS.includes(chart)) return [0, 0]
  if (chart === 'stacked_bar') return [2, 2]
  if (ONE_DIM_CHARTS.includes(chart)) return [1, 1]
  if (chart === 'table') return [0, 2]
  return [1, 2]
}

export interface BuilderState {
  source: string
  chart: string
  measure: string
  dims: string[]
  filters: Record<string, string[]>
  yearFrom: string | number | null
  yearTo: string | number | null
  compareCities: string[]
  /** The owner's city, prepended when comparing (else the default applies). */
  baseCity: string | null
  limit: number | null
  study: string | null
  instrument: string | null
  valueItem: string | null
}

/**
 * The spec the builder sends: only what the source/chart accept, so a stale
 * dimension or filter from a previous choice never reaches the server.
 */
export function assembleSpec(state: BuilderState, source?: CatalogueSource | null): InquirySpec {
  const [, maxDims] = dimRange(state.chart)
  const dims = state.dims.filter(Boolean).filter((d, i, all) => all.indexOf(d) === i).slice(0, maxDims)
  const allowedFilters = source?.filters ?? Object.keys(state.filters)
  const filters: Record<string, string[] | number> = {}
  for (const [key, values] of Object.entries(state.filters)) {
    if (allowedFilters.includes(key) && values?.length) filters[key] = [...values]
  }
  const year = (v: string | number | null) => (v === null || v === '' || !Number.isFinite(Number(v)) ? null : Math.trunc(Number(v)))
  if (allowedFilters.includes('year_from') && year(state.yearFrom) !== null) filters.year_from = year(state.yearFrom)!
  if (allowedFilters.includes('year_to') && year(state.yearTo) !== null) filters.year_to = year(state.yearTo)!

  const spec: InquirySpec = {
    source: state.source,
    chart: state.chart as ChartKind,
    measure: state.measure || 'count',
    group_by: state.chart === 'choropleth' ? ['parish'] : dims,
  }
  if (Object.keys(filters).length) spec.filters = filters
  const compare = state.compareCities.filter((c) => c && c !== state.baseCity)
  if (compare.length) spec.cities = [...(state.baseCity ? [state.baseCity] : []), ...compare].slice(0, 6)
  const options: InquirySpec['options'] = {}
  if (state.limit) options.limit = state.limit
  if (state.measure === 'mean' && state.valueItem) options.value_item = state.valueItem
  if (Object.keys(options).length) spec.options = options
  if (source?.study) {
    if (state.study) spec.study = state.study
    if (state.source === 'instrument_responses' && state.instrument) spec.instrument = state.instrument
  }
  return spec
}

/** Client-side reasons the spec cannot be previewed yet (i18n keys). */
export function specProblems(state: BuilderState, source?: CatalogueSource | null): string[] {
  const out: string[] = []
  if (!source) return ['inquiry.builder.problems.source']
  const [minDims] = dimRange(state.chart)
  if (state.dims.filter(Boolean).length < minDims) out.push(minDims === 2 ? 'inquiry.builder.problems.twoDims' : 'inquiry.builder.problems.oneDim')
  if (state.measure === 'per_1000' && state.chart !== 'choropleth' && state.dims[0] !== 'parish') out.push('inquiry.builder.problems.perThousand')
  if (source.study && !state.study) out.push('inquiry.builder.problems.study')
  if (state.source === 'instrument_responses' && !state.instrument) out.push('inquiry.builder.problems.instrument')
  if (state.measure === 'mean' && !state.valueItem) out.push('inquiry.builder.problems.valueItem')
  return out
}

/** DRF 400 body → flat messages (`{spec: [...]}`, `{title: [...]}`, a string…). */
export function errorMessages(body: unknown): string[] {
  const out: string[] = []
  const walk = (v: unknown) => {
    if (v === null || v === undefined) return
    if (typeof v === 'string') {
      if (v.trim()) out.push(v)
    } else if (Array.isArray(v)) v.forEach(walk)
    else if (typeof v === 'object') {
      for (const [k, val] of Object.entries(v as Record<string, unknown>)) if (k !== 'code') walk(val)
    }
  }
  if (typeof body === 'string' && /^\s*</.test(body)) return []
  walk(body)
  return out
}

/** Points that carry their heritage item (link to its detail page). */
export function pointsLinkable(spec: InquirySpec | null | undefined, data: PointsData): boolean {
  return (spec?.source ?? 'heritage_items') === 'heritage_items' && data.points.length > 0
}

/** Whether the points / nodes of this result are heritage items (linkable). */
export function itemsLinkable(spec: InquirySpec | null | undefined, data: VizData | null | undefined): boolean {
  if (!data) return false
  if (data.kind === 'points') return pointsLinkable(spec, data)
  if (data.kind === 'network') return ['heritage_items', 'relations'].includes(spec?.source ?? 'relations')
  return false
}

/** City of the item `id` in this result (compare-city data), or null. */
export function itemCity(data: VizData | null | undefined, id: string): string | null {
  if (data?.kind === 'points') return data.points.find((p) => p.id === id)?.city ?? null
  if (data?.kind === 'network') return data.nodes.find((n) => n.id === id)?.city ?? null
  return null
}
