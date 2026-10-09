<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '@/components/common/AppButton.vue'
import type { ConsentPayload, PublicConsentForm } from '@/types/research'

/**
 * The informed-consent step: the consent text, what the data is used for,
 * whether open answers may be processed by AI, and the two required
 * confirmations. Emits `accept` with the payload the API expects; the
 * parent performs the request (and shows `error` / `submitting`).
 */
const props = defineProps<{
  form: PublicConsentForm
  submitting?: boolean
  error?: string | null
}>()

const emit = defineEmits<{ accept: [payload: ConsentPayload] }>()
const { t } = useI18n()

const readConfirmed = ref(false)
const adultConfirmed = ref(false)

// A different version on screen must be confirmed afresh.
watch(
  () => props.form.version,
  () => {
    readConfirmed.value = false
    adultConfirmed.value = false
  },
)

const canAccept = computed(() => readConfirmed.value && adultConfirmed.value && !props.submitting)

function accept() {
  if (!canAccept.value) return
  emit('accept', { version: props.form.version, adult_confirmed: true })
}

const paragraphs = computed(() =>
  (props.form.body || '')
    .split(/\n{2,}/)
    .map((p) => p.trim())
    .filter(Boolean),
)
</script>

<template>
  <section class="space-y-4" aria-labelledby="consent-title">
    <div>
      <h2 id="consent-title" class="text-xl font-semibold text-gray-900">{{ form.title }}</h2>
      <p class="text-sm text-gray-500">{{ t('research.consent.version', { version: form.version }) }}</p>
    </div>

    <div class="max-h-96 overflow-y-auto rounded-lg border border-gray-200 bg-gray-50 p-4 space-y-3 text-gray-800" tabindex="0">
      <p v-for="(paragraph, i) in paragraphs" :key="i" class="whitespace-pre-line">{{ paragraph }}</p>
    </div>

    <div v-if="form.data_uses.length">
      <h3 class="font-medium text-gray-900">{{ t('research.consent.dataUsesTitle') }}</h3>
      <ul class="mt-1 list-disc pl-6 text-gray-700">
        <li v-for="(use, i) in form.data_uses" :key="i">{{ use }}</li>
      </ul>
    </div>

    <p class="rounded-lg border px-4 py-3 text-sm" :class="form.allows_ai_processing ? 'border-amber-200 bg-amber-50 text-amber-900' : 'border-gray-200 bg-white text-gray-700'">
      {{ form.allows_ai_processing ? t('research.consent.aiYes') : t('research.consent.aiNo') }}
    </p>

    <p class="text-sm text-gray-600">{{ t('research.consent.youCanLeave') }}</p>

    <div class="space-y-2">
      <div class="flex items-start gap-3">
        <input id="consent-read" v-model="readConfirmed" type="checkbox" class="mt-1 h-6 w-6 flex-shrink-0" />
        <label for="consent-read" class="min-h-11 text-gray-900">{{ t('research.consent.readConfirm') }}</label>
      </div>
      <div class="flex items-start gap-3">
        <input id="consent-adult" v-model="adultConfirmed" type="checkbox" class="mt-1 h-6 w-6 flex-shrink-0" />
        <label for="consent-adult" class="min-h-11 text-gray-900">{{ t('research.consent.adultConfirm') }}</label>
      </div>
    </div>

    <p v-if="error" role="alert" class="text-sm text-red-700">{{ error }}</p>

    <AppButton
      class="w-full sm:w-auto min-h-11"
      size="lg"
      :disabled="!canAccept"
      :loading="submitting"
      data-test="consent-accept"
      @click="accept"
    >
      {{ t('research.consent.accept') }}
    </AppButton>
  </section>
</template>
