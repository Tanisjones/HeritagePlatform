<script setup lang="ts">
/**
 * V3 Fase 1B — export a lesson plan as an LMS package (hp-player runtime).
 *
 * Standard: SCORM 2004 (recommended) / SCORM 1.2 / cmi5. Mode: "Solo para el
 * LMS" (default) or "LMS + estudio" — the package then embeds the study's
 * consent text and a NEW, revocable write-only LRS credential, and only the
 * data of learners who accept reaches the study. Optional pass mark (%).
 * GET /lesson-plans/{id}/export-scorm/?variant=&study=&mastery= (blob).
 */
import { computed, nextTick, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  blobErrorMessage,
  buildPackageExportParams,
  learningLookupService,
  lessonPackageService,
} from '@/services/learning'
import { saveBlob, slugifyFilename } from '@/utils/download'
import { useToast } from '@/composables/useDialogs'
import type { PackageVariant, StudySummary } from '@/types/learning'
import AppButton from '@/components/common/AppButton.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'

const props = defineProps<{ open: boolean; planId: string; planTitle?: string }>()
const emit = defineEmits<{ close: [] }>()

const { t } = useI18n()
const toast = useToast()
const uid = useId()

const VARIANTS: PackageVariant[] = ['scorm2004', 'scorm12', 'cmi5']
const DATA_ROLES = ['lead', 'researcher']

const variant = ref<PackageVariant>('scorm2004')
const mode = ref<'lms' | 'study'>('lms')
const studyId = ref('')
const masteryPercent = ref<string | number>('')
const error = ref<string | null>(null)
const downloading = ref(false)

const studies = ref<StudySummary[]>([])
const studiesLoaded = ref(false)
const studiesLoading = ref(false)
const studiesError = ref<string | null>(null)
const dataStudies = computed(() => studies.value.filter((s) => s.my_role && DATA_ROLES.includes(s.my_role)))
const selectedStudy = computed(() => dataStudies.value.find((s) => s.id === studyId.value) ?? null)

const dialogRef = ref<HTMLElement | null>(null)

async function loadStudies() {
  if (studiesLoaded.value || studiesLoading.value) return
  studiesLoading.value = true
  studiesError.value = null
  try {
    studies.value = await learningLookupService.myStudies()
    studiesLoaded.value = true
    const firstActive = dataStudies.value.find((s) => s.status === 'active')
    if (!studyId.value && firstActive) studyId.value = firstActive.id
  } catch {
    studiesError.value = t('learning.export.studiesError')
  } finally {
    studiesLoading.value = false
  }
}

watch(mode, (value) => {
  error.value = null
  if (value === 'study') void loadStudies()
})

watch(
  () => props.open,
  async (isOpen) => {
    if (!isOpen) return
    error.value = null
    await nextTick()
    dialogRef.value?.querySelector<HTMLElement>('input, select, button')?.focus()
  },
  { immediate: true },
)

const canDownload = computed(() => mode.value === 'lms' || !!selectedStudy.value)

async function download() {
  error.value = null
  let params
  try {
    params = buildPackageExportParams({
      variant: variant.value,
      study: mode.value === 'study' ? studyId.value || null : null,
      masteryPercent: masteryPercent.value,
    })
  } catch {
    error.value = t('learning.export.masteryInvalid')
    return
  }
  if (mode.value === 'study' && !params.study) {
    error.value = t('learning.export.pickStudy')
    return
  }
  downloading.value = true
  try {
    const res = await lessonPackageService.export(props.planId, params)
    const suffix = params.study ? `${variant.value}-estudio` : variant.value
    saveBlob(res.data as Blob, `${slugifyFilename(props.planTitle || '', 'lesson-plan')}-${suffix}.zip`)
    toast.success(t(params.study ? 'learning.export.doneStudy' : 'learning.export.done'), params.study ? 7000 : undefined)
    emit('close')
  } catch (e) {
    error.value = await blobErrorMessage(e, t('learning.export.failed'))
  } finally {
    downloading.value = false
  }
}
</script>

<template>
  <div
    v-if="open"
    class="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/40 sm:p-4"
    @click.self="emit('close')"
    @keydown.esc="emit('close')"
  >
    <div
      ref="dialogRef"
      class="bg-white w-full sm:max-w-lg rounded-t-2xl sm:rounded-xl shadow-xl p-5 max-h-[92vh] overflow-y-auto"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="`${uid}-title`"
    >
      <h2 :id="`${uid}-title`" class="text-lg font-semibold text-gray-900">{{ t('learning.export.title') }}</h2>
      <p v-if="planTitle" class="text-sm text-gray-600">{{ planTitle }}</p>

      <fieldset class="mt-4">
        <legend class="text-sm font-medium text-gray-800 mb-2">{{ t('learning.export.standard') }}</legend>
        <div class="space-y-2">
          <label
            v-for="v in VARIANTS"
            :key="v"
            class="flex items-start gap-3 p-3 border rounded-lg cursor-pointer min-h-[44px]"
            :class="variant === v ? 'border-primary-500 bg-primary-50' : 'border-gray-200'"
          >
            <input v-model="variant" type="radio" :name="`${uid}-variant`" :value="v" class="mt-1 h-4 w-4" />
            <span>
              <span class="block text-sm font-medium text-gray-900">{{ t(`learning.export.variants.${v}`) }}</span>
              <span class="block text-xs text-gray-500">{{ t(`learning.export.variantHelp.${v}`) }}</span>
            </span>
          </label>
        </div>
      </fieldset>

      <fieldset class="mt-5">
        <legend class="text-sm font-medium text-gray-800 mb-2">{{ t('learning.export.mode') }}</legend>
        <div class="space-y-2">
          <label
            class="flex items-start gap-3 p-3 border rounded-lg cursor-pointer min-h-[44px]"
            :class="mode === 'lms' ? 'border-primary-500 bg-primary-50' : 'border-gray-200'"
          >
            <input v-model="mode" type="radio" :name="`${uid}-mode`" value="lms" class="mt-1 h-4 w-4" />
            <span>
              <span class="block text-sm font-medium text-gray-900">{{ t('learning.export.modeLms') }}</span>
              <span class="block text-xs text-gray-500">{{ t('learning.export.modeLmsHelp') }}</span>
            </span>
          </label>
          <label
            class="flex items-start gap-3 p-3 border rounded-lg cursor-pointer min-h-[44px]"
            :class="mode === 'study' ? 'border-primary-500 bg-primary-50' : 'border-gray-200'"
          >
            <input v-model="mode" type="radio" :name="`${uid}-mode`" value="study" class="mt-1 h-4 w-4" />
            <span>
              <span class="block text-sm font-medium text-gray-900">{{ t('learning.export.modeStudy') }}</span>
              <span class="block text-xs text-gray-500">{{ t('learning.export.modeStudyHelp') }}</span>
            </span>
          </label>
        </div>
      </fieldset>

      <div v-if="mode === 'study'" class="mt-4 space-y-3">
        <div v-if="studiesLoading" class="flex justify-center py-3"><BaseSpinner class="h-5 w-5 text-primary-600" /></div>
        <ErrorBanner v-else-if="studiesError" :message="studiesError" dense @retry="loadStudies" />
        <p v-else-if="!dataStudies.length" class="text-sm text-gray-600 bg-gray-50 rounded-lg px-3 py-2">
          {{ t('learning.export.noStudies') }}
        </p>
        <div v-else>
          <label :for="`${uid}-study`" class="block text-sm font-medium text-gray-700 mb-1">
            {{ t('learning.export.study') }}
          </label>
          <select
            :id="`${uid}-study`"
            v-model="studyId"
            class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px]"
          >
            <option value="" disabled>{{ t('learning.export.pickStudy') }}</option>
            <option v-for="s in dataStudies" :key="s.id" :value="s.id" :disabled="s.status !== 'active'">
              {{ s.title }}{{ s.status !== 'active' ? ` (${t('learning.export.notActive')})` : '' }}
            </option>
          </select>
        </div>
        <div class="text-sm text-gray-700 bg-blue-50 border border-blue-100 rounded-lg px-3 py-2 space-y-1">
          <p>{{ t('learning.export.consentExplain') }}</p>
          <p>{{ t('learning.export.credentialExplain') }}</p>
        </div>
      </div>

      <div class="mt-5">
        <label :for="`${uid}-mastery`" class="block text-sm font-medium text-gray-700 mb-1">
          {{ t('learning.export.mastery') }}
        </label>
        <input
          :id="`${uid}-mastery`"
          v-model="masteryPercent"
          type="number"
          min="0"
          max="100"
          step="1"
          inputmode="numeric"
          class="w-32 px-3 py-2 border border-gray-300 rounded-lg min-h-[44px]"
          :aria-describedby="`${uid}-mastery-help`"
        />
        <p :id="`${uid}-mastery-help`" class="mt-1 text-xs text-gray-500">{{ t('learning.export.masteryHelp') }}</p>
      </div>

      <div aria-live="polite" class="mt-3">
        <ErrorBanner :message="error" :retryable="false" dense />
      </div>

      <div class="mt-5 flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <AppButton variant="ghost" class="min-h-[44px]" @click="emit('close')">{{ t('common.cancel') }}</AppButton>
        <AppButton class="min-h-[44px]" :loading="downloading" :disabled="!canDownload" @click="download">
          {{ t('learning.export.download') }}
        </AppButton>
      </div>
    </div>
  </div>
</template>
