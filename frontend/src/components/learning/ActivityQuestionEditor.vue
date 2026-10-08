<script setup lang="ts">
/**
 * V3 Fase 1B — author an activity's OWN quiz (ActivityQuestion), adapted
 * from QuizEditor (which edits a heritage item's shared bank).
 *
 * The draft lives ON the activity object (`_questions` / `_questionsDirty`),
 * like the editor's other transient state, so it survives reorders and is
 * picked up by the plan save: an activity that does not exist yet (new plan,
 * new activity) can be drafted here and its questions are PUT right after the
 * plan is saved and the activity gets its id. For saved activities the
 * "Guardar preguntas" button PUTs immediately.
 *
 * "Importar preguntas de la ficha" copies the bound bank in server-side
 * (POST import-bank/) — it uses the SAVED binding, so it is only offered once
 * the activity and its quiz binding are saved.
 *
 * V3 Fase 2: "Generar preguntas con IA" (QuizGeneratorPanel) appends the
 * questions the teacher accepts to this same draft. They carry a client-only
 * `_aiGenerated` mark ("Generada por IA") until saved; questions the unit
 * designer created come back from the server with `ai_generated`.
 */
import { computed, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { activityQuestionService } from '@/services/learning'
import { extractApiError } from '@/utils/apiError'
import { toQuestionPayload, validateQuestions } from '@/utils/questionValidation'
import { useToast } from '@/composables/useDialogs'
import type { ActivityQuestion, QuestionDraftActivity, QuestionType } from '@/types/learning'
import type { LessonActivity } from '@/types/heritage'
import type { DesignerQuestion } from '@/types/ai'
import { toDraftQuestion } from '@/utils/quizProposal'
import AiBadge from '@/components/ai/AiBadge.vue'
import QuizGeneratorPanel from '@/components/ai/QuizGeneratorPanel.vue'
import AppButton from '@/components/common/AppButton.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'

const props = defineProps<{
  activity: QuestionDraftActivity
  /** The bank binding (lom_general) is saved as shown — import-bank uses it. */
  bankBindingSaved: boolean
  /** The plan's activities (default items for the AI quiz generator). */
  planActivities?: LessonActivity[]
  /** The plan's city (AI grounding). */
  citySlug?: string | null
}>()
const emit = defineEmits<{ 'request-save': [] }>()

const { t } = useI18n()
const toast = useToast()
const uid = useId()

const QUESTION_TYPES: QuestionType[] = ['single_choice', 'multiple_choice', 'true_false', 'short_answer']

const saving = ref(false)
const importing = ref(false)
const serverError = ref<string | null>(null)
// Seed the draft from the server list whenever the parent hands us an
// activity object without one (first mount, or a re-hydrate after a save).
watch(
  () => props.activity,
  (activity) => {
    if (!activity._questions) activity._questions = cloneQuestions(activity.questions || [])
  },
  { immediate: true },
)

const questions = computed<ActivityQuestion[]>(() => props.activity._questions ?? [])
const showErrors = computed(() => !!props.activity._questionsShowErrors)
const validation = computed(() => validateQuestions(questions.value))
const canImport = computed(
  () => !!props.activity.id && !!props.activity.lom_general && props.bankBindingSaved,
)

function cloneQuestions(list: ActivityQuestion[]): ActivityQuestion[] {
  return list
    .slice()
    .sort((a, b) => (a.order ?? 0) - (b.order ?? 0))
    .map((q) => ({ ...q, choices: (q.choices || []).map((c) => ({ ...c })) }))
}

function touch() {
  props.activity._questionsDirty = true
  serverError.value = null
}

// Per-mount salt: a fresh choice id can never collide with a persisted one
// (correct flags and learners' answers are keyed by choice id).
const salt =
  typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID().slice(0, 8)
    : Math.random().toString(36).slice(2, 10)
let seq = 0
function newChoiceId(): string {
  seq += 1
  return `c_${salt}_${seq}`
}

function addQuestion() {
  questions.value.push({
    question_type: 'single_choice',
    prompt: '',
    choices: [
      { id: newChoiceId(), text: '', correct: true },
      { id: newChoiceId(), text: '', correct: false },
    ],
    correct_response: '',
    feedback: '',
    points: 1,
  })
  touch()
}

/** Accepted AI questions join the draft (saved with the normal PUT). */
function onAiAccept(list: DesignerQuestion[]) {
  for (const q of list) questions.value.push(toDraftQuestion(q, newChoiceId))
  touch()
}

function removeQuestion(index: number) {
  questions.value.splice(index, 1)
  touch()
}

function move(index: number, delta: number) {
  const target = index + delta
  if (target < 0 || target >= questions.value.length) return
  const [q] = questions.value.splice(index, 1)
  if (q) questions.value.splice(target, 0, q)
  touch()
}

function addChoice(q: ActivityQuestion) {
  q.choices.push({ id: newChoiceId(), text: '', correct: false })
  touch()
}

function removeChoice(q: ActivityQuestion, ci: number) {
  q.choices.splice(ci, 1)
  touch()
}

function setSingleCorrect(q: ActivityQuestion, ci: number) {
  q.choices.forEach((c, i) => (c.correct = i === ci))
  touch()
}

function onTypeChange(q: ActivityQuestion) {
  if (q.question_type === 'true_false') {
    q.choices = []
    if (q.correct_response !== 'true' && q.correct_response !== 'false') q.correct_response = 'true'
  } else if (q.question_type === 'short_answer') {
    q.choices = []
    q.correct_response = ''
  } else {
    q.correct_response = ''
    if (q.choices.length < 2) {
      q.choices = [
        { id: newChoiceId(), text: '', correct: true },
        { id: newChoiceId(), text: '', correct: false },
      ]
    }
    if (q.question_type === 'single_choice' && q.choices.filter((c) => c.correct).length !== 1) {
      q.choices.forEach((c, i) => (c.correct = i === 0))
    }
  }
  touch()
}

function isChoice(type: QuestionType): boolean {
  return type === 'single_choice' || type === 'multiple_choice'
}

async function persist(): Promise<boolean> {
  const id = props.activity.id
  if (!id) return false
  props.activity._questionsShowErrors = true
  if (!validation.value.valid) return false
  const res = await activityQuestionService.replace(id, toQuestionPayload(questions.value))
  props.activity._questions = cloneQuestions(res.data)
  props.activity.questions = res.data
  props.activity._questionsDirty = false
  props.activity._questionsShowErrors = false
  return true
}

async function save() {
  saving.value = true
  serverError.value = null
  try {
    if (await persist()) toast.success(t('learning.questions.saved'))
  } catch (e) {
    serverError.value = extractApiError(e, t('common.errorSaving'))
  } finally {
    saving.value = false
  }
}

async function importBank() {
  const id = props.activity.id
  if (!id || !canImport.value) return
  importing.value = true
  serverError.value = null
  try {
    // Unsaved edits first, so the server-side append keeps them.
    if (props.activity._questionsDirty && !(await persist())) return
    const res = await activityQuestionService.importBank(id)
    props.activity._questions = cloneQuestions(res.data)
    props.activity.questions = res.data
    props.activity._questionsDirty = false
    toast.success(t('learning.questions.imported'))
  } catch (e) {
    serverError.value = extractApiError(e, t('common.errorGeneric'))
  } finally {
    importing.value = false
  }
}
</script>

<template>
  <div class="space-y-3" data-testid="activity-question-editor">
    <div class="flex items-center justify-between gap-2 flex-wrap">
      <h3 class="text-base font-semibold text-gray-900">{{ t('learning.questions.title') }}</h3>
      <div class="flex gap-2 flex-wrap">
        <AppButton
          v-if="canImport"
          size="sm"
          variant="ghost"
          :loading="importing"
          @click="importBank"
        >
          {{ t('learning.questions.importBank') }}
        </AppButton>
        <AppButton size="sm" variant="secondary" @click="addQuestion">{{ t('quiz.addQuestion') }}</AppButton>
        <AppButton v-if="activity.id" size="sm" :loading="saving" @click="save">
          {{ t('learning.questions.save') }}
        </AppButton>
      </div>
    </div>

    <p v-if="!activity.id" class="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
      {{ t('learning.questions.unsavedActivity') }}
      <button type="button" class="ml-1 font-medium underline min-h-[44px] sm:min-h-0" @click="emit('request-save')">
        {{ t('learning.questions.saveNow') }}
      </button>
    </p>
    <p v-else-if="activity.lom_general && !bankBindingSaved" class="text-xs text-gray-500">
      {{ t('learning.questions.importNeedsSave') }}
    </p>
    <p v-if="activity._questionsDirty" class="text-xs text-amber-700" role="status">
      {{ t('learning.questions.dirty') }}
    </p>

    <ErrorBanner :message="serverError" :retryable="false" dense />

    <QuizGeneratorPanel
      :activity="activity"
      :plan-activities="planActivities ?? []"
      :city-slug="citySlug ?? null"
      @accept="onAiAccept"
    />

    <fieldset
      v-for="(q, index) in questions"
      :key="q.id || `new-${index}`"
      class="bg-white border rounded-lg p-3 sm:p-4 space-y-3"
      :class="showErrors && validation.errors[index]?.length ? 'border-red-300' : 'border-gray-200'"
    >
      <legend class="sr-only">{{ t('learning.questions.questionN', { n: index + 1 }) }}</legend>
      <div class="flex items-end gap-2 flex-wrap">
        <span class="text-sm text-gray-400 pb-2" aria-hidden="true">#{{ index + 1 }}</span>
        <AiBadge
          v-if="q.ai_generated || q._aiGenerated"
          size="xs"
          class="mb-3"
          :label="t('ai.quiz.badge')"
        />
        <div>
          <label :for="`${uid}-type-${index}`" class="block text-xs font-medium text-gray-600 mb-0.5">
            {{ t('learning.questions.type') }}
          </label>
          <select
            :id="`${uid}-type-${index}`"
            v-model="q.question_type"
            class="px-3 py-2 border border-gray-300 rounded-lg text-sm min-h-[44px]"
            @change="onTypeChange(q)"
          >
            <option v-for="type in QUESTION_TYPES" :key="type" :value="type">{{ t(`quiz.types.${type}`) }}</option>
          </select>
        </div>
        <div>
          <label :for="`${uid}-points-${index}`" class="block text-xs font-medium text-gray-600 mb-0.5">
            {{ t('learning.questions.points') }}
          </label>
          <input
            :id="`${uid}-points-${index}`"
            v-model.number="q.points"
            type="number"
            min="0"
            step="1"
            class="w-20 px-3 py-2 border border-gray-300 rounded-lg text-sm min-h-[44px]"
            @input="touch"
          />
        </div>
        <div class="ml-auto flex items-center gap-1">
          <button
            type="button"
            class="min-w-[44px] min-h-[44px] rounded-lg text-gray-500 hover:bg-gray-100 disabled:opacity-30"
            :disabled="index === 0"
            :aria-label="t('learning.questions.moveUp')"
            @click="move(index, -1)"
          >↑</button>
          <button
            type="button"
            class="min-w-[44px] min-h-[44px] rounded-lg text-gray-500 hover:bg-gray-100 disabled:opacity-30"
            :disabled="index === questions.length - 1"
            :aria-label="t('learning.questions.moveDown')"
            @click="move(index, 1)"
          >↓</button>
          <button
            type="button"
            class="min-h-[44px] px-2 text-sm text-red-600 hover:underline"
            @click="removeQuestion(index)"
          >
            {{ t('common.delete') }}
          </button>
        </div>
      </div>

      <div>
        <label :for="`${uid}-prompt-${index}`" class="block text-xs font-medium text-gray-600 mb-0.5">
          {{ t('learning.questions.prompt') }}
        </label>
        <textarea
          :id="`${uid}-prompt-${index}`"
          v-model="q.prompt"
          rows="2"
          class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
          :placeholder="t('quiz.promptPlaceholder')"
          @input="touch"
        ></textarea>
      </div>

      <!-- choice types -->
      <div v-if="isChoice(q.question_type)" class="space-y-2">
        <p class="text-xs text-gray-500">
          {{ q.question_type === 'single_choice' ? t('learning.questions.markOne') : t('learning.questions.markSome') }}
        </p>
        <div v-for="(choice, ci) in q.choices" :key="choice.id" class="flex items-center gap-2">
          <label class="flex items-center justify-center min-w-[44px] min-h-[44px] cursor-pointer">
            <input
              v-if="q.question_type === 'single_choice'"
              type="radio"
              :name="`${uid}-correct-${index}`"
              :checked="!!choice.correct"
              class="h-5 w-5 text-primary-600"
              @change="setSingleCorrect(q, ci)"
            />
            <input
              v-else
              v-model="choice.correct"
              type="checkbox"
              class="h-5 w-5 rounded text-primary-600"
              @change="touch"
            />
            <span class="sr-only">{{ t('learning.questions.correctChoice', { n: ci + 1 }) }}</span>
          </label>
          <label :for="`${uid}-choice-${index}-${ci}`" class="sr-only">
            {{ t('learning.questions.choiceN', { n: ci + 1 }) }}
          </label>
          <input
            :id="`${uid}-choice-${index}-${ci}`"
            v-model="choice.text"
            type="text"
            class="flex-grow min-w-0 px-3 py-2 border border-gray-300 rounded-lg text-sm min-h-[44px]"
            :placeholder="t('quiz.optionPlaceholder')"
            @input="touch"
          />
          <button
            type="button"
            class="min-w-[44px] min-h-[44px] text-gray-400 hover:text-red-600"
            :aria-label="t('learning.questions.removeChoice', { n: ci + 1 })"
            @click="removeChoice(q, ci)"
          >✕</button>
        </div>
        <button type="button" class="text-sm text-primary-600 hover:underline min-h-[44px]" @click="addChoice(q)">
          + {{ t('quiz.addOption') }}
        </button>
      </div>

      <!-- true / false -->
      <fieldset v-else-if="q.question_type === 'true_false'" class="flex items-center gap-4 text-sm flex-wrap">
        <legend class="text-gray-600 mb-1">{{ t('quiz.correctAnswer') }}</legend>
        <label class="flex items-center gap-2 min-h-[44px]">
          <input v-model="q.correct_response" type="radio" value="true" class="h-5 w-5" @change="touch" />
          {{ t('quiz.true') }}
        </label>
        <label class="flex items-center gap-2 min-h-[44px]">
          <input v-model="q.correct_response" type="radio" value="false" class="h-5 w-5" @change="touch" />
          {{ t('quiz.false') }}
        </label>
      </fieldset>

      <!-- short answer -->
      <div v-else-if="q.question_type === 'short_answer'">
        <label :for="`${uid}-expected-${index}`" class="block text-xs font-medium text-gray-600 mb-0.5">
          {{ t('quiz.expectedAnswer') }}
        </label>
        <input
          :id="`${uid}-expected-${index}`"
          v-model="q.correct_response"
          type="text"
          class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm min-h-[44px]"
          @input="touch"
        />
        <p class="mt-1 text-xs text-gray-500">{{ t('learning.questions.expectedHelp') }}</p>
      </div>

      <div>
        <label :for="`${uid}-feedback-${index}`" class="block text-xs font-medium text-gray-600 mb-0.5">
          {{ t('learning.questions.feedback') }}
        </label>
        <input
          :id="`${uid}-feedback-${index}`"
          v-model="q.feedback"
          type="text"
          class="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm text-gray-700 min-h-[44px]"
          :placeholder="t('quiz.feedbackPlaceholder')"
          @input="touch"
        />
      </div>

      <ul
        v-if="showErrors && validation.errors[index]?.length"
        class="text-sm text-red-700 list-disc list-inside"
        role="alert"
      >
        <li v-for="key in validation.errors[index]" :key="key">{{ t(`learning.questions.errors.${key}`) }}</li>
      </ul>
    </fieldset>

    <div
      v-if="questions.length === 0"
      class="text-center text-gray-500 text-sm py-5 border border-dashed border-gray-200 rounded-lg"
    >
      {{ t('learning.questions.empty') }}
    </div>
  </div>
</template>
