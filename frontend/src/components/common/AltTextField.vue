<script setup lang="ts">
import { computed, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { ALT_TEXT_MAX, isAltTextValid } from '@/utils/altText'

/**
 * Required "texto alternativo" input for an uploaded image (WCAG 1.1.1). The
 * hint explains what to write; the error appears once the field was left
 * (or `showError` forces it, e.g. after a failed "Siguiente").
 */
const props = withDefaults(
  defineProps<{
    /** What the image is, for the label ("Foto 1", the file name...). */
    subject?: string
    showError?: boolean
    compact?: boolean
  }>(),
  { subject: '', showError: false, compact: false },
)

const model = defineModel<string>({ default: '' })
const { t } = useI18n()
const uid = useId()
const id = `alt-${uid}`
const hintId = `${id}-hint`
const errorId = `${id}-error`

const touched = defineModel<boolean>('touched', { default: false })
const invalid = computed(() => !isAltTextValid(model.value))
const showInvalid = computed(() => invalid.value && (touched.value || props.showError))
</script>

<template>
  <div class="space-y-1" data-testid="alt-text-field">
    <label :for="id" class="block text-xs font-semibold text-gray-800">
      {{ subject ? t('a11y.altText.labelFor', { subject }) : t('a11y.altText.label') }}
      <span class="text-red-700" aria-hidden="true">*</span>
    </label>
    <textarea
      :id="id"
      v-model="model"
      :rows="compact ? 2 : 3"
      :maxlength="ALT_TEXT_MAX"
      required
      aria-required="true"
      :aria-invalid="showInvalid ? 'true' : 'false'"
      :aria-describedby="showInvalid ? `${hintId} ${errorId}` : hintId"
      class="w-full min-h-11 rounded-lg border px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
      :class="showInvalid ? 'border-red-600' : 'border-gray-300'"
      :placeholder="t('a11y.altText.placeholder')"
      @blur="touched = true"
    ></textarea>
    <p :id="hintId" class="text-xs text-gray-600">{{ t('a11y.altText.hint') }}</p>
    <p v-if="showInvalid" :id="errorId" class="text-xs font-medium text-red-700" data-testid="alt-text-error">
      {{ t('a11y.altText.required') }}
    </p>
  </div>
</template>
