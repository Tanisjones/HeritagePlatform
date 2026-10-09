<script setup lang="ts">
/**
 * Study analysis panel (V3 Fase 3, E2): descriptive pre/post comparison per
 * condition (n, means, mean gain ± sd, paired d_z), the between-arm contrast
 * when the server computes one (exactly two arms with enough data: Hedges'
 * g), process traces from the study's LRS, and the server's notes. Cells
 * under `min_cell` participants are suppressed server-side and shown as
 * "— (n<5)". When exactly one arm is too small the server ALSO suppresses
 * the Total row (complementary suppression: Total minus the visible arms
 * would recompute the small one) — rendered as "— (n<5)" with an
 * explanation. Nothing here derives a total from the visible arms.
 * Data roles only (lead, researcher): others get the gate note.
 * No chart library: the pre/post bars are plain CSS.
 */
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { instrumentService, studyAnalysisService } from '@/services/research'
import { canWriteData } from '@/composables/useResearchRole'
import { extractApiError } from '@/utils/apiError'
import {
  barWidth,
  comparisonRows,
  effectMagnitudeKey,
  formatEffect,
  formatMean,
  formatMeanSd,
  formatNumber,
  formatProcess,
  tooFewLabel,
} from '@/utils/studyAnalysis'
import AppButton from '@/components/common/AppButton.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import TableScroller from '@/components/common/TableScroller.vue'
import type { Instrument, Study } from '@/types/research'
import { PROCESS_KEYS, type PrePostRow, type StudyAnalysis } from '@/types/studyAnalysis'

const props = defineProps<{ study: Study }>()
const { t, locale } = useI18n()

const canRead = computed(() => canWriteData(props.study.my_role))
const analysis = ref<StudyAnalysis | null>(null)
const instruments = ref<Instrument[]>([])
const loading = ref(false)
const error = ref<string | null>(null)
const forbidden = ref(false)
const pre = ref('')
const post = ref('')

const pres = computed(() => instruments.value.filter((i) => i.kind === 'pretest'))
const posts = computed(() => instruments.value.filter((i) => i.kind === 'posttest'))
const showPickers = computed(() => pres.value.length > 1 || posts.value.length > 1)
const minCell = computed(() => analysis.value?.min_cell ?? 5)
const lang = computed(() => String(locale.value || 'es'))

async function load() {
  if (!canRead.value) return
  loading.value = true
  error.value = null
  forbidden.value = false
  try {
    analysis.value = await studyAnalysisService.get(props.study.id, { pre: pre.value || null, post: post.value || null })
  } catch (e) {
    const status = (e as { response?: { status?: number } })?.response?.status
    if (status === 403 || status === 404) forbidden.value = true
    else error.value = extractApiError(e, t('common.errorLoading'))
  } finally {
    loading.value = false
  }
}

async function loadInstruments() {
  try {
    instruments.value = await instrumentService.list(props.study.id)
  } catch {
    instruments.value = [] // the pickers are optional; the server pairs by code
  }
}

function compare() {
  if ((pre.value && !post.value) || (!pre.value && post.value)) return
  void load()
}

const pickerIncomplete = computed(() => !!pre.value !== !!post.value)

const fmtMean = (row: PrePostRow, k: 'pre' | 'post') => formatMean(row[k], minCell.value, lang.value)
const fmtGain = (row: PrePostRow) => formatMeanSd(row.gain, minCell.value, lang.value)
const fmtD = (row: PrePostRow) => (row.gain.too_few ? tooFewLabel(minCell.value) : formatEffect(row.effect_size_dz, lang.value))

function rowLabel(label: string) {
  if (label === 'Total') return t('studyAnalysis.analysis.total')
  if (label === 'Sin condición') return t('studyAnalysis.analysis.noCondition')
  return label
}

function barText(row: PrePostRow) {
  return t('studyAnalysis.analysis.barText', {
    condition: rowLabel(row.condition),
    pre: fmtMean(row, 'pre'),
    post: fmtMean(row, 'post'),
  })
}

const fmtN = (n: number | null | undefined) => (n === null || n === undefined ? '—' : String(n))
const isSuppressed = (row: PrePostRow) => row.pre.too_few || row.post.too_few || row.gain.too_few

/** The Total row is hidden only so the one small arm can't be recomputed. */
const totalHidden = (cmp: { overall: PrePostRow; by_condition: PrePostRow[] }) =>
  isSuppressed(cmp.overall) && cmp.by_condition.some((r) => !isSuppressed(r))
const processTotalHidden = computed(() =>
  (analysis.value?.process ?? []).some((r) => r.condition === 'Total' && r.too_few),
)

const hasTooFew = computed(() =>
  (analysis.value?.prepost ?? []).some((c) => [c.overall, ...c.by_condition].some((r) => r.pre.too_few || r.post.too_few || r.gain.too_few))
  || (analysis.value?.process ?? []).some((r) => r.too_few),
)

onMounted(() => {
  if (!canRead.value) return
  void loadInstruments()
  void load()
})
</script>

<template>
  <div class="space-y-4">
    <p v-if="!canRead || forbidden" class="rounded-lg bg-gray-50 p-4 text-sm text-gray-700" data-testid="analysis-gated">
      {{ t('studyAnalysis.analysis.dataRolesOnly') }}
    </p>

    <template v-else>
      <p class="max-w-3xl text-sm text-gray-700">{{ t('studyAnalysis.analysis.intro') }}</p>

      <!-- Instrument pair (only when the study has several pre/post tests) -->
      <form v-if="showPickers" class="flex flex-col gap-3 rounded-lg bg-white p-4 shadow-sm sm:flex-row sm:items-end" @submit.prevent="compare">
        <div class="min-w-0 flex-1">
          <label for="an-pre" class="block text-sm font-medium text-gray-900">{{ t('studyAnalysis.analysis.prePicker') }}</label>
          <select id="an-pre" v-model="pre" class="mt-1 block min-h-11 w-full max-w-full rounded-lg border border-gray-300 px-3">
            <option value="">{{ t('studyAnalysis.analysis.autoPair') }}</option>
            <option v-for="i in pres" :key="i.id" :value="i.id">{{ i.title }} ({{ i.code }})</option>
          </select>
        </div>
        <div class="min-w-0 flex-1">
          <label for="an-post" class="block text-sm font-medium text-gray-900">{{ t('studyAnalysis.analysis.postPicker') }}</label>
          <select id="an-post" v-model="post" class="mt-1 block min-h-11 w-full max-w-full rounded-lg border border-gray-300 px-3">
            <option value="">{{ t('studyAnalysis.analysis.autoPair') }}</option>
            <option v-for="i in posts" :key="i.id" :value="i.id">{{ i.title }} ({{ i.code }})</option>
          </select>
        </div>
        <AppButton type="submit" class="min-h-11" :disabled="pickerIncomplete" :loading="loading">{{ t('studyAnalysis.analysis.compare') }}</AppButton>
      </form>
      <p v-if="showPickers && pickerIncomplete" class="text-xs text-gray-600">{{ t('studyAnalysis.analysis.pickBoth') }}</p>

      <div v-if="loading && !analysis" class="flex justify-center py-6"><BaseSpinner class="h-8 w-8 text-primary-600" /></div>
      <ErrorBanner v-else-if="error" :message="error" @retry="load" />

      <template v-else-if="analysis">
        <!-- Who is in the analysis -->
        <section class="rounded-lg bg-white p-5 shadow-sm" aria-labelledby="an-sample">
          <h3 id="an-sample" class="font-semibold text-gray-900">{{ t('studyAnalysis.analysis.sample') }}</h3>
          <dl class="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div class="rounded-lg bg-gray-50 p-3">
              <dt class="text-xs text-gray-600">{{ t('studyAnalysis.analysis.participants') }}</dt>
              <dd class="text-2xl font-bold text-gray-900" data-testid="an-participants">{{ analysis.participants }}</dd>
            </div>
            <div v-for="c in analysis.conditions" :key="c.id" class="rounded-lg bg-gray-50 p-3">
              <dt class="truncate text-xs text-gray-600">{{ c.label }}</dt>
              <dd class="text-2xl font-bold text-gray-900">{{ c.participants }}</dd>
            </div>
            <div v-if="analysis.unassigned_participants" class="rounded-lg bg-amber-50 p-3">
              <dt class="text-xs text-amber-900">{{ t('studyAnalysis.analysis.noCondition') }}</dt>
              <dd class="text-2xl font-bold text-amber-900">{{ analysis.unassigned_participants }}</dd>
            </div>
          </dl>
        </section>

        <!-- Pre/post -->
        <p v-if="!analysis.prepost.length" class="rounded-lg bg-gray-50 p-4 text-sm text-gray-700" data-testid="an-no-prepost">
          {{ t('studyAnalysis.analysis.noPrePost') }}
        </p>
        <section
          v-for="(cmp, ci) in analysis.prepost"
          :key="`${cmp.pre.id}-${cmp.post.id}`"
          class="space-y-4 rounded-lg bg-white p-5 shadow-sm"
          :aria-labelledby="`an-pp-${ci}`"
        >
          <h3 :id="`an-pp-${ci}`" class="font-semibold text-gray-900">
            {{ t('studyAnalysis.analysis.prepostTitle', { pre: cmp.pre.title, post: cmp.post.title }) }}
          </h3>
          <TableScroller :label="t('studyAnalysis.analysis.prepostTable')">
            <table class="min-w-full text-sm" data-testid="an-prepost-table">
              <caption class="sr-only">{{ t('studyAnalysis.analysis.prepostCaption', { pre: cmp.pre.code, post: cmp.post.code }) }}</caption>
              <thead>
                <tr class="border-b border-gray-200 text-left text-xs uppercase tracking-wide text-gray-600">
                  <th scope="col" class="py-2 pr-3">{{ t('studyAnalysis.analysis.condition') }}</th>
                  <th scope="col" class="px-3 py-2 text-right">n</th>
                  <th scope="col" class="px-3 py-2 text-right">{{ t('studyAnalysis.analysis.meanPre') }}</th>
                  <th scope="col" class="px-3 py-2 text-right">{{ t('studyAnalysis.analysis.meanPost') }}</th>
                  <th scope="col" class="px-3 py-2 text-right">{{ t('studyAnalysis.analysis.gain') }}</th>
                  <th scope="col" class="py-2 pl-3 text-right"><abbr :title="t('studyAnalysis.analysis.dzLong')">d<sub>z</sub></abbr></th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="row in [...cmp.by_condition, cmp.overall]"
                  :key="row.condition"
                  class="border-b border-gray-100"
                  :class="row === cmp.overall ? 'font-semibold' : ''"
                >
                  <th scope="row" class="whitespace-nowrap py-2 pr-3 text-left font-medium text-gray-900">{{ rowLabel(row.condition) }}</th>
                  <td class="whitespace-nowrap px-3 py-2 text-right tabular-nums">
                    {{ fmtN(row.gain.n) }}
                    <span class="block text-xs font-normal text-gray-500">{{ t('studyAnalysis.analysis.nDetail', { pre: fmtN(row.pre.n), post: fmtN(row.post.n) }) }}</span>
                  </td>
                  <td class="whitespace-nowrap px-3 py-2 text-right tabular-nums" :class="row.pre.too_few ? 'text-gray-500' : ''">{{ fmtMean(row, 'pre') }}</td>
                  <td class="whitespace-nowrap px-3 py-2 text-right tabular-nums" :class="row.post.too_few ? 'text-gray-500' : ''">{{ fmtMean(row, 'post') }}</td>
                  <td class="whitespace-nowrap px-3 py-2 text-right tabular-nums" :class="row.gain.too_few ? 'text-gray-500' : ''">{{ fmtGain(row) }}</td>
                  <td class="whitespace-nowrap py-2 pl-3 text-right tabular-nums" :class="row.gain.too_few ? 'text-gray-500' : ''">{{ fmtD(row) }}</td>
                </tr>
              </tbody>
            </table>
          </TableScroller>
          <p v-if="totalHidden(cmp)" class="text-xs text-gray-600" data-testid="an-total-hidden">
            {{ t('studyAnalysis.analysis.totalHidden', { marker: tooFewLabel(minCell), n: minCell }) }}
          </p>

          <!-- Contrast between two arms -->
          <div v-if="cmp.contrast" class="rounded-lg border border-primary-200 bg-primary-50 p-4 text-sm text-primary-950" data-testid="an-contrast">
            <h4 class="font-semibold">{{ t('studyAnalysis.analysis.contrastTitle', { a: cmp.contrast.a, b: cmp.contrast.b }) }}</h4>
            <p class="mt-1">
              {{ t('studyAnalysis.analysis.contrastText', {
                a: cmp.contrast.a,
                b: cmp.contrast.b,
                diff: formatNumber(cmp.contrast.mean_gain_difference, 1, lang),
                g: formatEffect(cmp.contrast.hedges_g, lang),
              }) }}
              <template v-if="effectMagnitudeKey(cmp.contrast.hedges_g)">({{ t(effectMagnitudeKey(cmp.contrast.hedges_g)!) }})</template>
            </p>
          </div>

          <!-- Pre vs post bars (0–100 scores) -->
          <figure :aria-labelledby="`an-bars-${ci}`">
            <figcaption :id="`an-bars-${ci}`" class="text-sm font-medium text-gray-900">{{ t('studyAnalysis.analysis.barsTitle') }}</figcaption>
            <div class="mt-1 flex flex-wrap gap-4 text-xs text-gray-600" aria-hidden="true">
              <span class="inline-flex items-center gap-1"><span class="inline-block h-3 w-3 rounded-sm bg-gray-400"></span>{{ t('studyAnalysis.analysis.pre') }}</span>
              <span class="inline-flex items-center gap-1"><span class="inline-block h-3 w-3 rounded-sm bg-primary-600"></span>{{ t('studyAnalysis.analysis.post') }}</span>
            </div>
            <ul class="mt-2 space-y-3">
              <li v-for="row in comparisonRows(cmp.overall, cmp.by_condition)" :key="row.condition">
                <p class="sr-only">{{ barText(row) }}</p>
                <div aria-hidden="true">
                  <p class="mb-1 text-sm text-gray-800">{{ rowLabel(row.condition) }}</p>
                  <div v-for="k in (['pre', 'post'] as const)" :key="k" class="mb-1 flex items-center gap-2">
                    <span class="w-10 shrink-0 text-xs text-gray-600">{{ t(`studyAnalysis.analysis.${k}`) }}</span>
                    <div class="relative h-4 min-w-0 flex-1 rounded bg-gray-100">
                      <div
                        v-if="barWidth(row[k]) !== null"
                        class="h-4 rounded"
                        :class="k === 'pre' ? 'bg-gray-400' : 'bg-primary-600'"
                        :style="{ width: `${barWidth(row[k])}%` }"
                      ></div>
                    </div>
                    <span class="w-20 shrink-0 text-right text-xs tabular-nums text-gray-700">{{ fmtMean(row, k) }}</span>
                  </div>
                </div>
              </li>
            </ul>
            <p class="mt-1 text-xs text-gray-500">{{ t('studyAnalysis.analysis.scale') }}</p>
          </figure>
        </section>

        <!-- Process traces -->
        <section class="space-y-3 rounded-lg bg-white p-5 shadow-sm" aria-labelledby="an-process">
          <h3 id="an-process" class="font-semibold text-gray-900">{{ t('studyAnalysis.analysis.processTitle') }}</h3>
          <p class="text-sm text-gray-700">{{ t('studyAnalysis.analysis.processIntro') }}</p>
          <p v-if="!analysis.process.length" class="text-sm text-gray-600">{{ t('studyAnalysis.analysis.noProcess') }}</p>
          <TableScroller v-else :label="t('studyAnalysis.analysis.processTitle')">
            <table class="min-w-full text-sm" data-testid="an-process-table">
              <thead>
                <tr class="border-b border-gray-200 text-left text-xs uppercase tracking-wide text-gray-600">
                  <th scope="col" class="py-2 pr-3">{{ t('studyAnalysis.analysis.condition') }}</th>
                  <th scope="col" class="px-3 py-2 text-right">n</th>
                  <th v-for="k in PROCESS_KEYS" :key="k" scope="col" class="whitespace-nowrap px-3 py-2 text-right">{{ t(`studyAnalysis.analysis.verbs.${k}`) }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in analysis.process" :key="row.condition" class="border-b border-gray-100">
                  <th scope="row" class="whitespace-nowrap py-2 pr-3 text-left font-medium text-gray-900">{{ rowLabel(row.condition) }}</th>
                  <td class="px-3 py-2 text-right tabular-nums">{{ fmtN(row.participants) }}</td>
                  <td v-for="k in PROCESS_KEYS" :key="k" class="whitespace-nowrap px-3 py-2 text-right tabular-nums" :class="row[k] ? '' : 'text-gray-500'">
                    {{ formatProcess(row[k], minCell, lang) }}
                  </td>
                </tr>
              </tbody>
            </table>
          </TableScroller>
          <p class="text-xs text-gray-500">{{ t('studyAnalysis.analysis.processLegend') }}</p>
          <p v-if="processTotalHidden" class="text-xs text-gray-600" data-testid="an-process-total-hidden">
            {{ t('studyAnalysis.analysis.totalHidden', { marker: tooFewLabel(minCell), n: minCell }) }}
          </p>
        </section>

        <section class="space-y-2 rounded-lg bg-white p-5 shadow-sm" aria-labelledby="an-notes">
          <h3 id="an-notes" class="font-semibold text-gray-900">{{ t('studyAnalysis.analysis.notesTitle') }}</h3>
          <p v-if="hasTooFew" class="text-sm text-gray-700" data-testid="an-too-few">
            {{ t('studyAnalysis.analysis.tooFewExplain', { marker: tooFewLabel(minCell), n: minCell }) }}
          </p>
          <ul class="list-disc space-y-1 pl-5 text-sm text-gray-700">
            <li v-for="(note, i) in analysis.notes" :key="i">{{ note }}</li>
          </ul>
          <RouterLink :to="{ query: { tab: 'export' } }" class="inline-flex min-h-11 items-center text-sm font-medium text-primary-700 underline">
            {{ t('studyAnalysis.analysis.toExport') }}
          </RouterLink>
        </section>
      </template>
    </template>
  </div>
</template>
