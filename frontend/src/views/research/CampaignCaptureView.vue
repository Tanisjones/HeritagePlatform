<script setup lang="ts">
import { intlLocale } from '@/i18n/locale'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { campaignService, evidenceService, participationService } from '@/services/research'
import { useFileUpload } from '@/composables/useFileUpload'
import { useGeolocation } from '@/composables/useGeolocation'
import { trackEvidenceSubmitted } from '@/composables/useLearningTracker'
import { extractApiError } from '@/utils/apiError'
import { downscaleImage, isLikelyImageFile } from '@/utils/imageDownscale'
import { cleanObservations, validateObservations, type FieldErrors } from '@/utils/researchForms'
import AppButton from '@/components/common/AppButton.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import ResearchFieldInput from '@/components/research/ResearchFieldInput.vue'
import EvidenceMediaThumb from '@/components/research/EvidenceMediaThumb.vue'
import AltTextField from '@/components/common/AltTextField.vue'
import { isAltTextValid, normalizeAltText } from '@/utils/altText'
import type { AnswerValue, MyFieldEvidence, OpenCampaign, PublicCampaign, PublicStudy } from '@/types/research'

/**
 * /:citySlug/campaigns/:id — field capture for an observation campaign:
 * photos, location (with accuracy), a note and the campaign's own fields.
 * Photos are downscaled on the device first (utils/imageDownscale: ≤2000 px
 * JPEG re-encoded through a canvas, so EXIF/GPS is dropped and mobile data
 * saved — best effort; the server strips metadata from every upload anyway),
 * then go through the regular media upload; the evidence references the
 * caller's own MediaFile ids.
 */
const route = useRoute()
const { t, locale } = useI18n()
const { uploadFile, progress: uploadProgress } = useFileUpload()
const geo = useGeolocation()

const campaignId = computed(() => String(route.params.id || ''))
const loading = ref(true)
const loadError = ref<string | null>(null)
const campaign = ref<PublicCampaign | null>(null)
const study = ref<PublicStudy | null>(null)
/** Campaign seen publicly but the user has not joined its study. */
const openOnly = ref<OpenCampaign | null>(null)

interface Photo {
  key: number
  file: File
  preview: string
  mediaId?: string
  /** Alternative text (WCAG 1.1.1) — required before the photo uploads. */
  altText: string
}
/** Show every photo's missing-alt error after a failed "Enviar". */
const showAltErrors = ref(false)
let photoKey = 0
const photos = ref<Photo[]>([])
const note = ref('')
const observations = reactive<Record<string, AnswerValue>>({})
const errors = ref<FieldErrors>({})
const serverError = ref<string | null>(null)
const submitting = ref(false)
const uploadingIndex = ref<number | null>(null)
const submitted = ref(false)

const location = ref<{ lat: number; lng: number } | null>(null)
const accuracy = ref<number | null>(null)
const locating = ref(false)
const locationError = ref<string | null>(null)
let locateTimer: ReturnType<typeof setTimeout> | null = null

const mine = ref<MyFieldEvidence[]>([])
const mineLoading = ref(false)
/** Photos being downscaled on the device (submit waits for them). */
const processing = ref(0)

const fields = computed(() => campaign.value?.observation_form || [])

async function load() {
  loading.value = true
  loadError.value = null
  campaign.value = null
  openOnly.value = null
  try {
    const studies = await participationService.mine()
    for (const s of studies) {
      const hit = s.campaigns.find((c) => c.id === campaignId.value)
      if (hit) {
        campaign.value = hit
        study.value = s
        break
      }
    }
    if (!campaign.value) {
      const open = await campaignService.open().catch(() => [] as OpenCampaign[])
      openOnly.value = open.find((c) => c.id === campaignId.value) ?? null
    } else {
      void loadMine()
    }
  } catch (e) {
    loadError.value = extractApiError(e, t('research.capture.loadError'))
  } finally {
    loading.value = false
  }
}

async function loadMine(opts: { quiet?: boolean } = {}) {
  if (!opts.quiet) mineLoading.value = true
  try {
    mine.value = await evidenceService.mine(campaignId.value)
  } catch {
    if (!opts.quiet) mine.value = []
  } finally {
    mineLoading.value = false
  }
}

// The thumbnails' URLs are signed and short-lived (~15 min): when one stops
// loading, re-read the list once for fresh URLs (shared by every thumb that
// fails at the same time).
let refreshingMedia: Promise<void> | null = null
function refreshMediaUrls() {
  if (!refreshingMedia) {
    refreshingMedia = loadMine({ quiet: true }).finally(() => {
      refreshingMedia = null
    })
  }
  return refreshingMedia
}

// ── photos ──
async function onFiles(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files || []).filter(isLikelyImageFile)
  input.value = ''
  processing.value += 1
  try {
    for (const original of files) {
      // Downscale + re-encode on the device (drops EXIF incl. GPS; saves data).
      const file = await downscaleImage(original)
      photos.value.push({ key: ++photoKey, file, preview: URL.createObjectURL(file), altText: '' })
    }
  } finally {
    processing.value -= 1
  }
}

function removePhoto(key: number) {
  const photo = photos.value.find((p) => p.key === key)
  if (photo) URL.revokeObjectURL(photo.preview)
  photos.value = photos.value.filter((p) => p.key !== key)
}

// ── location ──
function stopLocating() {
  geo.stop()
  locating.value = false
  if (locateTimer) clearTimeout(locateTimer)
  locateTimer = null
}

function locate() {
  locationError.value = null
  if (!geo.isSupported.value) {
    locationError.value = t('research.capture.locationUnsupported')
    return
  }
  locating.value = true
  geo.start()
  // Keep refining for a while, then settle on the best fix.
  locateTimer = setTimeout(stopLocating, 20_000)
}

watch([geo.lngLat, geo.accuracy], ([lngLat, acc]) => {
  if (!locating.value || !lngLat) return
  if (accuracy.value === null || acc === null || (acc as number) <= accuracy.value) {
    location.value = { lat: lngLat[1], lng: lngLat[0] }
    accuracy.value = acc === null ? null : Math.round(acc as number)
  }
  if (acc !== null && (acc as number) <= 20) stopLocating()
})

watch(geo.error, (err) => {
  if (!err || !locating.value) return
  stopLocating()
  locationError.value = (err as GeolocationPositionError).code === 1
    ? t('research.capture.locationDenied')
    : t('research.capture.locationFailed')
})

function clearLocation() {
  stopLocating()
  location.value = null
  accuracy.value = null
}

// ── submit ──
function errorFor(code: string) {
  const key = errors.value[code]
  return key ? t(`research.validation.${key}`) : null
}

async function submit() {
  if (!campaign.value || processing.value) return
  serverError.value = null
  errors.value = validateObservations(fields.value, observations)
  const altMissing = photos.value.some((p) => !isAltTextValid(p.altText))
  showAltErrors.value = altMissing
  if (Object.keys(errors.value).length || altMissing) {
    serverError.value = altMissing && !Object.keys(errors.value).length
      ? t('a11y.altText.missing')
      : t('research.capture.fixErrors')
    return
  }
  submitting.value = true
  try {
    // Upload what is not uploaded yet (a retry reuses earlier uploads).
    for (let i = 0; i < photos.value.length; i++) {
      const photo = photos.value[i]!
      if (photo.mediaId) continue
      uploadingIndex.value = i
      photo.mediaId = await uploadFile(photo.file, 'image', { altText: normalizeAltText(photo.altText) })
    }
    uploadingIndex.value = null
    await evidenceService.submit({
      campaign: campaign.value.id,
      location: location.value,
      location_accuracy_m: location.value ? accuracy.value : null,
      note: note.value.trim(),
      observations: cleanObservations(fields.value, observations),
      media: photos.value.map((p) => p.mediaId!).filter(Boolean),
    })
    trackEvidenceSubmitted({ id: campaign.value.id, title: campaign.value.title, city: campaign.value.city, study: campaign.value.study })
    submitted.value = true
    resetForm()
    void loadMine()
  } catch (e: unknown) {
    const data = (e as { response?: { data?: unknown } })?.response?.data as Record<string, unknown> | undefined
    const perField = data && typeof data === 'object' ? (data.observations as Record<string, unknown> | undefined) : undefined
    if (perField && typeof perField === 'object' && !Array.isArray(perField)) {
      serverError.value = t('research.capture.fixErrors')
    } else {
      serverError.value = extractApiError(e, t('research.capture.submitError'))
    }
  } finally {
    submitting.value = false
    uploadingIndex.value = null
  }
}

function resetForm() {
  photos.value.forEach((p) => URL.revokeObjectURL(p.preview))
  photos.value = []
  showAltErrors.value = false
  note.value = ''
  for (const key of Object.keys(observations)) delete observations[key]
  errors.value = {}
  location.value = null
  accuracy.value = null
}

function another() {
  submitted.value = false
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

function labelFor(code: string) {
  return fields.value.find((f) => f.code === code)?.label ?? code
}

function displayValue(code: string, value: unknown): string {
  const field = fields.value.find((f) => f.code === code)
  const optionLabel = (v: unknown) => field?.options?.find((o) => String(o.value) === String(v))?.label ?? String(v)
  if (typeof value === 'boolean') return value ? t('research.form.yes') : t('research.form.no')
  if (Array.isArray(value)) return value.map(optionLabel).join(', ')
  return field?.options ? optionLabel(value) : String(value)
}

onMounted(load)
onBeforeUnmount(() => {
  stopLocating()
  photos.value.forEach((p) => URL.revokeObjectURL(p.preview))
})
</script>

<template>
  <div class="mx-auto max-w-2xl px-4 py-6 sm:py-10">
    <div v-if="loading" class="flex justify-center py-12">
      <BaseSpinner class="h-10 w-10 text-primary-600" />
    </div>

    <ErrorBanner v-else-if="loadError" :message="loadError" @retry="load" />

    <!-- Not joined yet -->
    <div v-else-if="openOnly" class="rounded-lg bg-white p-6 shadow-md space-y-3">
      <h1 class="text-2xl font-bold text-gray-900">{{ openOnly.title }}</h1>
      <p class="text-gray-700">{{ openOnly.question }}</p>
      <p class="text-gray-700">{{ t('research.capture.joinFirst', { study: openOnly.study_title }) }}</p>
      <router-link
        :to="`/estudios/${openOnly.join_code}`"
        class="inline-flex min-h-11 items-center rounded-lg bg-primary-600 px-5 text-white hover:bg-primary-700"
      >
        {{ t('research.capture.goJoin') }}
      </router-link>
    </div>

    <div v-else-if="!campaign" class="rounded-lg bg-white p-6 shadow-md space-y-2">
      <h1 class="text-xl font-bold text-gray-900">{{ t('research.capture.unavailableTitle') }}</h1>
      <p class="text-gray-700">{{ t('research.capture.unavailableBody') }}</p>
    </div>

    <template v-else>
      <header class="mb-6 space-y-2">
        <p v-if="study" class="text-sm font-medium text-primary-700">{{ study.title }}</p>
        <h1 class="text-2xl font-bold text-gray-900">{{ campaign.title }}</h1>
        <p class="rounded-lg bg-primary-50 p-3 text-primary-900">{{ campaign.question }}</p>
        <p v-if="campaign.instructions" class="whitespace-pre-line text-gray-700">{{ campaign.instructions }}</p>
      </header>

      <div v-if="!campaign.accepting" class="rounded-lg border border-amber-200 bg-amber-50 p-4 text-amber-900">
        {{ t('research.capture.notAccepting') }}
      </div>

      <div v-else-if="submitted" class="rounded-lg bg-white p-6 shadow-md space-y-3 text-center" role="status">
        <h2 class="text-xl font-bold text-gray-900">{{ t('research.capture.thanksTitle') }}</h2>
        <p class="text-gray-700">{{ t('research.capture.thanksBody') }}</p>
        <AppButton class="min-h-11" @click="another">{{ t('research.capture.another') }}</AppButton>
      </div>

      <form v-else class="space-y-6" novalidate @submit.prevent="submit">
        <!-- Photos -->
        <section class="rounded-lg bg-white p-4 shadow-sm space-y-3">
          <label for="evidence-photos" class="block font-medium text-gray-900">{{ t('research.capture.photos') }}</label>
          <p class="text-sm text-gray-600">{{ t('research.capture.photosHelp') }}</p>
          <p class="text-xs text-gray-500">{{ t('research.capture.photosPrivacy') }}</p>
          <input
            id="evidence-photos"
            type="file"
            accept="image/*"
            capture="environment"
            multiple
            class="block w-full min-h-11 text-sm file:mr-3 file:min-h-11 file:rounded-lg file:border-0 file:bg-primary-600 file:px-4 file:text-white"
            @change="onFiles"
          />
          <p v-if="processing" class="text-sm text-gray-600" role="status">{{ t('research.capture.processingPhotos') }}</p>
          <ul v-if="photos.length" class="flex flex-wrap gap-3">
            <li v-for="(photo, i) in photos" :key="photo.key" class="relative w-full sm:w-64 flex gap-3 items-start" data-testid="evidence-photo">
              <div class="relative shrink-0">
              <img :src="photo.preview" :alt="photo.altText.trim() || t('research.capture.photoN', { n: i + 1 })" class="h-24 w-24 rounded-lg object-cover" />
              <span v-if="uploadingIndex === i" class="absolute inset-x-0 bottom-0 rounded-b-lg bg-black/60 text-center text-xs text-white">
                {{ uploadProgress }}%
              </span>
              <span v-else-if="photo.mediaId" class="absolute left-1 top-1 rounded bg-green-600 px-1 text-xs text-white">✓</span>
              <button
                type="button"
                class="absolute -right-2 -top-2 flex h-11 w-11 items-center justify-center rounded-full"
                :aria-label="t('research.capture.removePhoto', { n: i + 1 })"
                :disabled="submitting"
                @click="removePhoto(photo.key)"
              >
                <span class="flex h-7 w-7 items-center justify-center rounded-full bg-white text-gray-800 shadow" aria-hidden="true">×</span>
              </button>
              </div>
              <AltTextField
                v-model="photo.altText"
                class="flex-1 min-w-0"
                compact
                :subject="t('a11y.altText.photoN', { n: i + 1 })"
                :show-error="showAltErrors"
              />
            </li>
          </ul>
        </section>

        <!-- Location -->
        <section class="rounded-lg bg-white p-4 shadow-sm space-y-3" aria-labelledby="loc-title">
          <h2 id="loc-title" class="font-medium text-gray-900">{{ t('research.capture.location') }}</h2>
          <p v-if="location" class="text-gray-800" aria-live="polite">
            {{ t('research.capture.locationValue', { lat: location.lat.toFixed(5), lng: location.lng.toFixed(5) }) }}
            <span v-if="accuracy !== null" class="text-sm text-gray-600">· {{ t('research.capture.accuracy', { m: accuracy }) }}</span>
          </p>
          <p v-else class="text-sm text-gray-600">{{ t('research.capture.locationHelp') }}</p>
          <p v-if="locationError" role="alert" class="text-sm text-red-700">{{ locationError }}</p>
          <div class="flex flex-wrap gap-2">
            <AppButton v-if="!locating" variant="secondary" class="min-h-11" @click="locate">
              {{ location ? t('research.capture.relocate') : t('research.capture.useLocation') }}
            </AppButton>
            <AppButton v-else variant="secondary" class="min-h-11" :loading="true" @click="stopLocating">
              {{ t('research.capture.locating') }}
            </AppButton>
            <AppButton v-if="locating" variant="ghost" class="min-h-11" @click="stopLocating">{{ t('research.capture.locationDone') }}</AppButton>
            <AppButton v-if="location && !locating" variant="ghost" class="min-h-11" @click="clearLocation">
              {{ t('research.capture.clearLocation') }}
            </AppButton>
          </div>
        </section>

        <!-- Observation fields -->
        <section v-if="fields.length" class="rounded-lg bg-white p-4 shadow-sm space-y-5">
          <ResearchFieldInput
            v-for="field in fields"
            :key="field.code"
            v-model="observations[field.code]"
            :uid="`obs-${field.code}`"
            :type="field.type"
            :label="field.label"
            :required="field.required"
            :options="field.options"
            :error="errorFor(field.code)"
          />
        </section>

        <!-- Note -->
        <section class="rounded-lg bg-white p-4 shadow-sm space-y-2">
          <label for="evidence-note" class="block font-medium text-gray-900">{{ t('research.capture.note') }}</label>
          <textarea
            id="evidence-note"
            v-model="note"
            rows="4"
            class="block w-full rounded-lg border border-gray-300 px-3 py-2"
            :placeholder="t('research.capture.notePlaceholder')"
          />
        </section>

        <p v-if="serverError" role="alert" class="text-red-700">{{ serverError }}</p>

        <AppButton type="submit" size="lg" class="w-full sm:w-auto min-h-11" :loading="submitting" :disabled="processing > 0">
          {{ uploadingIndex !== null ? t('research.capture.uploading', { n: uploadingIndex + 1, total: photos.length }) : t('research.capture.submit') }}
        </AppButton>
      </form>

      <!-- My evidence -->
      <section class="mt-10 space-y-3" aria-labelledby="mine-title">
        <h2 id="mine-title" class="text-lg font-semibold text-gray-900">{{ t('research.capture.mine') }}</h2>
        <BaseSpinner v-if="mineLoading" class="h-6 w-6 text-primary-600" />
        <p v-else-if="!mine.length" class="text-gray-600">{{ t('research.capture.mineEmpty') }}</p>
        <ul v-else class="space-y-3">
          <li v-for="row in mine" :key="row.id" class="rounded-lg bg-white p-4 shadow-sm space-y-2">
            <div class="flex items-center justify-between gap-2 text-sm">
              <span class="text-gray-600">{{ formatDate(row.created_at) }}</span>
              <span
                class="rounded-full px-2 py-0.5 text-xs font-medium"
                :class="{
                  'bg-gray-100 text-gray-700': row.review_status === 'pending',
                  'bg-green-100 text-green-800': row.review_status === 'accepted',
                  'bg-red-100 text-red-800': row.review_status === 'rejected',
                }"
              >{{ t(`research.review.${row.review_status}`) }}</span>
            </div>
            <div v-if="row.media_files?.length" class="flex flex-wrap gap-2">
              <EvidenceMediaThumb
                v-for="media in row.media_files"
                :key="media.id"
                :url="media.url"
                :file-type="media.file_type"
                @expired="refreshMediaUrls"
              />
            </div>
            <dl v-if="Object.keys(row.observations || {}).length" class="text-sm">
              <div v-for="(value, code) in row.observations" :key="code" class="flex gap-2">
                <dt class="font-medium text-gray-800">{{ labelFor(String(code)) }}:</dt>
                <dd class="text-gray-700">{{ displayValue(String(code), value) }}</dd>
              </div>
            </dl>
            <p v-if="row.note" class="text-sm text-gray-700">{{ row.note }}</p>
          </li>
        </ul>
      </section>
    </template>
  </div>
</template>
