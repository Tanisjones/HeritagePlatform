<script setup lang="ts">
import { computed, useId } from 'vue'

const props = defineProps<{
  modelValue?: string | number
  type?: string
  placeholder?: string
  disabled?: boolean
  error?: string
  label?: string
  /** Accessible name when there is no visible label (e.g. a search box). */
  ariaLabel?: string
  /** id for the <input> (defaults to a generated one, so the label is tied to it). */
  inputId?: string
}>()

defineEmits<{
  'update:modelValue': [value: string]
}>()

const generated = useId()
const id = computed(() => props.inputId || `app-input-${generated}`)
const errorId = computed(() => `${id.value}-error`)
</script>

<template>
  <div class="w-full">
    <label v-if="label" :for="id" class="block text-sm font-medium text-gray-700 mb-1">
      {{ label }}
    </label>
    <input
      :id="id"
      :type="type || 'text'"
      :value="modelValue"
      :placeholder="placeholder"
      :disabled="disabled"
      :aria-label="!label ? ariaLabel || placeholder : undefined"
      :aria-invalid="error ? 'true' : undefined"
      :aria-describedby="error ? errorId : undefined"
      :class="[
        'w-full min-h-11 px-3 py-2 border rounded-lg shadow-sm focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent transition-colors',
        {
          'border-gray-300': !error,
          'border-red-500': error,
          'bg-gray-100 cursor-not-allowed': disabled,
        }
      ]"
      @input="$emit('update:modelValue', ($event.target as HTMLInputElement).value)"
    />
    <p v-if="error" :id="errorId" class="mt-1 text-sm text-red-600">
      {{ error }}
    </p>
  </div>
</template>
