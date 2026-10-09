<script setup lang="ts">
import { scrollBehaviorPreference } from '@/utils/a11y'
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { participationService } from '@/services/research'
import { extractApiError } from '@/utils/apiError'
import { cleanAnswers, validateAnswers, type FieldErrors } from '@/utils/researchForms'
import AppButton from '@/components/common/AppButton.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import ResearchFieldInput from '@/components/research/ResearchFieldInput.vue'
import type { AnswerValue, PublicInstrument } from '@/types/research'

/**
 * /estudios/cuestionarios/:id — one questionnaire, answered once. The server
 * only serves it to consenting participants of an active study.
 */
const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const instrument = ref<PublicInstrument | null>(null)
const loading = ref(true)
const loadError = ref<string | null>(null)
const unavailable = ref(false)
const answers = reactive<Record<string, AnswerValue>>({})
const errors = ref<FieldErrors>({})
const serverErrors = ref<Record<string, string>>({})
const submitError = ref<string | null>(null)
const submitting = ref(false)
const done = ref<'submitted' | 'already' | null>(null)

const id = computed(() => String(route.params.id || ''))
const items = computed(() => [...(instrument.value?.items || [])].sort((a, b) => (a.order ?? 0) - (b.order ?? 0)))

function errorFor(code: string): string | null {
  const key = errors.value[code]
  if (key) return t(`research.validation.${key}`)
  return serverErrors.value[code] ?? null
}

async function load() {
  loading.value = true
  loadError.value = null
  unavailable.value = false
  try {
    instrument.value = await participationService.instrument(id.value)
  } catch (e: unknown) {
    const status = (e as { response?: { status?: number } })?.response?.status
    if (status === 403 || status === 404) unavailable.value = true
    else loadError.value = extractApiError(e, t('research.questionnaire.loadError'))
  } finally {
    loading.value = false
  }
}

function isAlreadyAnswered(data: unknown): boolean {
  // The one-shot refusal is a bare ValidationError (a list), unlike the
  // per-item {answers: {...}} validation errors.
  if (Array.isArray(data)) return true
  if (typeof data === 'string') return /already/i.test(data)
  return false
}

async function submit() {
  if (!instrument.value) return
  serverErrors.value = {}
  submitError.value = null
  errors.value = validateAnswers(items.value, answers)
  const firstInvalid = items.value.find((item) => errors.value[item.code])
  if (firstInvalid) {
    document.getElementById(`q-${firstInvalid.code}`)?.scrollIntoView?.({ behavior: scrollBehaviorPreference(), block: 'center' })
    return
  }
  submitting.value = true
  try {
    await participationService.answer(instrument.value.id, cleanAnswers(items.value, answers))
    done.value = 'submitted'
  } catch (e: unknown) {
    const response = (e as { response?: { status?: number; data?: unknown } })?.response
    if (response?.status === 400 && isAlreadyAnswered(response.data)) {
      done.value = 'already'
    } else if (response?.status === 400 && response.data && typeof response.data === 'object') {
      const perItem = (response.data as { answers?: unknown }).answers
      if (perItem && typeof perItem === 'object' && !Array.isArray(perItem)) {
        serverErrors.value = Object.fromEntries(
          Object.entries(perItem as Record<string, unknown>).map(([k, v]) => [k, Array.isArray(v) ? String(v[0]) : String(v)]),
        )
      }
      submitError.value = t('research.questionnaire.fixErrors')
    } else {
      submitError.value = extractApiError(e, t('research.questionnaire.submitError'))
    }
  } finally {
    submitting.value = false
  }
}

function back() {
  if (window.history.length > 1) router.back()
  else router.push('/estudios')
}

onMounted(load)
</script>

<template>
  <div class="mx-auto max-w-2xl px-4 py-6 sm:py-10">
    <div v-if="loading" class="flex justify-center py-12">
      <BaseSpinner class="h-10 w-10 text-primary-600" />
    </div>

    <ErrorBanner v-else-if="loadError" :message="loadError" @retry="load" />

    <div v-else-if="unavailable" class="rounded-lg bg-white p-6 shadow-md space-y-3">
      <h1 class="text-xl font-bold text-gray-900">{{ t('research.questionnaire.unavailableTitle') }}</h1>
      <p class="text-gray-700">{{ t('research.questionnaire.unavailableBody') }}</p>
      <router-link to="/estudios" class="inline-flex min-h-11 items-center text-primary-700 underline">{{ t('research.myStudies.title') }}</router-link>
    </div>

    <div v-else-if="done" class="rounded-lg bg-white p-6 shadow-md space-y-3 text-center" role="status">
      <h1 class="text-2xl font-bold text-gray-900">
        {{ done === 'submitted' ? t('research.questionnaire.thanksTitle') : t('research.questionnaire.alreadyTitle') }}
      </h1>
      <p class="text-gray-700">
        {{ done === 'submitted' ? t('research.questionnaire.thanksBody') : t('research.questionnaire.alreadyBody') }}
      </p>
      <AppButton class="min-h-11" @click="back">{{ t('common.back') }}</AppButton>
    </div>

    <form v-else-if="instrument" class="space-y-6" novalidate @submit.prevent="submit">
      <header class="space-y-2">
        <h1 class="text-2xl font-bold text-gray-900">{{ instrument.title }}</h1>
        <p v-if="instrument.instructions" class="whitespace-pre-line text-gray-700">{{ instrument.instructions }}</p>
        <p class="text-sm text-gray-500">{{ t('research.questionnaire.oneShot') }}</p>
      </header>

      <ol class="space-y-6">
        <li v-for="(item, index) in items" :id="`q-${item.code}`" :key="item.code" class="rounded-lg bg-white p-4 shadow-sm">
          <p class="mb-1 text-xs text-gray-500">{{ t('research.questionnaire.questionN', { n: index + 1, total: items.length }) }}</p>
          <ResearchFieldInput
            v-model="answers[item.code]"
            :uid="`answer-${item.code}`"
            :type="item.item_type"
            :label="item.prompt"
            :required="item.required"
            :options="item.options"
            :scale="item.scale"
            :multiline="item.item_type === 'text'"
            :error="errorFor(item.code)"
          />
        </li>
      </ol>

      <p v-if="submitError" role="alert" class="text-red-700">{{ submitError }}</p>

      <AppButton type="submit" size="lg" class="w-full sm:w-auto min-h-11" :loading="submitting">
        {{ t('research.questionnaire.submit') }}
      </AppButton>
    </form>
  </div>
</template>
