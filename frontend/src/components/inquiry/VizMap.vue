<script setup lang="ts">
/**
 * VizMap — the Leaflet surface of VizRenderer (loaded as an async component,
 * so Leaflet stays in its lazy chunk):
 *   map_points  circle markers coloured by category (fixed palette + "Otros")
 *   heatmap     a square grid of point counts (sequential ramp) — no plugin
 *   choropleth  parish polygons shaded by value, with a binned legend
 * Popups are built with DOM APIs (titles are user content, never HTML).
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { useI18n } from 'vue-i18n'
import { useCityStore } from '@/stores/city'
import { useMapChrome } from '@/composables/useMapChrome'
import type { InquirySpec, PointsData, RegionsData } from '@/types/inquiry'
import { EMPTY_FILL, categoryColors, formatValue, heatGrid, pointsLinkable, sequentialScale } from '@/utils/inquiryViz'

const props = defineProps<{
  chart: string
  data: PointsData | RegionsData
  spec?: InquirySpec | null
  label: string
  /** Build the link to a heritage item (null → no links). */
  itemHref?: ((id: string) => string) | null
  /** Open item links in a new tab (the embed page) instead of routing. */
  newTab?: boolean
}>()

const emit = defineEmits<{ open: [id: string] }>()

const { t, locale } = useI18n()
const cityStore = useCityStore()
const chrome = useMapChrome({ locate: false })
const el = ref<HTMLDivElement | null>(null)
let map: L.Map | null = null
let layer: L.LayerGroup | null = null

const measure = computed(() => (props.data.kind === 'regions' ? props.data.measure : 'count'))

interface LegendEntry {
  label: string
  color: string
}
const legend = ref<LegendEntry[]>([])
const legendTitle = ref('')

function popup(title: string, lines: string[], id?: string): HTMLElement {
  const root = document.createElement('div')
  const h = document.createElement('p')
  h.textContent = title
  Object.assign(h.style, { fontWeight: '600', margin: '0 0 2px' })
  root.appendChild(h)
  for (const line of lines) {
    const p = document.createElement('p')
    p.textContent = line
    Object.assign(p.style, { margin: '0', color: '#57534e', fontSize: '13px' })
    root.appendChild(p)
  }
  if (id && props.itemHref) {
    const a = document.createElement('a')
    a.href = props.itemHref(id)
    a.textContent = t('inquiry.viz.openItem')
    if (props.newTab) {
      a.target = '_blank'
      a.rel = 'noopener'
    }
    Object.assign(a.style, { display: 'inline-block', marginTop: '6px', fontWeight: '500' })
    a.addEventListener('click', (event) => {
      // Same-tab links go through the router; new-tab ones (embed) are plain.
      if (a.target !== '_blank') {
        event.preventDefault()
        emit('open', id)
      }
    })
    root.appendChild(a)
  }
  return root
}

function draw() {
  if (!map || !layer) return
  layer.clearLayers()
  const bounds: L.LatLngBounds[] = []
  const fmt = (v: unknown) => formatValue(v, measure.value, locale.value)

  if (props.data.kind === 'regions') {
    const features = props.data.regions?.features ?? []
    const scale = sequentialScale(features.map((f) => Number(f.properties?.value ?? 0)))
    const geo = L.geoJSON(props.data.regions as GeoJSON.FeatureCollection, {
      style: (feature) => ({
        color: '#ffffff',
        weight: 1.5,
        fillOpacity: 0.85,
        fillColor: scale.colorOf(Number(feature?.properties?.value ?? 0)),
      }),
      onEachFeature: (feature, l) => {
        const p = feature.properties as { name: string; value: number; population: number | null }
        const lines = [`${t(`inquiry.measures.${measure.value}`)}: ${fmt(p.value)}`]
        if (p.population) lines.push(`${t('inquiry.viz.population')}: ${formatValue(p.population, 'count', locale.value)}`)
        l.bindPopup(popup(p.name, lines))
        l.bindTooltip(`${p.name}: ${fmt(p.value)}`, { sticky: true })
      },
    })
    layer.addLayer(geo)
    if (features.length) bounds.push(geo.getBounds())
    legendTitle.value = t(`inquiry.measures.${measure.value}`)
    legend.value = [
      { label: t('inquiry.viz.noValue'), color: EMPTY_FILL },
      ...scale.bins.map((b) => ({ label: `${fmt(b.from)} – ${fmt(b.to)}`, color: b.color })),
    ]
  } else if (props.chart === 'heatmap') {
    const cells = heatGrid(props.data.points)
    const scale = sequentialScale(cells.map((c) => c.count))
    for (const c of cells) {
      const rect = L.rectangle(
        [
          [c.south, c.west],
          [c.north, c.east],
        ],
        { stroke: false, fillColor: scale.colorOf(c.count), fillOpacity: 0.75 },
      )
      rect.bindTooltip(t('inquiry.viz.cellCount', { n: c.count }))
      layer.addLayer(rect)
    }
    if (props.data.points.length) bounds.push(L.latLngBounds(props.data.points.map((p) => [p.lat, p.lng] as [number, number])))
    legendTitle.value = t('inquiry.viz.pointsPerCell')
    // Counts are integers: label each class by the whole numbers it holds.
    legend.value = scale.bins
      .map((b, i, all) => {
        // Class i holds from ≤ v < to (the last one also holds its upper bound).
        const from = Math.ceil(b.from)
        const to = i === all.length - 1 || !Number.isInteger(b.to) ? Math.floor(b.to) : b.to - 1
        return { from, to, color: b.color }
      })
      .filter((b) => b.to >= b.from)
      .map((b) => ({ label: b.from === b.to ? fmt(b.from) : `${fmt(b.from)} – ${fmt(b.to)}`, color: b.color }))
  } else {
    const points = props.data.points
    const cats = categoryColors(points.map((p) => p.category), t('inquiry.viz.other'))
    const linkable = pointsLinkable(props.spec, props.data)
    for (const p of points) {
      const marker = L.circleMarker([p.lat, p.lng], {
        radius: 7,
        color: '#ffffff',
        weight: 2,
        fillColor: cats.colorOf(p.category),
        fillOpacity: 0.9,
      })
      marker.bindPopup(popup(p.title || t('inquiry.viz.point'), p.category ? [p.category] : [], linkable ? p.id : undefined))
      layer.addLayer(marker)
    }
    if (points.length) bounds.push(L.latLngBounds(points.map((p) => [p.lat, p.lng] as [number, number])))
    legendTitle.value = t('inquiry.viz.category')
    legend.value = cats.legend.length > 1 ? cats.legend : []
  }

  const target = bounds[0]
  if (target?.isValid()) map.fitBounds(target, { padding: [24, 24], maxZoom: 16 })
  else map.setView(cityStore.mapCenter ?? [-1.6735, -78.6479], cityStore.mapZoom ?? 13)
}

onMounted(() => {
  if (!el.value) return
  map = L.map(el.value, { preferCanvas: true, scrollWheelZoom: false })
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    maxZoom: 19,
  }).addTo(map)
  chrome.attach(map)
  layer = L.layerGroup().addTo(map)
  draw()
})

watch(() => [props.data, props.chart], draw)

onBeforeUnmount(() => {
  chrome.detach()
  map?.remove()
  map = null
  layer = null
})
</script>

<template>
  <div class="space-y-2">
    <div
      ref="el"
      class="w-full h-80 sm:h-96 rounded-lg overflow-hidden border border-gray-200 z-0"
      role="region"
      :aria-label="props.label"
      data-testid="viz-map"
    ></div>
    <div v-if="legend.length" class="text-xs text-gray-700">
      <p class="font-medium mb-1">{{ legendTitle }}</p>
      <ul class="flex flex-wrap gap-x-4 gap-y-1">
        <li v-for="entry in legend" :key="entry.label" class="inline-flex items-center gap-1.5">
          <span class="inline-block h-3 w-3 rounded-sm border border-gray-300" :style="{ backgroundColor: entry.color }" aria-hidden="true"></span>
          {{ entry.label }}
        </li>
      </ul>
    </div>
  </div>
</template>
