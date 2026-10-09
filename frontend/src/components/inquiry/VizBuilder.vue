<script setup lang="ts">
/**
 * VizBuilder — compose a declarative spec from the inquiry catalogue (source,
 * chart, measure, up to two dimensions, filters, compared cities), preview it
 * live (debounced POST /inquiry/preview/) and save it as a visualization.
 *
 * Study sources are offered only to research-team members, and need a study
 * (and, for questionnaire responses, an instrument) the user has a data role
 * in — the server enforces it; the UI only decides what to offer.
 */
import { computed, onBeforeUnmount, onMounted, reactive, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { inquiryService, questionService, visualizationService } from '@/services/inquiry'
import { instrumentService, studyService } from '@/services/research'
import { useCityStore } from '@/stores/city'
import { useResearchRole, canWriteData } from '@/composables/useResearchRole'
import { extractApiError } from '@/utils/apiError'
import { assembleSpec, dimRange, errorMessages, specProblems, type BuilderState } from '@/utils/inquiryViz'
import type {
  CatalogueDim,
  InquiryCatalogue,
  InquirySpec,
  InquiryVisibility,
  ResearchQuestion,
  Visualization,
  VizData,
} from '@/types/inquiry'
import type { Instrument, Study } from '@/types/research'
import VizRenderer from './VizRenderer.vue'
import AiBadge from '@/components/ai/AiBadge.vue'
import AppButton from '@/components/common/AppButton.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'

const props = withDefaults(
  defineProps<{
    /** City the visualization belongs to (the question's, or the page's). */
    citySlug?: string | null
    /** Fixed question (question page); otherwise the user may pick one of theirs. */
    question?: ResearchQuestion | null
    /** Prefill (e.g. an AI proposal). */
    initialSpec?: InquirySpec | null
    initialTitle?: string
    initialDescription?: string
    /** Mark the saved visualization as AI-assisted (provenance). */
    /** From the research assistant: saving with it records AI provenance. */
    aiToken?: string | null
    /** Debounce of the live preview, ms. */
    previewDelay?: number
  }>(),
  {
    citySlug: null,
    question: null,
    initialSpec: null,
    initialTitle: '',
    initialDescription: '',
    aiToken: null,
    previewDelay: 600,
  },
)

const emit = defineEmits<{ saved: [visualization: Visualization]; cancel: [] }>()

const { t, te } = useI18n()
const uid = useId()
const cityStore = useCityStore()
const { canSeeTeamArea } = useResearchRole()

const catalogue = ref<InquiryCatalogue | null>(null)
const catalogueError = ref<string | null>(null)
const catalogueLoading = ref(true)

const state = reactive<BuilderState>({
  source: 'heritage_items',
  chart: 'bar',
  measure: 'count',
  dims: ['heritage_category'],
  filters: {},
  yearFrom: null,
  yearTo: null,
  compareCities: [],
  baseCity: props.citySlug,
  limit: null,
  study: null,
  instrument: null,
  valueItem: null,
})

const sources = computed(() => {
  const all = catalogue.value?.sources ?? {}
  return Object.entries(all)
    .filter(([, s]) => !s.study || canSeeTeamArea.value)
    .map(([key, s]) => ({ key, ...s }))
})
const source = computed(() => catalogue.value?.sources[state.source] ?? null)
const charts = computed(() => source.value?.charts ?? [])
const measures = computed(() => source.value?.measures ?? [])
const range = computed(() => dimRange(state.chart))

// --- study sources ----------------------------------------------------------------
const studies = ref<Study[]>([])
const instruments = ref<Instrument[]>([])
const studiesLoaded = ref(false)
const studiesError = ref(false)

async function loadStudies() {
  if (studiesLoaded.value) return
  studiesLoaded.value = true
  studiesError.value = false
  try {
    studies.value = (await studyService.list()).filter((s) => canWriteData(s.my_role))
  } catch {
    studiesError.value = true
    studiesLoaded.value = false
  }
}

async function loadInstruments() {
  instruments.value = []
  if (!state.study || state.source !== 'instrument_responses') return
  try {
    instruments.value = await instrumentService.list(state.study)
  } catch {
    instruments.value = []
  }
}

const instrument = computed(() => instruments.value.find((i) => i.id === state.instrument) ?? null)

const dimOptions = computed<CatalogueDim[]>(() => {
  const base = source.value?.dims ?? []
  if (state.source === 'instrument_responses' && instrument.value) {
    const items = instrument.value.items
      .filter((i) => ['single_choice', 'multiple_choice', 'likert'].includes(i.item_type))
      .map((i) => ({ key: `item:${i.code}`, label: i.prompt || i.code }))
    return [...base, ...items]
  }
  return base
})
const valueItems = computed(() =>
  (instrument.value?.items ?? []).filter((i) => i.item_type === 'likert' || i.item_type === 'number'),
)

/** Filters this source accepts AND the catalogue has values for. */
const valueFilters = computed(() =>
  (source.value?.filters ?? [])
    .filter((key) => (catalogue.value?.values?.[key]?.length ?? 0) > 0)
    .map((key) => ({ key, options: catalogue.value!.values[key]! })),
)
const yearFilters = computed(() => (source.value?.filters ?? []).includes('year_from'))

const otherCities = computed(() => cityStore.cities.filter((c) => c.slug !== props.citySlug))

// --- user changes (prefill does not go through these, so it is not reset) --------
function onSourceChange() {
  const s = source.value
  state.chart = s?.charts.find((c) => c !== 'table') ?? s?.charts[0] ?? 'bar'
  state.measure = 'count'
  state.dims = []
  state.filters = {}
  state.yearFrom = null
  state.yearTo = null
  state.instrument = null
  state.valueItem = null
  const [min] = dimRange(state.chart)
  if (min > 0 && s?.dims.length) state.dims = [s.dims.find((d) => d.key !== 'city')?.key ?? s.dims[0]!.key]
  if (s?.study) void loadStudies()
}

function onChartChange() {
  const [min, max] = dimRange(state.chart)
  state.dims = state.dims.slice(0, max)
  const options = dimOptions.value.filter((d) => !state.dims.includes(d.key))
  while (state.dims.length < min && options.length) state.dims.push(options.shift()!.key)
}

function setDim(index: number, value: string) {
  const dims = [...state.dims]
  if (value) dims[index] = value
  else dims.splice(index, 1)
  state.dims = dims.filter(Boolean)
}

function toggleFilter(key: string, value: string, on: boolean) {
  const current = new Set(state.filters[key] ?? [])
  if (on) current.add(value)
  else current.delete(value)
  state.filters = { ...state.filters, [key]: [...current] }
}

function toggleCity(slug: string, on: boolean) {
  const set = new Set(state.compareCities)
  if (on) set.add(slug)
  else set.delete(slug)
  state.compareCities = [...set].slice(0, 5)
}

function applySpec(spec: InquirySpec) {
  state.source = spec.source
  state.chart = String(spec.chart ?? (spec.source === 'relations' ? 'network' : 'bar'))
  state.measure = String(spec.measure ?? 'count')
  state.dims = [...(spec.group_by ?? [])]
  const filters: Record<string, string[]> = {}
  for (const [k, v] of Object.entries(spec.filters ?? {})) if (Array.isArray(v)) filters[k] = v.map(String)
  state.filters = filters
  state.yearFrom = typeof spec.filters?.year_from === 'number' ? spec.filters.year_from : null
  state.yearTo = typeof spec.filters?.year_to === 'number' ? spec.filters.year_to : null
  state.compareCities = (spec.cities ?? []).filter((c) => c !== props.citySlug)
  state.limit = spec.options?.limit ?? null
  state.valueItem = spec.options?.value_item ?? null
  state.study = spec.study ?? null
  state.instrument = spec.instrument ?? null
}

// --- live preview ---------------------------------------------------------------------
const spec = computed(() => assembleSpec(state, source.value))
const problems = computed(() => specProblems(state, source.value))
const preview = ref<{ spec: InquirySpec; data: VizData } | null>(null)
const previewing = ref(false)
const previewErrors = ref<string[]>([])
let timer: ReturnType<typeof setTimeout> | null = null
let controller: AbortController | null = null
let seq = 0

async function runPreview() {
  if (problems.value.length || !catalogue.value) return
  controller?.abort()
  controller = typeof AbortController !== 'undefined' ? new AbortController() : null
  const run = ++seq
  previewing.value = true
  previewErrors.value = []
  try {
    const res = await inquiryService.preview(spec.value, props.citySlug, controller?.signal)
    if (run !== seq) return
    preview.value = res
  } catch (err) {
    if (run !== seq) return
    const e = err as { code?: string; name?: string; response?: { status?: number; data?: unknown } }
    if (e?.code === 'ERR_CANCELED' || e?.name === 'CanceledError') return
    preview.value = null
    const status = e?.response?.status
    if (status === 400) {
      const msgs = errorMessages(e.response?.data)
      previewErrors.value = msgs.length ? msgs : [t('inquiry.builder.invalidSpec')]
    } else if (status === 429) previewErrors.value = [t('inquiry.builder.throttled')]
    else if (status === 403) previewErrors.value = [extractApiError(err, t('inquiry.builder.forbidden'))]
    else previewErrors.value = [extractApiError(err, t('inquiry.builder.previewError'))]
  } finally {
    if (run === seq) previewing.value = false
  }
}

function schedulePreview() {
  if (timer) clearTimeout(timer)
  if (problems.value.length) {
    preview.value = null
    previewErrors.value = []
    return
  }
  timer = setTimeout(() => void runPreview(), props.previewDelay)
}

watch(() => JSON.stringify(spec.value), schedulePreview)
watch(
  () => [state.source, state.study] as const,
  () => void loadInstruments(),
)

// --- save -----------------------------------------------------------------------------
const myQuestions = ref<ResearchQuestion[]>([])
const save = reactive({
  title: props.initialTitle,
  description: props.initialDescription,
  visibility: 'private' as InquiryVisibility,
  question: (props.question?.id ?? null) as string | null,
})
const saving = ref(false)
const saveErrors = ref<Record<string, string[]>>({})
const saveError = ref<string | null>(null)
const titleError = computed(() => saveErrors.value.title?.[0] ?? null)
const canGroup = computed(() => !!props.question?.group)

async function submit() {
  saveErrors.value = {}
  saveError.value = null
  if (!save.title.trim()) {
    saveErrors.value = { title: [t('inquiry.builder.titleRequired')] }
    return
  }
  if (problems.value.length) {
    saveError.value = t(problems.value[0]!)
    return
  }
  saving.value = true
  try {
    const viz = await visualizationService.create(
      {
        title: save.title.trim(),
        description: save.description.trim(),
        spec: spec.value,
        visibility: save.visibility,
        question: save.question,
        ...(props.aiToken ? { ai_token: props.aiToken } : {}),
      },
      props.citySlug,
    )
    emit('saved', viz)
  } catch (err) {
    const data = (err as { response?: { status?: number; data?: unknown } })?.response?.data
    if (data && typeof data === 'object' && !Array.isArray(data)) {
      const fields: Record<string, string[]> = {}
      for (const [k, v] of Object.entries(data as Record<string, unknown>)) fields[k] = errorMessages(v)
      saveErrors.value = fields
      const general = [...(fields.spec ?? []), ...(fields.detail ?? []), ...(fields.non_field_errors ?? []), ...(fields.question ?? []), ...(fields.visibility ?? [])]
      saveError.value = general.length ? general.join(' ') : titleError.value ? null : extractApiError(err, t('inquiry.builder.saveError'))
    } else {
      saveError.value = extractApiError(err, t('inquiry.builder.saveError'))
    }
  } finally {
    saving.value = false
  }
}

async function loadCatalogue() {
  catalogueLoading.value = true
  catalogueError.value = null
  try {
    catalogue.value = await inquiryService.catalogue(props.citySlug)
    if (props.initialSpec) applySpec(props.initialSpec)
    if (source.value?.study) void loadStudies()
    void loadInstruments()
    schedulePreview()
  } catch (err) {
    catalogueError.value = extractApiError(err, t('inquiry.builder.catalogueError'))
  } finally {
    catalogueLoading.value = false
  }
}

onMounted(async () => {
  void loadCatalogue()
  if (!props.question) {
    try {
      myQuestions.value = (await questionService.list({ mine: true, city: props.citySlug })).results
    } catch {
      myQuestions.value = []
    }
  }
})

onBeforeUnmount(() => {
  if (timer) clearTimeout(timer)
  controller?.abort()
})

const chartLabel = (c: string) => (te(`inquiry.charts.${c}`) ? t(`inquiry.charts.${c}`) : c)
const measureLabel = (m: string) => (te(`inquiry.measures.${m}`) ? t(`inquiry.measures.${m}`) : m)
const filterLabel = (k: string) => (te(`inquiry.filters.${k}`) ? t(`inquiry.filters.${k}`) : k)
</script>

<template>
  <section class="rounded-xl border border-gray-200 bg-white p-4 sm:p-5 space-y-5" :aria-labelledby="`${uid}-title`" data-testid="viz-builder">
    <div class="flex flex-wrap items-center gap-2">
      <h3 :id="`${uid}-title`" class="text-lg font-semibold text-gray-900">{{ t('inquiry.builder.title') }}</h3>
      <AiBadge v-if="props.aiToken" />
    </div>

    <div v-if="catalogueLoading" class="flex items-center gap-2 text-sm text-gray-600" role="status">
      <BaseSpinner class="h-5 w-5 text-primary-600" /> {{ t('inquiry.builder.loadingCatalogue') }}
    </div>
    <ErrorBanner v-else-if="catalogueError" :message="catalogueError" @retry="loadCatalogue" />

    <template v-else-if="catalogue">
      <!-- 1. what to count ------------------------------------------------------ -->
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div>
          <label :for="`${uid}-source`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.builder.source') }}</label>
          <select :id="`${uid}-source`" v-model="state.source" class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px] bg-white" @change="onSourceChange">
            <option v-for="s in sources" :key="s.key" :value="s.key">{{ s.label }}</option>
          </select>
        </div>
        <div>
          <label :for="`${uid}-chart`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.builder.chart') }}</label>
          <select :id="`${uid}-chart`" v-model="state.chart" class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px] bg-white" @change="onChartChange">
            <option v-for="c in charts" :key="c" :value="c">{{ chartLabel(c) }}</option>
          </select>
        </div>
        <div>
          <label :for="`${uid}-measure`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.builder.measure') }}</label>
          <select :id="`${uid}-measure`" v-model="state.measure" class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px] bg-white">
            <option v-for="m in measures" :key="m" :value="m">{{ measureLabel(m) }}</option>
          </select>
        </div>
      </div>

      <!-- study sources: which study / instrument ---------------------------------- -->
      <div v-if="source?.study" class="grid grid-cols-1 sm:grid-cols-2 gap-3 rounded-lg bg-amber-50 border border-amber-200 p-3">
        <p class="sm:col-span-2 text-xs text-amber-900">{{ t('inquiry.builder.studyHint') }}</p>
        <div>
          <label :for="`${uid}-study`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.builder.study') }}</label>
          <select :id="`${uid}-study`" v-model="state.study" class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px] bg-white">
            <option :value="null">{{ t('inquiry.builder.chooseStudy') }}</option>
            <option v-for="s in studies" :key="s.id" :value="s.id">{{ s.title }}</option>
          </select>
          <p v-if="studiesError" class="mt-1 text-xs text-red-700">{{ t('inquiry.builder.studiesError') }}</p>
          <p v-else-if="studiesLoaded && !studies.length" class="mt-1 text-xs text-gray-600">{{ t('inquiry.builder.noStudies') }}</p>
        </div>
        <div v-if="state.source === 'instrument_responses'">
          <label :for="`${uid}-instrument`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.builder.instrument') }}</label>
          <select :id="`${uid}-instrument`" v-model="state.instrument" class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px] bg-white" :disabled="!state.study">
            <option :value="null">{{ t('inquiry.builder.chooseInstrument') }}</option>
            <option v-for="i in instruments" :key="i.id" :value="i.id">{{ i.title }}</option>
          </select>
        </div>
        <div v-if="state.measure === 'mean'">
          <label :for="`${uid}-value-item`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.builder.valueItem') }}</label>
          <select :id="`${uid}-value-item`" v-model="state.valueItem" class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px] bg-white">
            <option :value="null">—</option>
            <option v-for="i in valueItems" :key="i.code" :value="i.code">{{ i.prompt || i.code }}</option>
          </select>
        </div>
      </div>

      <!-- 2. dimensions ------------------------------------------------------------ -->
      <fieldset v-if="range[1] > 0" class="space-y-2">
        <legend class="text-sm font-medium text-gray-700">{{ t('inquiry.builder.dimensions') }}</legend>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div v-for="i in range[1]" :key="i">
            <label :for="`${uid}-dim-${i}`" class="block text-xs text-gray-600 mb-0.5">
              {{ i === 1 ? t('inquiry.builder.dimFirst') : t('inquiry.builder.dimSecond') }}
              <span v-if="i > range[0]" class="text-gray-400">({{ t('inquiry.builder.optional') }})</span>
            </label>
            <select
              :id="`${uid}-dim-${i}`"
              :value="state.dims[i - 1] ?? ''"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px] bg-white"
              :disabled="i === 2 && !state.dims[0]"
              @change="setDim(i - 1, ($event.target as HTMLSelectElement).value)"
            >
              <option value="">{{ i > range[0] ? t('inquiry.builder.none') : t('inquiry.builder.chooseDim') }}</option>
              <option v-for="d in dimOptions" :key="d.key" :value="d.key" :disabled="state.dims.includes(d.key) && state.dims[i - 1] !== d.key">{{ d.label }}</option>
            </select>
          </div>
        </div>
      </fieldset>
      <p v-else-if="state.chart === 'choropleth'" class="text-xs text-gray-600">{{ t('inquiry.builder.choroplethHint') }}</p>

      <!-- 3. filters ------------------------------------------------------------- -->
      <details v-if="valueFilters.length || yearFilters" class="rounded-lg border border-gray-200">
        <summary class="cursor-pointer px-3 py-2 min-h-[44px] flex items-center text-sm font-medium text-gray-800">
          {{ t('inquiry.builder.filters') }}
          <span v-if="spec.filters" class="ml-2 rounded-full bg-primary-50 px-2 text-xs text-primary-800">{{ Object.keys(spec.filters).length }}</span>
        </summary>
        <div class="border-t border-gray-100 p-3 space-y-4">
          <fieldset v-for="f in valueFilters" :key="f.key">
            <legend class="text-sm font-medium text-gray-700 mb-1">{{ filterLabel(f.key) }}</legend>
            <div class="flex flex-wrap gap-x-4 gap-y-1 max-h-40 overflow-y-auto">
              <label v-for="o in f.options" :key="o.value" class="inline-flex items-center gap-2 text-sm min-h-[32px]">
                <input
                  type="checkbox"
                  class="h-4 w-4"
                  :checked="(state.filters[f.key] ?? []).includes(o.value)"
                  @change="toggleFilter(f.key, o.value, ($event.target as HTMLInputElement).checked)"
                />
                {{ o.label }}
              </label>
            </div>
          </fieldset>
          <div v-if="yearFilters" class="grid grid-cols-2 gap-3">
            <div>
              <label :for="`${uid}-yfrom`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.filters.year_from') }}</label>
              <input :id="`${uid}-yfrom`" v-model="state.yearFrom" type="number" inputmode="numeric" class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px]" />
            </div>
            <div>
              <label :for="`${uid}-yto`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.filters.year_to') }}</label>
              <input :id="`${uid}-yto`" v-model="state.yearTo" type="number" inputmode="numeric" class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px]" />
            </div>
          </div>
        </div>
      </details>

      <!-- 4. compare cities + row limit --------------------------------------------- -->
      <details v-if="!source?.study && (otherCities.length || range[1] > 0)" class="rounded-lg border border-gray-200">
        <summary class="cursor-pointer px-3 py-2 min-h-[44px] flex items-center text-sm font-medium text-gray-800">
          {{ t('inquiry.builder.more') }}
        </summary>
        <div class="border-t border-gray-100 p-3 space-y-4">
          <fieldset v-if="otherCities.length">
            <legend class="text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.builder.compareCities') }}</legend>
            <p class="text-xs text-gray-600 mb-1">{{ t('inquiry.builder.compareHint') }}</p>
            <div class="flex flex-wrap gap-x-4 gap-y-1">
              <label v-for="c in otherCities" :key="c.slug" class="inline-flex items-center gap-2 text-sm min-h-[32px]">
                <input type="checkbox" class="h-4 w-4" :checked="state.compareCities.includes(c.slug)" @change="toggleCity(c.slug, ($event.target as HTMLInputElement).checked)" />
                {{ c.name }}
              </label>
            </div>
          </fieldset>
          <div class="max-w-[12rem]">
            <label :for="`${uid}-limit`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.builder.limit') }}</label>
            <input :id="`${uid}-limit`" v-model.number="state.limit" type="number" min="1" max="200" inputmode="numeric" class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px]" />
          </div>
        </div>
      </details>

      <!-- preview ------------------------------------------------------------------ -->
      <div class="space-y-2">
        <h4 class="text-sm font-semibold text-gray-800">{{ t('inquiry.builder.preview') }}</h4>
        <div aria-live="polite" class="text-sm">
          <ul v-if="problems.length" class="text-gray-600 space-y-0.5" data-testid="builder-problems">
            <li v-for="p in problems" :key="p">· {{ t(p) }}</li>
          </ul>
          <p v-else-if="previewing" class="flex items-center gap-2 text-gray-600" role="status">
            <BaseSpinner class="h-4 w-4 text-primary-600" /> {{ t('inquiry.builder.previewing') }}
          </p>
        </div>
        <div v-if="previewErrors.length" role="alert" class="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800" data-testid="builder-errors">
          <p v-for="(m, i) in previewErrors" :key="i">{{ m }}</p>
        </div>
        <VizRenderer
          v-if="preview && !problems.length"
          :spec="preview.spec"
          :data="preview.data"
          :city-slug="props.citySlug"
          :title="save.title || t('inquiry.builder.preview')"
          :class="previewing ? 'opacity-60 transition-opacity' : ''"
        />
      </div>

      <!-- save ----------------------------------------------------------------------- -->
      <form class="space-y-3 border-t border-gray-100 pt-4" novalidate @submit.prevent="submit">
        <div>
          <label :for="`${uid}-vtitle`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.builder.vizTitle') }} *</label>
          <input
            :id="`${uid}-vtitle`"
            v-model="save.title"
            type="text"
            maxlength="200"
            required
            class="w-full px-3 py-2 border rounded-lg min-h-[44px]"
            :class="titleError ? 'border-red-400' : 'border-gray-300'"
            :aria-invalid="!!titleError"
            :aria-describedby="titleError ? `${uid}-vtitle-err` : undefined"
          />
          <p v-if="titleError" :id="`${uid}-vtitle-err`" class="mt-1 text-xs text-red-700">{{ titleError }}</p>
        </div>
        <div>
          <label :for="`${uid}-vdesc`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.builder.vizDescription') }}</label>
          <textarea :id="`${uid}-vdesc`" v-model="save.description" rows="3" class="w-full px-3 py-2 border border-gray-300 rounded-lg"></textarea>
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label :for="`${uid}-vvis`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.visibility.label') }}</label>
            <select :id="`${uid}-vvis`" v-model="save.visibility" class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px] bg-white" :aria-describedby="`${uid}-vvis-help`">
              <option value="private">{{ t('inquiry.visibility.private') }}</option>
              <option v-if="canGroup" value="group">{{ t('inquiry.visibility.group') }}</option>
              <option value="public">{{ t('inquiry.visibility.public') }}</option>
            </select>
            <p :id="`${uid}-vvis-help`" class="mt-1 text-xs text-gray-500">
              {{ source?.study ? t('inquiry.builder.studyVisibilityHint') : t('inquiry.builder.visibilityHint') }}
            </p>
          </div>
          <div v-if="!props.question">
            <label :for="`${uid}-vq`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.builder.question') }}</label>
            <select :id="`${uid}-vq`" v-model="save.question" class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px] bg-white">
              <option :value="null">{{ t('inquiry.builder.noQuestion') }}</option>
              <option v-for="q in myQuestions" :key="q.id" :value="q.id">{{ q.title }}</option>
            </select>
          </div>
        </div>
        <ErrorBanner :message="saveError" :retryable="false" dense />
        <div class="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
          <AppButton variant="ghost" type="button" @click="emit('cancel')">{{ t('common.cancel') }}</AppButton>
          <AppButton type="submit" :loading="saving" :disabled="saving">{{ t('inquiry.builder.save') }}</AppButton>
        </div>
      </form>
    </template>
  </section>
</template>
