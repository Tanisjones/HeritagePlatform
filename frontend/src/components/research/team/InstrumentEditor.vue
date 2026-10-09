<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '@/components/common/AppButton.vue'
import OptionsEditor from './OptionsEditor.vue'
import {
  CODE_PATTERN,
  INSTRUMENT_ITEM_TYPES,
  isChoiceType,
  normaliseInstrumentItems,
  validateInstrumentItems,
  type ValidationKey,
} from '@/utils/researchForms'
import type { Instrument, InstrumentItem, InstrumentItemType, InstrumentKind, InstrumentWrite } from '@/types/research'

/**
 * Create/edit an instrument and its items. Once it has responses the items
 * are locked (answers must stay comparable): only title, instructions and
 * "open for responses" can change, and the save omits `items`.
 */
const props = defineProps<{ studyId: string; instrument?: Instrument | null; saving?: boolean; error?: string | null }>()
const emit = defineEmits<{ save: [payload: InstrumentWrite]; cancel: [] }>()
const { t } = useI18n()

const locked = computed(() => !!props.instrument?.is_locked)
const KINDS: InstrumentKind[] = ['survey', 'pretest', 'posttest']

function cloneItem(item: InstrumentItem): InstrumentItem {
  return {
    code: item.code,
    item_type: item.item_type,
    prompt: item.prompt,
    options: (item.options || []).map((o) => ({ ...o })),
    scale: { min: item.scale?.min ?? 1, max: item.scale?.max ?? 5, labels: { ...(item.scale?.labels || {}) } },
    required: item.required,
    correct: Array.isArray(item.correct) ? [...item.correct] : item.correct ?? null,
  }
}

const meta = reactive({
  code: props.instrument?.code ?? '',
  title: props.instrument?.title ?? '',
  instructions: props.instrument?.instructions ?? '',
  kind: (props.instrument?.kind ?? 'survey') as InstrumentKind,
  is_open: props.instrument?.is_open ?? false,
})
const items = ref<InstrumentItem[]>(
  [...(props.instrument?.items || [])].sort((a, b) => (a.order ?? 0) - (b.order ?? 0)).map(cloneItem),
)
const errors = ref<Record<string, ValidationKey>>({})
const metaError = ref<string | null>(null)

function newItem(): InstrumentItem {
  return { code: `q${items.value.length + 1}`, item_type: 'likert', prompt: '', options: [], scale: { min: 1, max: 5, labels: {} }, required: true, correct: null }
}

function setType(item: InstrumentItem, type: InstrumentItemType) {
  item.item_type = type
  if (isChoiceType(type) && !item.options.length) item.options = [{ value: '', label: '' }]
  item.correct = null
}

function move(index: number, delta: number) {
  const target = index + delta
  if (target < 0 || target >= items.value.length) return
  const next = [...items.value]
  ;[next[index], next[target]] = [next[target]!, next[index]!]
  items.value = next
}

function err(index: number, prop: string) {
  const key = errors.value[`${index}.${prop}`]
  return key ? t(`research.validation.${key}`) : null
}

function toggleCorrect(item: InstrumentItem, value: string, checked: boolean) {
  const current = new Set(Array.isArray(item.correct) ? (item.correct as string[]) : [])
  if (checked) current.add(value)
  else current.delete(value)
  item.correct = [...current]
}

function likertLabel(item: InstrumentItem, point: 'min' | 'max') {
  const v = String(point === 'min' ? item.scale.min ?? 1 : item.scale.max ?? 5)
  return item.scale.labels?.[v] ?? ''
}

function setLikertLabel(item: InstrumentItem, point: 'min' | 'max', text: string) {
  const v = String(point === 'min' ? item.scale.min ?? 1 : item.scale.max ?? 5)
  item.scale.labels = { ...(item.scale.labels || {}), [v]: text }
}

function submit() {
  metaError.value = null
  if (!meta.title.trim() || !meta.code.trim()) {
    metaError.value = t('research.team.instruments.missing')
    return
  }
  if (!CODE_PATTERN.test(meta.code.trim())) {
    metaError.value = t('research.validation.codeFormat')
    return
  }
  const payload: InstrumentWrite = {
    study: props.studyId,
    code: meta.code.trim(),
    title: meta.title.trim(),
    instructions: meta.instructions.trim(),
    kind: meta.kind,
    is_open: meta.is_open,
  }
  if (!locked.value) {
    errors.value = validateInstrumentItems(items.value)
    if (Object.keys(errors.value).length) {
      metaError.value = t('research.team.instruments.fixItems')
      return
    }
    payload.items = normaliseInstrumentItems(items.value)
  }
  emit('save', payload)
}
</script>

<template>
  <form class="space-y-5" novalidate @submit.prevent="submit">
    <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
      <div>
        <label for="in-title" class="block text-sm font-medium text-gray-900">{{ t('research.team.instruments.titleField') }} *</label>
        <input id="in-title" v-model="meta.title" type="text" maxlength="200" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3" />
      </div>
      <div>
        <label for="in-code" class="block text-sm font-medium text-gray-900">{{ t('research.team.instruments.code') }} *</label>
        <input id="in-code" v-model="meta.code" type="text" maxlength="60" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3 font-mono text-sm" aria-describedby="in-code-help" />
        <p id="in-code-help" class="mt-1 text-xs text-gray-500">{{ t('research.team.instruments.codeHelp') }}</p>
      </div>
      <div>
        <label for="in-kind" class="block text-sm font-medium text-gray-900">{{ t('research.team.instruments.kind') }}</label>
        <select id="in-kind" v-model="meta.kind" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3">
          <option v-for="kind in KINDS" :key="kind" :value="kind">{{ t(`research.team.instruments.kinds.${kind}`) }}</option>
        </select>
      </div>
      <div class="flex items-end">
        <label for="in-open" class="flex min-h-11 items-center gap-2">
          <input id="in-open" v-model="meta.is_open" type="checkbox" class="h-5 w-5" />
          {{ t('research.team.instruments.isOpen') }}
        </label>
      </div>
      <div class="sm:col-span-2">
        <label for="in-instr" class="block text-sm font-medium text-gray-900">{{ t('research.team.instruments.instructions') }}</label>
        <textarea id="in-instr" v-model="meta.instructions" rows="3" class="mt-1 block w-full rounded-lg border border-gray-300 px-3 py-2" />
      </div>
    </div>

    <p v-if="locked" class="rounded-lg bg-gray-100 p-3 text-sm text-gray-800">🔒 {{ t('research.team.instruments.lockedHelp') }}</p>

    <fieldset class="space-y-3" :disabled="locked">
      <legend class="font-medium text-gray-900">{{ t('research.team.instruments.items') }}</legend>
      <p v-if="!items.length" class="text-sm text-gray-500">{{ t('research.team.instruments.noItems') }}</p>
      <div v-for="(item, i) in items" :key="i" class="rounded-lg border border-gray-200 p-4 space-y-3">
        <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div>
            <label :for="`it-code-${i}`" class="block text-sm font-medium text-gray-900">{{ t('research.team.instruments.itemCode') }} *</label>
            <input :id="`it-code-${i}`" v-model="item.code" type="text" maxlength="60" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3 font-mono text-sm" />
            <p v-if="err(i, 'code')" class="text-sm text-red-700">{{ err(i, 'code') }}</p>
          </div>
          <div>
            <label :for="`it-type-${i}`" class="block text-sm font-medium text-gray-900">{{ t('research.team.builder.type') }}</label>
            <select :id="`it-type-${i}`" :value="item.item_type" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3" @change="setType(item, ($event.target as HTMLSelectElement).value as InstrumentItemType)">
              <option v-for="type in INSTRUMENT_ITEM_TYPES" :key="type" :value="type">{{ t(`research.team.itemTypes.${type}`) }}</option>
            </select>
          </div>
          <div class="flex items-end">
            <label :for="`it-req-${i}`" class="flex min-h-11 items-center gap-2">
              <input :id="`it-req-${i}`" v-model="item.required" type="checkbox" class="h-5 w-5" />
              {{ t('research.team.builder.required') }}
            </label>
          </div>
        </div>
        <div>
          <label :for="`it-prompt-${i}`" class="block text-sm font-medium text-gray-900">{{ t('research.team.instruments.prompt') }} *</label>
          <textarea :id="`it-prompt-${i}`" v-model="item.prompt" rows="2" class="mt-1 block w-full rounded-lg border border-gray-300 px-3 py-2" />
          <p v-if="err(i, 'prompt')" class="text-sm text-red-700">{{ err(i, 'prompt') }}</p>
        </div>

        <OptionsEditor v-if="isChoiceType(item.item_type)" v-model="item.options" :uid="`it-${i}`" :error="err(i, 'options')" />

        <div v-if="item.item_type === 'likert'" class="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div>
            <label :for="`it-min-${i}`" class="block text-sm font-medium text-gray-900">{{ t('research.team.instruments.scaleMin') }}</label>
            <input :id="`it-min-${i}`" v-model.number="item.scale.min" type="number" step="1" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3" />
          </div>
          <div>
            <label :for="`it-max-${i}`" class="block text-sm font-medium text-gray-900">{{ t('research.team.instruments.scaleMax') }}</label>
            <input :id="`it-max-${i}`" v-model.number="item.scale.max" type="number" step="1" max="11" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3" />
          </div>
          <div>
            <label :for="`it-minl-${i}`" class="block text-sm font-medium text-gray-900">{{ t('research.team.instruments.scaleMinLabel') }}</label>
            <input :id="`it-minl-${i}`" :value="likertLabel(item, 'min')" type="text" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3" @input="setLikertLabel(item, 'min', ($event.target as HTMLInputElement).value)" />
          </div>
          <div>
            <label :for="`it-maxl-${i}`" class="block text-sm font-medium text-gray-900">{{ t('research.team.instruments.scaleMaxLabel') }}</label>
            <input :id="`it-maxl-${i}`" :value="likertLabel(item, 'max')" type="text" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3" @input="setLikertLabel(item, 'max', ($event.target as HTMLInputElement).value)" />
          </div>
          <p v-if="err(i, 'scale')" class="col-span-full text-sm text-red-700">{{ err(i, 'scale') }}</p>
        </div>

        <!-- Correct answer (knowledge tests) -->
        <div v-if="item.item_type !== 'text'">
          <template v-if="item.item_type === 'single_choice'">
            <label :for="`it-correct-${i}`" class="block text-sm font-medium text-gray-900">{{ t('research.team.instruments.correct') }}</label>
            <select :id="`it-correct-${i}`" v-model="item.correct" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3 sm:w-1/2">
              <option :value="null">{{ t('research.team.instruments.noCorrect') }}</option>
              <option v-for="o in item.options.filter((o) => o.value)" :key="o.value" :value="o.value">{{ o.label || o.value }}</option>
            </select>
          </template>
          <fieldset v-else-if="item.item_type === 'multiple_choice'">
            <legend class="text-sm font-medium text-gray-900">{{ t('research.team.instruments.correct') }}</legend>
            <label v-for="o in item.options.filter((o) => o.value)" :key="o.value" :for="`it-correct-${i}-${o.value}`" class="mr-4 inline-flex min-h-11 items-center gap-2">
              <input
                :id="`it-correct-${i}-${o.value}`"
                type="checkbox"
                class="h-5 w-5"
                :checked="Array.isArray(item.correct) && (item.correct as string[]).includes(o.value)"
                @change="toggleCorrect(item, o.value, ($event.target as HTMLInputElement).checked)"
              />
              {{ o.label || o.value }}
            </label>
          </fieldset>
          <template v-else>
            <label :for="`it-correct-${i}`" class="block text-sm font-medium text-gray-900">{{ t('research.team.instruments.correct') }}</label>
            <input :id="`it-correct-${i}`" v-model="item.correct" type="number" step="any" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3 sm:w-1/3" />
          </template>
          <p class="mt-1 text-xs text-gray-500">{{ t('research.team.instruments.correctHelp') }}</p>
        </div>

        <div class="flex flex-wrap gap-1">
          <AppButton variant="ghost" size="sm" class="min-h-11" :disabled="i === 0" :aria-label="t('research.team.builder.moveUp', { n: i + 1 })" @click="move(i, -1)">↑</AppButton>
          <AppButton variant="ghost" size="sm" class="min-h-11" :disabled="i === items.length - 1" :aria-label="t('research.team.builder.moveDown', { n: i + 1 })" @click="move(i, 1)">↓</AppButton>
          <AppButton variant="ghost" size="sm" class="min-h-11 !text-red-700" @click="items.splice(i, 1)">{{ t('research.team.instruments.removeItem') }}</AppButton>
        </div>
      </div>
      <AppButton variant="secondary" class="min-h-11" @click="items.push(newItem())">+ {{ t('research.team.instruments.addItem') }}</AppButton>
    </fieldset>

    <p v-if="metaError || error" role="alert" class="text-sm text-red-700">{{ metaError || error }}</p>
    <div class="flex gap-2">
      <AppButton type="submit" class="min-h-11" :loading="saving">{{ t('common.save') }}</AppButton>
      <AppButton variant="ghost" class="min-h-11" @click="emit('cancel')">{{ t('common.cancel') }}</AppButton>
    </div>
  </form>
</template>
