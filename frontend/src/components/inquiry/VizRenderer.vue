<script setup lang="ts">
/**
 * VizRenderer — draws any inquiry result: ECharts for rows/terms/network
 * (lazy chunk), Leaflet for points/heat grid/choropleth (lazy chunk), and
 * ALWAYS an accessible data table ("Ver datos"), plus the server's notes and
 * the truncation warning.
 *
 * Give it `spec` + `data` (builder preview, AI proposal), or a
 * `visualizationId` to fetch GET /inquiry/visualizations/{id}/data/.
 */
import { computed, defineAsyncComponent, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { visualizationService } from '@/services/inquiry'
import { useCityPath } from '@/composables/useCityPath'
import { extractApiError } from '@/utils/apiError'
import { buildChartOption, isEmptyData, itemCity, itemsLinkable, rendererFor, tableModel } from '@/utils/inquiryViz'
import type { InquirySpec, Visualization, VizData } from '@/types/inquiry'
import VizChart from './VizChart.vue'
import VizDataTable, { type RowLink } from './VizDataTable.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'

const VizMap = defineAsyncComponent(() => import('./VizMap.vue'))

const props = withDefaults(
  defineProps<{
    spec?: InquirySpec | null
    data?: VizData | null
    visualizationId?: string | null
    /** Accessible name (defaults to the visualization's title). */
    title?: string
    /** City of the data (heritage links); defaults to the visualization's. */
    citySlug?: string | null
    /** Embed page: item links open the platform in a new tab. */
    newTab?: boolean
    /** Open the data table by default (it is always present). */
    tableOpen?: boolean
  }>(),
  { spec: null, data: null, visualizationId: null, title: '', citySlug: null, newTab: false, tableOpen: false },
)

const emit = defineEmits<{
  loaded: [visualization: Visualization]
  /** The saved visualization could not be loaded (HTTP status, null offline). */
  failed: [status: number | null]
}>()

const { t, locale } = useI18n()
const router = useRouter()
const { cityPathFor } = useCityPath()

const fetched = ref<{ visualization: Visualization; data: VizData } | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)

const currentSpec = computed<InquirySpec | null>(() => props.spec ?? fetched.value?.visualization.spec ?? null)
const rawData = computed<VizData | null>(() => props.data ?? fetched.value?.data ?? null)
// A parish map needs boundaries; a city whose parishes have none still has
// the counts per parish, so they are drawn as bars (with a note) instead.
const noGeometry = computed(() => {
  const d = rawData.value
  return d?.kind === 'regions' && !(d.regions?.features ?? []).some((f) => f.geometry)
})
const currentData = computed<VizData | null>(() => {
  const d = rawData.value
  if (!d || !noGeometry.value || d.kind !== 'regions') return d
  // Suppressed parishes (hidden, value null) are not bars of 0: they leave
  // the chart and are named in a note instead.
  const hidden = (d.regions?.features ?? []).filter((f) => f.properties?.hidden).map((f) => f.properties.name)
  const notes = [...(d.notes ?? []), t('inquiry.viz.noBoundaries')]
  if (hidden.length) notes.push(`${t('inquiry.viz.hiddenPrivacy')}: ${hidden.join(', ')}`)
  return {
    kind: 'rows',
    dims: [{ key: 'parish', label: t('inquiry.viz.parish') }],
    measure: d.measure,
    rows: (d.rows ?? []).filter((r) => !hidden.includes(String(r[0] ?? '')) && r[r.length - 1] !== null),
    truncated: false,
    notes,
  } as VizData
})
const chart = computed(() =>
  noGeometry.value ? 'bar' : String(currentSpec.value?.chart ?? (rawData.value?.kind === 'network' ? 'network' : 'bar')),
)
const measure = computed(() => {
  const d = currentData.value
  if (d && 'measure' in d && d.measure) return d.measure
  return String(currentSpec.value?.measure ?? 'count')
})
const family = computed(() => rendererFor(chart.value, currentData.value))
const empty = computed(() => isEmptyData(currentData.value))
const label = computed(
  () => props.title || fetched.value?.visualization.title || t('inquiry.viz.chartLabel', { chart: t(`inquiry.charts.${chart.value}`) }),
)
const linkCity = computed(() => props.citySlug ?? fetched.value?.visualization.city ?? null)

const build = computed(() => {
  const d = currentData.value
  if (!d || family.value !== 'echarts' || empty.value) return null
  return buildChartOption(chart.value, d, {
    other: t('inquiry.viz.other'),
    measure: measure.value,
    locale: locale.value,
  })
})

const table = computed(() => {
  const d = currentData.value
  if (!d || empty.value) return null
  return tableModel(
    d,
    {
      measure: t(`inquiry.measures.${measure.value}`),
      title: t('inquiry.viz.colTitle'),
      category: t('inquiry.viz.category'),
      latitude: t('inquiry.viz.latitude'),
      longitude: t('inquiry.viz.longitude'),
      connections: t('inquiry.viz.connections'),
      parish: t('inquiry.viz.parish'),
      population: t('inquiry.viz.population'),
      hidden: t('inquiry.viz.hiddenPrivacy'),
    },
    locale.value,
  )
})

const notes = computed(() => currentData.value?.notes ?? [])
const truncated = computed(() => !!currentData.value?.truncated)

// Compare-city results carry each item's own city: link there, not to the
// visualization's city (the item would 404 / show the wrong shell).
const itemPath = (id: string, city?: string | null) =>
  cityPathFor(city || itemCity(currentData.value, id) || linkCity.value, `/heritage/${id}`)
const itemHref = computed(() => {
  if (!props.newTab) return (id: string, city?: string | null) => router.resolve(itemPath(id, city)).href
  return (id: string, city?: string | null) => new URL(router.resolve(itemPath(id, city)).href, window.location.origin).toString()
})
const linkable = computed(() => itemsLinkable(currentSpec.value, currentData.value))

function openItem(id: string, city?: string | null) {
  if (!linkable.value) return
  if (props.newTab) window.open(itemHref.value(id, city), '_blank', 'noopener')
  else void router.push(itemPath(id, city))
}

/** Keyboard path to the items of a canvas (nodes, markers): links in the table. */
const tableLinks = computed<Array<RowLink | null> | null>(() => {
  const items = table.value?.items
  if (!items || !linkable.value) return null
  return items.map((item) => ({ to: itemPath(item.id, item.city), href: itemHref.value(item.id, item.city) }))
})

// Only the latest request may write: switching visualizationId while one is
// in flight must not let the older answer overwrite the newer one.
let requestSeq = 0

async function load() {
  if (!props.visualizationId || props.data) return
  const seq = ++requestSeq
  const id = props.visualizationId
  loading.value = true
  error.value = null
  try {
    const result = await visualizationService.data(id)
    if (seq !== requestSeq) return
    fetched.value = result
    emit('loaded', result.visualization)
  } catch (err) {
    if (seq !== requestSeq) return
    fetched.value = null
    error.value = extractApiError(err, t('inquiry.viz.loadError'))
    emit('failed', (err as { response?: { status?: number } })?.response?.status ?? null)
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

watch(() => props.visualizationId, load)
onMounted(load)
</script>

<template>
  <div class="space-y-3 min-w-0" data-testid="viz-renderer" :data-family="family">
    <div v-if="loading" class="flex items-center justify-center gap-2 py-12 text-sm text-gray-600" role="status" aria-live="polite">
      <BaseSpinner class="h-6 w-6 text-primary-600" />
      <span>{{ t('inquiry.viz.loading') }}</span>
    </div>

    <ErrorBanner v-else-if="error" :message="error" @retry="load" />

    <template v-else-if="currentData">
      <p v-if="empty" class="rounded-lg border border-dashed border-gray-300 px-4 py-8 text-center text-sm text-gray-600" data-testid="viz-empty">
        {{ t('inquiry.viz.empty') }}
      </p>

      <template v-else>
        <VizChart v-if="family === 'echarts' && build" :build="build" :label="label" @node-click="openItem" />
        <VizMap
          v-else-if="family === 'map' && (currentData.kind === 'points' || currentData.kind === 'regions')"
          :chart="chart"
          :data="currentData"
          :spec="currentSpec"
          :label="label"
          :item-href="itemHref"
          :new-tab="props.newTab"
          @open="openItem"
        />
      </template>

      <ul v-if="notes.length || truncated" class="space-y-1 text-xs text-gray-600" data-testid="viz-notes">
        <li v-for="(note, i) in notes" :key="i">ⓘ {{ note }}</li>
        <li v-if="truncated" class="text-amber-800">⚠ {{ t('inquiry.viz.truncated') }}</li>
      </ul>

      <template v-if="table">
        <VizDataTable v-if="family === 'table'" :model="table" :caption="label" :links="tableLinks" :new-tab="props.newTab" />
        <details v-else class="group rounded-lg border border-gray-200 bg-white" :open="props.tableOpen">
          <summary class="cursor-pointer select-none px-3 py-2 min-h-[44px] flex items-center text-sm font-medium text-primary-700 rounded-lg focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary-600">
            {{ t('inquiry.viz.showData') }}
            <span class="ml-1 text-gray-500 font-normal">({{ t('inquiry.viz.rowCount', table.rows.length) }})</span>
          </summary>
          <div class="border-t border-gray-100">
            <VizDataTable :model="table" :caption="label" :links="tableLinks" :new-tab="props.newTab" />
          </div>
        </details>
      </template>
    </template>
  </div>
</template>
