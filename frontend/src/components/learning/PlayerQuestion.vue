<script setup lang="ts">
/**
 * One quiz question in the lesson player: the input for its type, a
 * "Comprobar" button, and the server's formative feedback (aria-live).
 * The learner can change the answer and check again while the attempt is
 * open; `result.is_correct === null` means a teacher will review it.
 */
import { computed, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import type { ActivityQuestion, AnswerResult } from '@/types/learning'

const props = defineProps<{
  question: ActivityQuestion
  number: number
  modelValue: unknown
  result?: AnswerResult | null
  answering?: boolean
  error?: string | null
  disabled?: boolean
}>()
const emit = defineEmits<{ 'update:modelValue': [value: unknown]; check: [] }>()

const { t } = useI18n()
const uid = useId()

const selectedList = computed<string[]>(() =>
  Array.isArray(props.modelValue) ? (props.modelValue as unknown[]).map(String) : [],
)
const hasResponse = computed(() => {
  const v = props.modelValue
  if (Array.isArray(v)) return v.length > 0
  return v !== undefined && v !== null && String(v).trim() !== ''
})

function toggleMultiple(id: string, checked: boolean) {
  const set = new Set(selectedList.value)
  if (checked) set.add(id)
  else set.delete(id)
  emit('update:modelValue', [...set])
}

const status = computed<'correct' | 'incorrect' | 'pending' | null>(() => {
  if (!props.result) return null
  if (props.result.is_correct === null) return 'pending'
  return props.result.is_correct ? 'correct' : 'incorrect'
})
const statusClass: Record<string, string> = {
  correct: 'bg-green-50 border-green-200 text-green-900',
  incorrect: 'bg-red-50 border-red-200 text-red-900',
  pending: 'bg-amber-50 border-amber-200 text-amber-900',
}
</script>

<template>
  <fieldset class="bg-white border border-gray-200 rounded-xl p-4 space-y-3" :disabled="disabled">
    <legend class="sr-only">{{ t('learning.player.questionN', { n: number }) }}</legend>
    <p :id="`${uid}-prompt`" class="font-medium text-gray-900 whitespace-pre-line">
      <span class="text-gray-400 mr-1">{{ number }}.</span>{{ question.prompt }}
      <span v-if="question.points" class="ml-1 text-xs font-normal text-gray-500">
        ({{ t('learning.player.points', question.points) }})
      </span>
    </p>

    <!-- single choice -->
    <div
      v-if="question.question_type === 'single_choice'"
      role="radiogroup"
      :aria-labelledby="`${uid}-prompt`"
      class="space-y-2"
    >
      <label
        v-for="choice in question.choices"
        :key="choice.id"
        class="flex items-center gap-3 p-3 border rounded-lg cursor-pointer min-h-[44px]"
        :class="String(modelValue) === choice.id ? 'border-primary-500 bg-primary-50' : 'border-gray-200'"
      >
        <input
          type="radio"
          class="h-5 w-5"
          :name="`${uid}-choice`"
          :value="choice.id"
          :checked="String(modelValue) === choice.id"
          @change="emit('update:modelValue', choice.id)"
        />
        <span>{{ choice.text }}</span>
      </label>
    </div>

    <!-- multiple choice -->
    <div
      v-else-if="question.question_type === 'multiple_choice'"
      role="group"
      :aria-labelledby="`${uid}-prompt`"
      class="space-y-2"
    >
      <p class="text-xs text-gray-500">{{ t('learning.player.pickAll') }}</p>
      <label
        v-for="choice in question.choices"
        :key="choice.id"
        class="flex items-center gap-3 p-3 border rounded-lg cursor-pointer min-h-[44px]"
        :class="selectedList.includes(choice.id) ? 'border-primary-500 bg-primary-50' : 'border-gray-200'"
      >
        <input
          type="checkbox"
          class="h-5 w-5 rounded"
          :checked="selectedList.includes(choice.id)"
          @change="toggleMultiple(choice.id, ($event.target as HTMLInputElement).checked)"
        />
        <span>{{ choice.text }}</span>
      </label>
    </div>

    <!-- true / false -->
    <div
      v-else-if="question.question_type === 'true_false'"
      role="radiogroup"
      :aria-labelledby="`${uid}-prompt`"
      class="grid grid-cols-2 gap-2"
    >
      <label
        v-for="value in ['true', 'false']"
        :key="value"
        class="flex items-center justify-center gap-2 p-3 border rounded-lg cursor-pointer min-h-[44px]"
        :class="String(modelValue) === value ? 'border-primary-500 bg-primary-50' : 'border-gray-200'"
      >
        <input
          type="radio"
          class="h-5 w-5"
          :name="`${uid}-tf`"
          :value="value"
          :checked="String(modelValue) === value"
          @change="emit('update:modelValue', value)"
        />
        <span>{{ value === 'true' ? t('quiz.true') : t('quiz.false') }}</span>
      </label>
    </div>

    <!-- short answer -->
    <div v-else>
      <label :for="`${uid}-text`" class="sr-only">{{ t('learning.player.yourAnswer') }}</label>
      <textarea
        :id="`${uid}-text`"
        rows="3"
        class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
        :placeholder="t('learning.player.yourAnswer')"
        :value="modelValue == null ? '' : String(modelValue)"
        @input="emit('update:modelValue', ($event.target as HTMLTextAreaElement).value)"
      ></textarea>
    </div>

    <div class="flex items-center gap-3 flex-wrap">
      <button
        type="button"
        class="inline-flex items-center justify-center px-4 rounded-lg bg-primary-600 text-white font-medium min-h-[44px] hover:bg-primary-700 disabled:opacity-50"
        :disabled="!hasResponse || answering || disabled"
        @click="emit('check')"
      >
        {{ answering ? t('learning.player.checking') : result ? t('learning.player.checkAgain') : t('learning.player.check') }}
      </button>
    </div>

    <div aria-live="polite" aria-atomic="true">
      <div
        v-if="status"
        class="border rounded-lg px-3 py-2 text-sm"
        :class="statusClass[status]"
        data-testid="answer-feedback"
      >
        <p class="font-semibold">{{ t(`learning.player.result.${status}`) }}</p>
        <p v-if="result?.feedback" class="mt-1">{{ result.feedback }}</p>
        <p v-if="result?.teacher_feedback" class="mt-1">
          <span class="font-medium">{{ t('learning.player.teacherSays') }}</span> {{ result.teacher_feedback }}
        </p>
      </div>
      <p v-if="error" class="text-sm text-red-700" role="alert">{{ error }}</p>
    </div>
  </fieldset>
</template>
