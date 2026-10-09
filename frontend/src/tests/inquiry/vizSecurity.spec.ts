import { describe, expect, it, vi, beforeEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { escapeHtml } from '@/utils/html'
import { buildChartOption, networkTooltip, tableModel } from '@/utils/inquiryViz'
import type { NetworkData, PointsData, RegionsData } from '@/types/inquiry'

const EVIL = '<img src=x onerror=alert(1)>'

// ── Leaflet, reduced to what VizMap calls; records what it is handed ──────
const rec = vi.hoisted(() => ({
  tooltips: [] as unknown[],
  popups: [] as unknown[],
  styles: [] as Array<Record<string, unknown>>,
}))
vi.mock('leaflet', () => {
  const layer = () => {
    const l = {
      bindPopup: (c: unknown) => (rec.popups.push(c), l),
      bindTooltip: (c: unknown) => (rec.tooltips.push(c), l),
    }
    return l
  }
  const bounds = { isValid: () => false }
  const L = {
    map: () => ({ fitBounds: vi.fn(), setView: vi.fn(), remove: vi.fn() }),
    tileLayer: () => ({ addTo: vi.fn() }),
    layerGroup: () => {
      const g = { addTo: () => g, clearLayers: vi.fn(), addLayer: vi.fn() }
      return g
    },
    geoJSON: (fc: { features: unknown[] }, opts: { style: (f: unknown) => Record<string, unknown>; onEachFeature: (f: unknown, l: unknown) => void }) => {
      for (const f of fc.features) {
        rec.styles.push(opts.style(f))
        opts.onEachFeature(f, layer())
      }
      return { getBounds: () => bounds }
    },
    rectangle: () => layer(),
    circleMarker: () => layer(),
    latLngBounds: () => bounds,
  }
  return { default: L, ...L }
})
vi.mock('leaflet/dist/leaflet.css', () => ({}))
vi.mock('@/composables/useMapChrome', () => ({ useMapChrome: () => ({ attach: vi.fn(), detach: vi.fn() }) }))
vi.mock('@/stores/city', () => ({ useCityStore: () => ({ mapCenter: null, mapZoom: null }) }))

import VizMap from '@/components/inquiry/VizMap.vue'

beforeEach(() => {
  rec.tooltips.length = 0
  rec.popups.length = 0
  rec.styles.length = 0
})

describe('escapeHtml', () => {
  it('escapes markup characters', () => {
    expect(escapeHtml(`${EVIL}"'&`)).toBe('&lt;img src=x onerror=alert(1)&gt;&quot;&#39;&amp;')
    expect(escapeHtml(null)).toBe('')
    expect(escapeHtml(3)).toBe('3')
  })
})

describe('ECharts formatters (output becomes innerHTML)', () => {
  it('escapes a node title in the network tooltip', () => {
    const data: NetworkData = { kind: 'network', nodes: [{ id: 'n1', title: EVIL, category: null, degree: 2 }], edges: [] }
    const build = buildChartOption('network', data, { other: 'Otros', measure: 'count', locale: 'es' })!
    const option = build.option as { tooltip: { formatter: (p: unknown) => string }; series: Array<{ data: unknown[] }> }
    const html = option.tooltip.formatter({ dataType: 'node', data: option.series[0]!.data[0] })
    expect(html).toContain('&lt;img')
    expect(html).not.toContain('<img')
    expect(html).toContain('· 2')
    expect(networkTooltip({ dataType: 'edge' })).toBe('')
  })

  it('no other function formatter returns raw category text', () => {
    // Every rows chart: any function formatter in the option must escape.
    const rows = { kind: 'rows' as const, dims: [{ key: 'c', label: 'C' }], measure: 'count', rows: [[EVIL, 3]], truncated: false }
    for (const chart of ['bar', 'pie', 'treemap', 'line', 'timeline', 'stacked_bar']) {
      const option = buildChartOption(chart, rows, { other: 'Otros', measure: 'count', locale: 'es' })!.option
      const fns: Array<(p: unknown) => unknown> = []
      const walk = (v: unknown, key = '') => {
        if (typeof v === 'function' && key === 'formatter') fns.push(v as (p: unknown) => unknown)
        else if (v && typeof v === 'object') for (const [k, x] of Object.entries(v)) walk(x, k)
      }
      walk(option)
      for (const fn of fns) {
        const out = String(fn({ name: EVIL, value: 3, data: { name: EVIL }, dataType: 'node' }))
        expect(out).not.toContain('<img')
      }
    }
  })
})

describe('VizMap (Leaflet string content is innerHTML)', () => {
  const regions = (props: Array<Record<string, unknown>>): RegionsData => ({
    kind: 'regions',
    measure: 'count',
    rows: [],
    regions: {
      type: 'FeatureCollection',
      features: props.map((p) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [0, 0] }, properties: p })) as never,
    },
  })

  it('passes region tooltips as text nodes, never HTML strings', async () => {
    mount(VizMap, { props: { chart: 'choropleth', data: regions([{ name: EVIL, value: 4, population: null }]), label: 'Mapa' } })
    await flushPromises()
    expect(rec.tooltips).toHaveLength(1)
    const tip = rec.tooltips[0]
    expect(tip).toBeInstanceOf(HTMLElement)
    expect((tip as HTMLElement).textContent).toBe(`${EVIL}: 4`)
    expect((tip as HTMLElement).querySelector('img')).toBeNull()
    const popup = rec.popups[0] as HTMLElement
    expect(popup.querySelector('img')).toBeNull()
    expect(popup.textContent).toContain(EVIL)
  })

  it('heat-grid tooltips are text nodes too', async () => {
    const data: PointsData = { kind: 'points', points: [{ id: 'i1', title: EVIL, lat: -1.67, lng: -78.65 }] }
    mount(VizMap, { props: { chart: 'heatmap', data, label: 'Mapa' } })
    await flushPromises()
    expect(rec.tooltips.every((t) => t instanceof HTMLElement)).toBe(true)
  })

  it('renders a suppressed region as "oculto por privacidad", not as 0', async () => {
    const w = mount(VizMap, {
      props: {
        chart: 'choropleth',
        data: regions([
          { name: 'Centro', value: 12, population: null },
          { name: 'Lizarzaburu', value: null, population: null, hidden: true },
        ]),
        label: 'Mapa',
      },
    })
    await flushPromises()
    const [shown, hidden] = rec.styles
    expect(hidden!.dashArray).toBe('4 3')
    expect(hidden!.fillColor).not.toBe(shown!.fillColor)
    expect((rec.tooltips[1] as HTMLElement).textContent).toBe('Lizarzaburu: Oculto por privacidad')
    expect((rec.tooltips[1] as HTMLElement).textContent).not.toContain('0')
    expect(w.text()).toContain('Oculto por privacidad') // legend entry
    // The table says so too.
    const model = tableModel(
      regions([{ name: 'Lizarzaburu', value: null, population: null, hidden: true }]),
      { measure: 'Recuento', title: 'T', category: 'C', latitude: 'Lat', longitude: 'Lng', connections: 'X', parish: 'P', population: 'Pob', hidden: 'Oculto por privacidad' },
    )
    expect(model.rows[0]).toEqual(['Lizarzaburu', 'Oculto por privacidad', '—'])
  })

  it('links a point to the item in its own city (compare-city data)', async () => {
    const itemHref = vi.fn((id: string, city?: string | null) => `/${city ?? 'riobamba'}/heritage/${id}`)
    const data: PointsData = { kind: 'points', points: [{ id: 'i9', title: 'Anfiteatro', lat: 41.1, lng: 1.25, city: 'tarragona' }] }
    const w = mount(VizMap, { props: { chart: 'map_points', data, label: 'Mapa', spec: { source: 'heritage_items' }, itemHref } })
    await flushPromises()
    const a = (rec.popups[0] as HTMLElement).querySelector('a')!
    expect(a.getAttribute('href')).toBe('/tarragona/heritage/i9')
    a.click()
    expect(w.emitted('open')?.[0]).toEqual(['i9', 'tarragona'])
  })
})
