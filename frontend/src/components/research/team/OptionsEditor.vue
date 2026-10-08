<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import AppButton from '@/components/common/AppButton.vue'
import { slugifyCode } from '@/utils/researchForms'
import type { ChoiceOption } from '@/types/research'

/** Edit a list of {value, label} choices (value = what the export stores). */
const props = defineProps<{ uid: string; modelValue: ChoiceOption[]; error?: string | null; disabled?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: ChoiceOption[]] }>()
const { t } = useI18n()

function update(index: number, key: keyof ChoiceOption, value: string) {
  const next = props.modelValue.map((o) => ({ ...o }))
  const row = next[index]!
  // Auto-fill the stored value from the label until the author sets one.
  if (key === 'label' && (!row.value || row.value === slugifyCode(row.label, ''))) row.value = slugifyCode(value, '')
  row[key] = value
  emit('update:modelValue', next)
}

function add() {
  emit('update:modelValue', [...props.modelValue, { value: '', label: '' }])
}

function remove(index: number) {
  emit('update:modelValue', props.modelValue.filter((_, i) => i !== index))
}
</script>

<template>
  <fieldset class="space-y-2" :disabled="disabled">
    <legend class="text-sm font-medium text-gray-900">{{ t('research.team.builder.options') }}</legend>
    <div v-for="(option, i) in modelValue" :key="i" class="grid grid-cols-[1fr_1fr_auto] gap-2">
      <div>
        <label :for="`${uid}-opt-label-${i}`" class="sr-only">{{ t('research.team.builder.optionLabel', { n: i + 1 }) }}</label>
        <input
          :id="`${uid}-opt-label-${i}`"
          :value="option.label"
          type="text"
          :placeholder="t('research.team.builder.optionLabelPlaceholder')"
          class="block w-full min-h-11 rounded-lg border border-gray-300 px-3 text-sm"
          @input="update(i, 'label', ($event.target as HTMLInputElement).value)"
        />
      </div>
      <div>
        <label :for="`${uid}-opt-value-${i}`" class="sr-only">{{ t('research.team.builder.optionValue', { n: i + 1 }) }}</label>
        <input
          :id="`${uid}-opt-value-${i}`"
          :value="option.value"
          type="text"
          :placeholder="t('research.team.builder.optionValuePlaceholder')"
          class="block w-full min-h-11 rounded-lg border border-gray-300 px-3 font-mono text-sm"
          @input="update(i, 'value', ($event.target as HTMLInputElement).value)"
        />
      </div>
      <AppButton variant="ghost" class="min-h-11 min-w-11" :aria-label="t('research.team.builder.removeOption', { n: i + 1 })" @click="remove(i)">×</AppButton>
    </div>
    <AppButton variant="ghost" size="sm" class="min-h-11" @click="add">+ {{ t('research.team.builder.addOption') }}</AppButton>
    <p v-if="error" class="text-sm text-red-700">{{ error }}</p>
  </fieldset>
</template>
