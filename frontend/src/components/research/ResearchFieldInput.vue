<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { AnswerValue, ChoiceOption, LikertScale } from '@/types/research'
import { likertRange } from '@/utils/researchForms'

/**
 * One question of a questionnaire or one field of an observation form.
 * Choice/likert/boolean render as a fieldset (legend = the prompt); text and
 * number as a labelled control. Every control gets a stable id from `uid`.
 * Touch targets are ≥ 44px.
 */
const props = defineProps<{
  uid: string
  type: 'likert' | 'single_choice' | 'multiple_choice' | 'text' | 'number' | 'boolean'
  label: string
  required?: boolean
  options?: ChoiceOption[]
  scale?: LikertScale
  modelValue: AnswerValue | undefined
  error?: string | null
  /** Long text (textarea) instead of a single line. */
  multiline?: boolean
  disabled?: boolean
}>()

const emit = defineEmits<{ 'update:modelValue': [value: AnswerValue] }>()
const { t } = useI18n()

const errorId = computed(() => `${props.uid}-error`)

const likertPoints = computed(() => {
  const { min, max } = likertRange(props.scale)
  const points: Array<{ value: number; label: string | null }> = []
  for (let v = min; v <= max; v++) points.push({ value: v, label: props.scale?.labels?.[String(v)] ?? null })
  return points
})

const selectedMany = computed<string[]>(() => (Array.isArray(props.modelValue) ? props.modelValue.map(String) : []))

function toggle(value: string, checked: boolean) {
  const next = new Set(selectedMany.value)
  if (checked) next.add(value)
  else next.delete(value)
  // Keep the options' order rather than click order.
  emit('update:modelValue', (props.options || []).map((o) => String(o.value)).filter((v) => next.has(v)))
}

function onNumber(event: Event) {
  const raw = (event.target as HTMLInputElement).value
  if (raw === '') return emit('update:modelValue', null)
  const n = Number(raw)
  emit('update:modelValue', Number.isFinite(n) ? n : null)
}
</script>

<template>
  <div class="space-y-2">
    <!-- Grouped controls -->
    <fieldset
      v-if="type === 'likert' || type === 'single_choice' || type === 'multiple_choice' || type === 'boolean'"
      :aria-describedby="error ? errorId : undefined"
      :aria-invalid="error ? 'true' : undefined"
      :disabled="disabled"
    >
      <legend class="font-medium text-gray-900 mb-2">
        {{ label }}
        <span v-if="required" class="text-red-600" aria-hidden="true">*</span>
        <span v-if="required" class="sr-only">({{ t('research.form.required') }})</span>
      </legend>

      <div v-if="type === 'likert'" class="flex flex-wrap gap-2">
        <label
          v-for="point in likertPoints"
          :key="point.value"
          :for="`${uid}-${point.value}`"
          class="flex min-h-11 min-w-11 flex-col items-center justify-center rounded-lg border px-3 py-2 cursor-pointer text-sm focus-within:ring-2 focus-within:ring-primary-500"
          :class="modelValue === point.value ? 'border-primary-600 bg-primary-50 text-primary-800' : 'border-gray-300 hover:bg-gray-50'"
        >
          <input
            :id="`${uid}-${point.value}`"
            type="radio"
            class="sr-only"
            :name="uid"
            :value="point.value"
            :checked="modelValue === point.value"
            @change="emit('update:modelValue', point.value)"
          />
          <span class="font-semibold">{{ point.value }}</span>
          <span v-if="point.label" class="text-xs text-gray-600 max-w-24 text-center">{{ point.label }}</span>
        </label>
      </div>

      <div v-else-if="type === 'single_choice'" class="space-y-1">
        <label
          v-for="option in options || []"
          :key="option.value"
          :for="`${uid}-${option.value}`"
          class="flex min-h-11 items-center gap-3 rounded-lg px-2 hover:bg-gray-50 cursor-pointer"
        >
          <input
            :id="`${uid}-${option.value}`"
            type="radio"
            class="h-5 w-5"
            :name="uid"
            :value="option.value"
            :checked="String(modelValue) === String(option.value)"
            @change="emit('update:modelValue', String(option.value))"
          />
          <span>{{ option.label }}</span>
        </label>
      </div>

      <div v-else-if="type === 'multiple_choice'" class="space-y-1">
        <label
          v-for="option in options || []"
          :key="option.value"
          :for="`${uid}-${option.value}`"
          class="flex min-h-11 items-center gap-3 rounded-lg px-2 hover:bg-gray-50 cursor-pointer"
        >
          <input
            :id="`${uid}-${option.value}`"
            type="checkbox"
            class="h-5 w-5"
            :value="option.value"
            :checked="selectedMany.includes(String(option.value))"
            @change="toggle(String(option.value), ($event.target as HTMLInputElement).checked)"
          />
          <span>{{ option.label }}</span>
        </label>
      </div>

      <div v-else class="flex gap-2">
        <label
          v-for="choice in [true, false]"
          :key="String(choice)"
          :for="`${uid}-${choice}`"
          class="flex min-h-11 min-w-20 items-center justify-center gap-2 rounded-lg border px-4 cursor-pointer focus-within:ring-2 focus-within:ring-primary-500"
          :class="modelValue === choice ? 'border-primary-600 bg-primary-50 text-primary-800' : 'border-gray-300 hover:bg-gray-50'"
        >
          <input
            :id="`${uid}-${choice}`"
            type="radio"
            class="sr-only"
            :name="uid"
            :checked="modelValue === choice"
            @change="emit('update:modelValue', choice)"
          />
          {{ choice ? t('research.form.yes') : t('research.form.no') }}
        </label>
      </div>
    </fieldset>

    <!-- Single controls -->
    <template v-else>
      <label :for="uid" class="block font-medium text-gray-900">
        {{ label }}
        <span v-if="required" class="text-red-600" aria-hidden="true">*</span>
        <span v-if="required" class="sr-only">({{ t('research.form.required') }})</span>
      </label>
      <input
        v-if="type === 'number'"
        :id="uid"
        type="number"
        inputmode="decimal"
        step="any"
        class="block w-full min-h-11 rounded-lg border border-gray-300 px-3 focus:border-primary-500 focus:ring-primary-500"
        :value="typeof modelValue === 'number' ? modelValue : ''"
        :aria-invalid="error ? 'true' : undefined"
        :aria-describedby="error ? errorId : undefined"
        :disabled="disabled"
        @input="onNumber"
      />
      <textarea
        v-else-if="multiline"
        :id="uid"
        rows="4"
        class="block w-full rounded-lg border border-gray-300 px-3 py-2 focus:border-primary-500 focus:ring-primary-500"
        :value="typeof modelValue === 'string' ? modelValue : ''"
        :aria-invalid="error ? 'true' : undefined"
        :aria-describedby="error ? errorId : undefined"
        :disabled="disabled"
        @input="emit('update:modelValue', ($event.target as HTMLTextAreaElement).value)"
      />
      <input
        v-else
        :id="uid"
        type="text"
        class="block w-full min-h-11 rounded-lg border border-gray-300 px-3 focus:border-primary-500 focus:ring-primary-500"
        :value="typeof modelValue === 'string' ? modelValue : ''"
        :aria-invalid="error ? 'true' : undefined"
        :aria-describedby="error ? errorId : undefined"
        :disabled="disabled"
        @input="emit('update:modelValue', ($event.target as HTMLInputElement).value)"
      />
    </template>

    <p v-if="error" :id="errorId" class="text-sm text-red-700">{{ error }}</p>
  </div>
</template>
