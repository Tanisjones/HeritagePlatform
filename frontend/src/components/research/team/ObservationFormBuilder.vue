<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import AppButton from '@/components/common/AppButton.vue'
import OptionsEditor from './OptionsEditor.vue'
import { OBSERVATION_FIELD_TYPES, isChoiceType, slugifyCode, type ValidationKey } from '@/utils/researchForms'
import type { ObservationField, ObservationFieldType } from '@/types/research'

/**
 * Builder for a campaign's observation form: the fields participants fill in
 * next to their photo and location. `errors` comes from
 * validateObservationForm (keys `${index}.${property}`).
 */
const props = defineProps<{
  modelValue: ObservationField[]
  errors?: Record<string, ValidationKey>
  disabled?: boolean
}>()
const emit = defineEmits<{ 'update:modelValue': [value: ObservationField[]] }>()
const { t } = useI18n()

function commit(next: ObservationField[]) {
  emit('update:modelValue', next)
}

function patch(index: number, changes: Partial<ObservationField>) {
  const next = props.modelValue.map((f) => ({ ...f }))
  const row = next[index]!
  if (changes.label !== undefined && (!row.code || row.code === slugifyCode(row.label, ''))) {
    row.code = slugifyCode(changes.label, '')
  }
  Object.assign(row, changes)
  if (changes.type !== undefined) {
    if (isChoiceType(changes.type)) row.options = row.options?.length ? row.options : [{ value: '', label: '' }]
    else delete row.options
  }
  commit(next)
}

function add() {
  commit([...props.modelValue, { code: '', label: '', type: 'text', required: false }])
}

function remove(index: number) {
  commit(props.modelValue.filter((_, i) => i !== index))
}

function move(index: number, delta: number) {
  const target = index + delta
  if (target < 0 || target >= props.modelValue.length) return
  const next = [...props.modelValue]
  ;[next[index], next[target]] = [next[target]!, next[index]!]
  commit(next)
}

function err(index: number, prop: string) {
  const key = props.errors?.[`${index}.${prop}`]
  return key ? t(`research.validation.${key}`) : null
}
</script>

<template>
  <fieldset class="space-y-3" :disabled="disabled">
    <legend class="font-medium text-gray-900">{{ t('research.team.builder.title') }}</legend>
    <p class="text-sm text-gray-600">{{ t('research.team.builder.help') }}</p>
    <p v-if="!modelValue.length" class="text-sm text-gray-500">{{ t('research.team.builder.empty') }}</p>

    <div v-for="(field, i) in modelValue" :key="i" class="rounded-lg border border-gray-200 p-4 space-y-3" data-test="builder-row">
      <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div>
          <label :for="`of-label-${i}`" class="block text-sm font-medium text-gray-900">{{ t('research.team.builder.label') }} *</label>
          <input
            :id="`of-label-${i}`"
            :value="field.label"
            type="text"
            class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3"
            @input="patch(i, { label: ($event.target as HTMLInputElement).value })"
          />
          <p v-if="err(i, 'label')" class="text-sm text-red-700">{{ err(i, 'label') }}</p>
        </div>
        <div>
          <label :for="`of-code-${i}`" class="block text-sm font-medium text-gray-900">{{ t('research.team.builder.code') }} *</label>
          <input
            :id="`of-code-${i}`"
            :value="field.code"
            type="text"
            class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3 font-mono text-sm"
            @input="patch(i, { code: ($event.target as HTMLInputElement).value })"
          />
          <p v-if="err(i, 'code')" class="text-sm text-red-700">{{ err(i, 'code') }}</p>
        </div>
        <div>
          <label :for="`of-type-${i}`" class="block text-sm font-medium text-gray-900">{{ t('research.team.builder.type') }}</label>
          <select
            :id="`of-type-${i}`"
            :value="field.type"
            class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3"
            @change="patch(i, { type: ($event.target as HTMLSelectElement).value as ObservationFieldType })"
          >
            <option v-for="type in OBSERVATION_FIELD_TYPES" :key="type" :value="type">{{ t(`research.team.fieldTypes.${type}`) }}</option>
          </select>
        </div>
        <div class="flex items-end">
          <label :for="`of-req-${i}`" class="flex min-h-11 items-center gap-2">
            <input :id="`of-req-${i}`" type="checkbox" class="h-5 w-5" :checked="!!field.required" @change="patch(i, { required: ($event.target as HTMLInputElement).checked })" />
            {{ t('research.team.builder.required') }}
          </label>
        </div>
      </div>
      <OptionsEditor
        v-if="isChoiceType(field.type)"
        :uid="`of-${i}`"
        :model-value="field.options || []"
        :error="err(i, 'options')"
        @update:model-value="(options) => patch(i, { options })"
      />
      <div class="flex flex-wrap gap-1">
        <AppButton variant="ghost" size="sm" class="min-h-11" :disabled="i === 0" :aria-label="t('research.team.builder.moveUp', { n: i + 1 })" @click="move(i, -1)">↑</AppButton>
        <AppButton variant="ghost" size="sm" class="min-h-11" :disabled="i === modelValue.length - 1" :aria-label="t('research.team.builder.moveDown', { n: i + 1 })" @click="move(i, 1)">↓</AppButton>
        <AppButton variant="ghost" size="sm" class="min-h-11 !text-red-700" @click="remove(i)">{{ t('research.team.builder.removeField') }}</AppButton>
      </div>
    </div>

    <AppButton variant="secondary" class="min-h-11" data-test="builder-add" @click="add">+ {{ t('research.team.builder.addField') }}</AppButton>
  </fieldset>
</template>
