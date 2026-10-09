<script setup lang="ts">
/**
 * QuizGeneratorPanel — "Generar preguntas con IA" for an activity's own quiz.
 * The teacher picks the heritage items to ground on (default: the activity's
 * item, else the plan's), how many questions and of which types; the AI's
 * questions come back as a proposal list — each accepted one is handed to the
 * parent (`accept`), which appends it to the activity's DRAFT questions. They
 * are saved with the plan / "Guardar preguntas" like any hand-written one.
 */
import { computed, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import api from '@/services/api'
import { quizGeneratorService } from '@/services/aiAssistants'
import { useAIAvailability } from '@/services/aiAvailability'
import { useAiError } from '@/composables/useAiError'
import { unwrapResults } from '@/utils/pagination'
import {
  QUIZ_DEFAULT_TYPES,
  QUIZ_MAX_COUNT,
  QUIZ_MAX_ITEMS,
  clampCount,
  defaultQuizSelection,
  planQuizItems,
  type QuizItemOption,
} from '@/utils/quizProposal'
import type { LessonActivity } from '@/types/heritage'
import type { QuestionType } from '@/types/learning'
import type { DesignerQuestion } from '@/types/ai'
import AiPanel from './AiPanel.vue'
import AiActionButton from '@/components/common/AiActionButton.vue'

const props = withDefaults(
  defineProps<{
    activity: LessonActivity
    planActivities?: LessonActivity[]
    /** The plan's city: grounding is that city's published catalogue. */
    citySlug?: string | null
  }>(),
  { planActivities: () => [], citySlug: null },
)
const emit = defineEmits<{ accept: [questions: DesignerQuestion[]] }>()

const { t, locale } = useI18n()
const uid = useId()
const { isAvailable: aiAvailable } = useAIAvailability()
const { aiErrorMessage } = useAiError()

const ALL_TYPES: QuestionType[] = ['single_choice', 'multiple_choice', 'true_false', 'short_answer']

const open = ref(false)
const planItems = computed(() => planQuizItems(props.activity, props.planActivities))
const extraItems = ref<QuizItemOption[]>([])
const itemOptions = computed(() => {
  const seen = new Set(planItems.value.map((i) => i.id))
  return [...planItems.value, ...extraItems.value.filter((i) => !seen.has(i.id))]
})
const selected = ref<string[]>([])
const count = ref(5)
const types = ref<QuestionType[]>([...QUIZ_DEFAULT_TYPES])

watch(open, (isOpen) => {
  if (isOpen && !selected.value.length) selected.value = defaultQuizSelection(props.activity, props.planActivities)
})

function toggleItem(id: string) {
  const i = selected.value.indexOf(id)
  if (i >= 0) selected.value.splice(i, 1)
  else if (selected.value.length < QUIZ_MAX_ITEMS) selected.value.push(id)
}
function toggleType(type: QuestionType) {
  const i = types.value.indexOf(type)
  if (i >= 0) {
    if (types.value.length > 1) types.value.splice(i, 1)
  } else types.value.push(type)
}

// --- item search (published items of the plan's city) ---
const search = ref('')
const searching = ref(false)
const results = ref<QuizItemOption[]>([])
let searchSeq = 0
async function runSearch() {
  const q = search.value.trim()
  const seq = ++searchSeq
  if (!q) {
    results.value = []
    return
  }
  searching.value = true
  try {
    const res = await api.get('/heritage-items/', {
      params: { search: q, page_size: 8, status: 'published', ...(props.citySlug ? { city: props.citySlug } : {}) },
    })
    if (seq !== searchSeq) return
    results.value = unwrapResults<{ id: string; title: string }>(res.data).map((i) => ({ id: String(i.id), title: i.title }))
  } catch {
    if (seq === searchSeq) results.value = []
  } finally {
    if (seq === searchSeq) searching.value = false
  }
}
function addResult(item: QuizItemOption) {
  if (!itemOptions.value.some((i) => i.id === item.id)) extraItems.value.push(item)
  if (!selected.value.includes(item.id) && selected.value.length < QUIZ_MAX_ITEMS) selected.value.push(item.id)
}

// --- generate / proposals ---
interface Pending {
  key: number
  question: DesignerQuestion
}
const loading = ref(false)
const error = ref('')
const note = ref('')
const proposals = ref<Pending[]>([])
let keySeq = 0

const canGenerate = computed(() => selected.value.length > 0 && types.value.length > 0 && !loading.value)

async function generate() {
  if (!canGenerate.value) return
  loading.value = true
  error.value = ''
  note.value = ''
  try {
    count.value = clampCount(count.value)
    const res = await quizGeneratorService.generate(
      {
        heritage_items: selected.value.slice(0, QUIZ_MAX_ITEMS),
        count: count.value,
        types: types.value,
        language: String(locale.value || 'es'),
      },
      props.citySlug,
    )
    proposals.value = (res.questions || []).map((question) => ({ key: ++keySeq, question }))
    note.value = proposals.value.length
      ? t('ai.quiz.announce', proposals.value.length)
      : t('ai.quiz.nothing')
  } catch (err) {
    error.value = aiErrorMessage(err)
  } finally {
    loading.value = false
  }
}

function accept(key: number) {
  const p = proposals.value.find((x) => x.key === key)
  if (!p) return
  emit('accept', [p.question])
  proposals.value = proposals.value.filter((x) => x.key !== key)
  note.value = t('ai.quiz.added', 1)
}
function discard(key: number) {
  proposals.value = proposals.value.filter((x) => x.key !== key)
}
function acceptAll() {
  if (!proposals.value.length) return
  const n = proposals.value.length
  emit('accept', proposals.value.map((p) => p.question))
  proposals.value = []
  note.value = t('ai.quiz.added', n)
}

const isChoice = (type: QuestionType) => type === 'single_choice' || type === 'multiple_choice'
function answerLabel(q: DesignerQuestion): string {
  if (q.question_type === 'true_false') return q.correct_response === 'true' ? t('quiz.true') : t('quiz.false')
  return q.correct_response || ''
}
</script>

<template>
  <!-- Gated on /ai/status: with no AI configured the editor shows no AI affordance. -->
  <div v-if="aiAvailable || open" class="space-y-3" data-testid="quiz-generator">
    <AiActionButton
      v-if="!open"
      :label="t('ai.quiz.open')"
      :loading-label="t('ai.generating')"
      :loading="false"
      :available="aiAvailable"
      data-action="open-quiz-generator"
      @click="open = true"
    />

    <AiPanel
      v-else
      :title="t('ai.quiz.title')"
      :loading="loading"
      :loading-text="t('ai.quiz.generating')"
      :error="error"
      :note="note"
      :regenerable="proposals.length > 0"
      closable
      @regenerate="generate"
      @close="open = false"
    >
      <!-- items -->
      <fieldset class="space-y-2">
        <legend class="text-sm font-medium text-gray-800">{{ t('ai.quiz.items', { max: QUIZ_MAX_ITEMS }) }}</legend>
        <p v-if="!itemOptions.length" class="text-xs text-gray-600">{{ t('ai.quiz.noItems') }}</p>
        <ul class="flex flex-col gap-1">
          <li v-for="item in itemOptions" :key="item.id">
            <label class="flex items-center gap-2 min-h-11 text-sm text-gray-800 cursor-pointer">
              <input
                type="checkbox"
                class="h-5 w-5 rounded text-primary-600"
                :checked="selected.includes(item.id)"
                :disabled="!selected.includes(item.id) && selected.length >= QUIZ_MAX_ITEMS"
                @change="toggleItem(item.id)"
              />
              {{ item.title }}
            </label>
          </li>
        </ul>
        <div>
          <label :for="`${uid}-search`" class="block text-xs font-medium text-gray-600 mb-0.5">{{ t('ai.quiz.searchLabel') }}</label>
          <input
            :id="`${uid}-search`"
            v-model="search"
            type="search"
            class="w-full min-h-11 px-3 border border-gray-300 rounded-lg text-sm bg-white"
            :placeholder="t('ai.quiz.searchPlaceholder')"
            @input="runSearch"
          />
          <p v-if="searching" class="text-xs text-gray-500 mt-1">{{ t('common.loading') }}</p>
          <ul v-else-if="results.length" class="mt-1 border border-gray-200 rounded-lg bg-white divide-y divide-gray-100">
            <li v-for="r in results" :key="r.id">
              <button
                type="button"
                class="w-full text-left min-h-11 px-3 text-sm hover:bg-primary-50 disabled:opacity-50"
                :disabled="selected.includes(r.id) || selected.length >= QUIZ_MAX_ITEMS"
                @click="addResult(r)"
              >
                + {{ r.title }}
              </button>
            </li>
          </ul>
        </div>
      </fieldset>

      <!-- count + types -->
      <div class="grid gap-3 sm:grid-cols-[8rem_1fr]">
        <div>
          <label :for="`${uid}-count`" class="block text-sm font-medium text-gray-800 mb-0.5">{{ t('ai.quiz.count') }}</label>
          <input
            :id="`${uid}-count`"
            v-model.number="count"
            type="number"
            min="1"
            :max="QUIZ_MAX_COUNT"
            class="w-full min-h-11 px-3 border border-gray-300 rounded-lg text-sm bg-white"
            @blur="count = clampCount(count)"
          />
        </div>
        <fieldset>
          <legend class="block text-sm font-medium text-gray-800 mb-0.5">{{ t('ai.quiz.types') }}</legend>
          <div class="flex flex-wrap gap-x-4">
            <label v-for="type in ALL_TYPES" :key="type" class="flex items-center gap-2 min-h-11 text-sm text-gray-800">
              <input type="checkbox" class="h-5 w-5 rounded text-primary-600" :checked="types.includes(type)" @change="toggleType(type)" />
              {{ t(`quiz.types.${type}`) }}
            </label>
          </div>
        </fieldset>
      </div>

      <div class="flex justify-end">
        <button
          type="button"
          class="min-h-11 px-4 rounded-lg bg-violet-700 text-white text-sm font-semibold hover:bg-violet-800 disabled:opacity-50"
          :disabled="!canGenerate || !aiAvailable"
          data-action="generate-questions"
          @click="generate"
        >
          {{ proposals.length ? t('ai.proposal.regenerate') : t('ai.quiz.generate') }}
        </button>
      </div>

      <!-- proposals -->
      <div v-if="proposals.length" class="space-y-2">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h4 class="text-sm font-semibold text-violet-950">{{ t('ai.quiz.proposals', proposals.length) }}</h4>
          <button
            v-if="proposals.length > 1"
            type="button"
            class="min-h-11 px-3 rounded-lg bg-emerald-600 text-white text-sm font-semibold hover:bg-emerald-700"
            data-action="accept-all-questions"
            @click="acceptAll"
          >
            {{ t('ai.quiz.acceptAll') }}
          </button>
        </div>
        <article
          v-for="p in proposals"
          :key="p.key"
          class="rounded-lg bg-white border border-violet-200 p-3 text-sm"
          data-testid="quiz-proposal"
        >
          <p class="text-xs font-semibold uppercase tracking-wide text-violet-800">{{ t(`quiz.types.${p.question.question_type}`) }}</p>
          <p class="mt-1 font-medium text-gray-900">{{ p.question.prompt }}</p>
          <ul v-if="isChoice(p.question.question_type)" class="mt-1 space-y-0.5">
            <li v-for="c in p.question.choices" :key="c.id" :class="c.correct ? 'text-emerald-800 font-medium' : 'text-gray-700'">
              <span aria-hidden="true">{{ c.correct ? '✓' : '·' }}</span>
              <span v-if="c.correct" class="sr-only">{{ t('ai.quiz.correct') }}:</span>
              {{ c.text }}
            </li>
          </ul>
          <p v-else-if="answerLabel(p.question)" class="mt-1 text-emerald-800">
            {{ t('ai.quiz.answer') }}: {{ answerLabel(p.question) }}
          </p>
          <p v-if="p.question.feedback" class="mt-1 text-xs text-gray-600">{{ p.question.feedback }}</p>
          <div class="mt-2 flex justify-end gap-2">
            <button
              type="button"
              class="min-h-11 px-4 rounded-lg border border-gray-300 text-sm font-medium text-gray-700 hover:bg-gray-50"
              data-action="discard-question"
              @click="discard(p.key)"
            >
              {{ t('ai.proposal.discard') }}
            </button>
            <button
              type="button"
              class="min-h-11 px-4 rounded-lg bg-emerald-600 text-white text-sm font-semibold hover:bg-emerald-700"
              data-action="accept-question"
              @click="accept(p.key)"
            >
              {{ t('ai.quiz.accept') }}
            </button>
          </div>
        </article>
      </div>
    </AiPanel>
  </div>
</template>
