<script setup lang="ts">
import { intlLocale } from '@/i18n/locale'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { evidenceService } from '@/services/research'
import { useToast } from '@/composables/useDialogs'
import { canReview } from '@/composables/useResearchRole'
import { extractApiError } from '@/utils/apiError'
import AppButton from '@/components/common/AppButton.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import EvidenceMediaThumb from '@/components/research/EvidenceMediaThumb.vue'
import type { Campaign, FieldEvidence, ReviewStatus, StudyRole } from '@/types/research'

/** Review a campaign's evidence — participants appear only by pseudonym. */
const props = defineProps<{ campaign: Campaign; role: StudyRole | null }>()
const { t, locale } = useI18n()
const toast = useToast()

const rows = ref<FieldEvidence[]>([])
const count = ref(0)
const page = ref(1)
const hasMore = ref(false)
const loading = ref(true)
const loadingMore = ref(false)
const error = ref<string | null>(null)
const busy = ref<string | null>(null)
const filter = ref<ReviewStatus | 'all'>('all')

const allowed = computed(() => canReview(props.role))
const visible = computed(() => (filter.value === 'all' ? rows.value : rows.value.filter((r) => r.review_status === filter.value)))

async function load(more = false) {
  if (more) loadingMore.value = true
  else {
    loading.value = true
    page.value = 1
  }
  error.value = null
  try {
    const data = await evidenceService.listForCampaign(props.campaign.id, page.value)
    rows.value = more ? [...rows.value, ...data.results] : data.results
    count.value = data.count
    hasMore.value = !!data.next
  } catch (e) {
    error.value = extractApiError(e, t('common.errorLoading'))
  } finally {
    loading.value = false
    loadingMore.value = false
  }
}

// media_files[].url are signed and expire (~15 min): when a thumbnail stops
// loading, re-read the pages already shown for fresh URLs (once per burst —
// every thumb that fails together shares the request). Rows keep their place
// and any review state the server returns.
let refreshingMedia: Promise<void> | null = null
function refreshMediaUrls() {
  if (refreshingMedia) return refreshingMedia
  refreshingMedia = (async () => {
    try {
      const fresh = new Map<string, FieldEvidence>()
      for (let p = 1; p <= page.value; p++) {
        const data = await evidenceService.listForCampaign(props.campaign.id, p)
        for (const row of data.results) fresh.set(row.id, row)
        if (!data.next) break
      }
      rows.value = rows.value.map((r) => fresh.get(r.id) ?? r)
    } catch {
      /* keep the stale rows; the thumb offers "Recargar" */
    } finally {
      refreshingMedia = null
    }
  })()
  return refreshingMedia
}

function loadMore() {
  page.value += 1
  void load(true)
}

async function review(row: FieldEvidence, status: ReviewStatus) {
  busy.value = row.id
  try {
    const updated = await evidenceService.review(row.id, status)
    rows.value = rows.value.map((r) => (r.id === row.id ? { ...r, ...updated } : r))
  } catch (e) {
    toast.error(extractApiError(e, t('common.errorSaving')))
  } finally {
    busy.value = null
  }
}

function labelFor(code: string) {
  return props.campaign.observation_form.find((f) => f.code === code)?.label ?? code
}

function displayValue(code: string, value: unknown): string {
  const field = props.campaign.observation_form.find((f) => f.code === code)
  const optionLabel = (v: unknown) => field?.options?.find((o) => String(o.value) === String(v))?.label ?? String(v)
  if (typeof value === 'boolean') return value ? t('research.form.yes') : t('research.form.no')
  if (Array.isArray(value)) return value.map(optionLabel).join(', ')
  return field?.options ? optionLabel(value) : String(value)
}

function formatDate(value: string) {
  try {
    return new Date(value).toLocaleString(intlLocale(locale.value), {
      year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
    })
  } catch {
    return value
  }
}

function osmLink(loc: { lat: number; lng: number }) {
  return `https://www.openstreetmap.org/?mlat=${loc.lat}&mlon=${loc.lng}#map=18/${loc.lat}/${loc.lng}`
}

onMounted(() => load())
</script>

<template>
  <section class="space-y-3" :aria-label="t('research.team.evidence.title', { title: campaign.title })">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <p class="text-sm text-gray-700">{{ t('research.team.evidence.count', { n: count }) }} · {{ t('research.team.evidence.pseudonymNote') }}</p>
      <div>
        <label :for="`ev-filter-${campaign.id}`" class="sr-only">{{ t('research.team.evidence.filter') }}</label>
        <select :id="`ev-filter-${campaign.id}`" v-model="filter" class="min-h-11 rounded-lg border border-gray-300 px-3 text-sm">
          <option value="all">{{ t('research.team.evidence.all') }}</option>
          <option value="pending">{{ t('research.review.pending') }}</option>
          <option value="accepted">{{ t('research.review.accepted') }}</option>
          <option value="rejected">{{ t('research.review.rejected') }}</option>
        </select>
      </div>
    </div>

    <div v-if="loading" class="flex justify-center py-6"><BaseSpinner class="h-8 w-8 text-primary-600" /></div>
    <ErrorBanner v-else-if="error" :message="error" @retry="load()" />
    <p v-else-if="!visible.length" class="text-sm text-gray-600">{{ t('research.team.evidence.none') }}</p>
    <ul v-else class="space-y-3">
      <li v-for="row in visible" :key="row.id" class="rounded-lg border border-gray-200 bg-white p-4 space-y-2">
        <div class="flex flex-wrap items-center justify-between gap-2 text-sm">
          <span><code class="rounded bg-gray-100 px-1">{{ row.pseudonym }}</code> · {{ formatDate(row.created_at) }}</span>
          <span
            class="rounded-full px-2 py-0.5 text-xs font-medium"
            :class="{
              'bg-gray-100 text-gray-700': row.review_status === 'pending',
              'bg-green-100 text-green-800': row.review_status === 'accepted',
              'bg-red-100 text-red-800': row.review_status === 'rejected',
            }"
          >{{ t(`research.review.${row.review_status}`) }}</span>
        </div>
        <div v-if="row.media.length" class="flex flex-wrap gap-2">
          <EvidenceMediaThumb
            v-for="media in row.media_files"
            :key="media.id"
            :url="media.url"
            :file-type="media.file_type"
            @expired="refreshMediaUrls"
          />
        </div>
        <p v-if="row.location" class="text-sm text-gray-700">
          <a :href="osmLink(row.location)" target="_blank" rel="noopener" class="underline">
            {{ row.location.lat.toFixed(5) }}, {{ row.location.lng.toFixed(5) }}
          </a>
          <span v-if="row.location_accuracy_m !== null"> · {{ t('research.capture.accuracy', { m: Math.round(row.location_accuracy_m) }) }}</span>
        </p>
        <dl v-if="Object.keys(row.observations || {}).length" class="text-sm">
          <div v-for="(value, code) in row.observations" :key="code" class="flex flex-wrap gap-x-2">
            <dt class="font-medium text-gray-800">{{ labelFor(String(code)) }}:</dt>
            <dd class="text-gray-700">{{ displayValue(String(code), value) }}</dd>
          </div>
        </dl>
        <p v-if="row.note" class="whitespace-pre-line text-sm text-gray-700">{{ row.note }}</p>
        <div v-if="allowed" class="flex flex-wrap gap-2">
          <AppButton v-if="row.review_status !== 'accepted'" size="sm" class="min-h-11" :loading="busy === row.id" @click="review(row, 'accepted')">{{ t('research.team.evidence.accept') }}</AppButton>
          <AppButton v-if="row.review_status !== 'rejected'" variant="danger" size="sm" class="min-h-11" :loading="busy === row.id" @click="review(row, 'rejected')">{{ t('research.team.evidence.reject') }}</AppButton>
          <AppButton v-if="row.review_status !== 'pending'" variant="ghost" size="sm" class="min-h-11" :loading="busy === row.id" @click="review(row, 'pending')">{{ t('research.team.evidence.undo') }}</AppButton>
        </div>
      </li>
    </ul>
    <AppButton v-if="hasMore && !loading" variant="secondary" class="min-h-11" :loading="loadingMore" @click="loadMore">{{ t('research.team.evidence.more') }}</AppButton>
  </section>
</template>
