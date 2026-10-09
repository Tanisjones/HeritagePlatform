<script setup lang="ts">
/**
 * V3 Fase 1B — results of one assignment (route: /teach/tareas/:id/resultados).
 *
 * GET /learning/assignments/{id}/results/: members (status, progress, best
 * score, pending) as a table on desktop and cards on phones; per-question
 * correct rates as plain CSS bars; and grading of open answers of a
 * member's last attempt (GET /learning/answers/?attempt=…, POST …/grade/).
 */
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { assignmentService, fetchAllPages, gradingService } from '@/services/learning'
import { extractApiError } from '@/utils/apiError'
import { useToast } from '@/composables/useDialogs'
import { formatDateTime, percent, scoreText } from '@/utils/learning'
import type { AssignmentResults, MemberResult, TeacherAnswer } from '@/types/learning'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import AppButton from '@/components/common/AppButton.vue'

const route = useRoute()
const { t, locale } = useI18n()
const toast = useToast()

const assignmentId = computed(() => String(route.params.id))
const loading = ref(false)
const error = ref<string | null>(null)
const data = ref<AssignmentResults | null>(null)

async function load() {
  loading.value = true
  error.value = null
  try {
    data.value = (await assignmentService.results(assignmentId.value)).data
  } catch (e) {
    error.value = extractApiError(e)
  } finally {
    loading.value = false
  }
}

const members = computed(() => data.value?.members ?? [])
const completedCount = computed(() => members.value.filter((m) => m.status === 'completed').length)
const pendingTotal = computed(() => members.value.reduce((n, m) => n + (m.pending_review || 0), 0))

const statusClass: Record<string, string> = {
  not_started: 'bg-gray-100 text-gray-700',
  in_progress: 'bg-amber-100 text-amber-800',
  completed: 'bg-green-100 text-green-800',
}

const progressPct = (m: MemberResult) => Math.round((m.progress || 0) * 100)

// --- grading ---------------------------------------------------------------
type GradeDraft = { is_correct: boolean | null; points: number | string; feedback: string; saving: boolean; error: string }
const openFor = ref<number | null>(null)
const answers = ref<TeacherAnswer[]>([])
const answersLoading = ref(false)
const answersError = ref<string | null>(null)
const drafts = reactive<Record<number, GradeDraft>>({})

async function openGrading(member: MemberResult) {
  if (openFor.value === member.user_id) {
    openFor.value = null
    return
  }
  if (!member.last_attempt) return
  openFor.value = member.user_id
  answersLoading.value = true
  answersError.value = null
  answers.value = []
  try {
    const list = await fetchAllPages<TeacherAnswer>((page) => gradingService.list(member.last_attempt as string, page))
    // Open answers (short answer) are the ones a teacher grades; pending first.
    answers.value = list
      .filter((a) => a.question_type === 'short_answer')
      .sort((a, b) => Number(a.is_correct !== null) - Number(b.is_correct !== null))
    for (const a of answers.value) {
      drafts[a.id] = {
        is_correct: a.is_correct,
        points: a.points_awarded ?? '',
        feedback: a.teacher_feedback || '',
        saving: false,
        error: '',
      }
    }
  } catch (e) {
    answersError.value = extractApiError(e)
  } finally {
    answersLoading.value = false
  }
}

function setCorrect(answer: TeacherAnswer, value: boolean) {
  const d = drafts[answer.id]
  if (!d) return
  d.is_correct = value
  d.points = value ? answer.max_points : 0
}

async function grade(answer: TeacherAnswer) {
  const d = drafts[answer.id]
  if (!d) return
  d.error = ''
  if (d.is_correct === null) {
    d.error = t('learning.results.pickVerdict')
    return
  }
  const points = d.points === '' ? undefined : Number(d.points)
  if (points !== undefined && (!Number.isFinite(points) || points < 0 || points > answer.max_points)) {
    d.error = t('learning.results.pointsRange', { max: answer.max_points })
    return
  }
  d.saving = true
  try {
    const res = (await gradingService.grade(answer.id, {
      is_correct: d.is_correct,
      ...(points !== undefined ? { points } : {}),
      feedback: d.feedback,
    })).data
    answer.is_correct = res.is_correct
    answer.points_awarded = res.points_awarded
    answer.teacher_feedback = res.teacher_feedback
    toast.success(t('learning.results.graded'))
    void load()
  } catch (e) {
    d.error = extractApiError(e, t('common.errorSaving'))
  } finally {
    d.saving = false
  }
}

function responseText(value: unknown): string {
  if (value === null || value === undefined) return ''
  return Array.isArray(value) ? value.join(', ') : String(value)
}

onMounted(load)
</script>

<template>
  <div class="max-w-5xl mx-auto px-4 py-6 space-y-6">
    <div>
      <RouterLink to="/teach/grupos" class="text-sm text-primary-600 hover:underline">← {{ t('learning.groups.title') }}</RouterLink>
      <h1 class="text-2xl sm:text-3xl font-display font-bold text-gray-900">{{ t('learning.results.title') }}</h1>
      <p v-if="data" class="mt-1 text-gray-700">
        <span class="font-medium">{{ data.assignment.lesson_title }}</span> · {{ data.assignment.group_title }}
        <template v-if="data.assignment.due_at"> · {{ t('learning.player.dueAt', { date: formatDateTime(data.assignment.due_at, locale) }) }}</template>
      </p>
    </div>

    <ErrorBanner :message="error" @retry="load" />
    <div v-if="loading && !data" class="flex justify-center py-12"><BaseSpinner class="h-8 w-8 text-primary-600" /></div>

    <template v-if="data">
      <dl class="grid grid-cols-3 gap-3">
        <div class="bg-white border border-gray-200 rounded-xl p-3 text-center">
          <dt class="text-xs text-gray-500">{{ t('learning.results.members') }}</dt>
          <dd class="text-2xl font-bold text-gray-900">{{ members.length }}</dd>
        </div>
        <div class="bg-white border border-gray-200 rounded-xl p-3 text-center">
          <dt class="text-xs text-gray-500">{{ t('learning.status.completed') }}</dt>
          <dd class="text-2xl font-bold text-gray-900">{{ completedCount }}</dd>
        </div>
        <div class="bg-white border border-gray-200 rounded-xl p-3 text-center">
          <dt class="text-xs text-gray-500">{{ t('learning.results.pending') }}</dt>
          <dd class="text-2xl font-bold" :class="pendingTotal ? 'text-amber-700' : 'text-gray-900'">{{ pendingTotal }}</dd>
        </div>
      </dl>

      <!-- members -->
      <section>
        <h2 class="text-lg font-semibold text-gray-900 mb-2">{{ t('learning.results.members') }}</h2>
        <p v-if="!members.length" class="text-sm text-gray-500">{{ t('learning.groups.noMembers') }}</p>

        <!-- desktop table -->
        <table v-if="members.length" class="hidden md:table w-full text-sm bg-white border border-gray-200 rounded-xl overflow-hidden">
          <thead class="bg-gray-50 text-left text-gray-600">
            <tr>
              <th scope="col" class="px-3 py-2 font-medium">{{ t('learning.results.name') }}</th>
              <th scope="col" class="px-3 py-2 font-medium">{{ t('learning.results.status') }}</th>
              <th scope="col" class="px-3 py-2 font-medium">{{ t('learning.results.progress') }}</th>
              <th scope="col" class="px-3 py-2 font-medium text-right">{{ t('learning.results.bestScore') }}</th>
              <th scope="col" class="px-3 py-2 font-medium text-right">{{ t('learning.results.pending') }}</th>
              <th scope="col" class="px-3 py-2"><span class="sr-only">{{ t('learning.results.actions') }}</span></th>
            </tr>
          </thead>
          <tbody>
            <template v-for="m in members" :key="m.user_id">
              <tr class="border-t border-gray-100">
                <td class="px-3 py-2 text-gray-900">{{ m.name }}</td>
                <td class="px-3 py-2">
                  <span class="px-2 py-0.5 rounded-full text-xs font-medium" :class="statusClass[m.status]">{{ t(`learning.status.${m.status}`) }}</span>
                </td>
                <td class="px-3 py-2">
                  <div class="flex items-center gap-2">
                    <div class="w-24 h-2 rounded-full bg-gray-200 overflow-hidden" aria-hidden="true">
                      <div class="h-full bg-primary-600" :style="{ width: `${progressPct(m)}%` }"></div>
                    </div>
                    <span class="tabular-nums text-gray-700">{{ progressPct(m) }}%</span>
                  </div>
                </td>
                <td class="px-3 py-2 text-right tabular-nums">{{ scoreText(m.best_score, m.max_score) || '—' }}</td>
                <td class="px-3 py-2 text-right tabular-nums" :class="m.pending_review ? 'text-amber-700 font-semibold' : ''">{{ m.pending_review }}</td>
                <td class="px-3 py-2 text-right">
                  <AppButton
                    v-if="m.last_attempt"
                    size="sm"
                    :variant="m.pending_review ? 'primary' : 'ghost'"
                    class="min-h-[44px]"
                    :aria-expanded="openFor === m.user_id"
                    @click="openGrading(m)"
                  >
                    {{ m.pending_review ? t('learning.results.grade') : t('learning.results.review') }}
                  </AppButton>
                </td>
              </tr>
            </template>
          </tbody>
        </table>

        <!-- phone cards -->
        <ul v-if="members.length" class="md:hidden space-y-2">
          <li v-for="m in members" :key="m.user_id" class="bg-white border border-gray-200 rounded-xl p-3">
            <div class="flex items-center justify-between gap-2">
              <span class="font-medium text-gray-900">{{ m.name }}</span>
              <span class="px-2 py-0.5 rounded-full text-xs font-medium" :class="statusClass[m.status]">{{ t(`learning.status.${m.status}`) }}</span>
            </div>
            <div class="mt-2 h-2 rounded-full bg-gray-200 overflow-hidden" aria-hidden="true">
              <div class="h-full bg-primary-600" :style="{ width: `${progressPct(m)}%` }"></div>
            </div>
            <dl class="mt-2 grid grid-cols-3 gap-2 text-xs text-gray-600">
              <div><dt>{{ t('learning.results.progress') }}</dt><dd class="text-sm text-gray-900 tabular-nums">{{ progressPct(m) }}%</dd></div>
              <div><dt>{{ t('learning.results.bestScore') }}</dt><dd class="text-sm text-gray-900 tabular-nums">{{ scoreText(m.best_score, m.max_score) || '—' }}</dd></div>
              <div><dt>{{ t('learning.results.pending') }}</dt><dd class="text-sm tabular-nums" :class="m.pending_review ? 'text-amber-700 font-semibold' : 'text-gray-900'">{{ m.pending_review }}</dd></div>
            </dl>
            <AppButton
              v-if="m.last_attempt"
              size="sm"
              :variant="m.pending_review ? 'primary' : 'ghost'"
              class="mt-2 w-full min-h-[44px]"
              :aria-expanded="openFor === m.user_id"
              @click="openGrading(m)"
            >
              {{ m.pending_review ? t('learning.results.grade') : t('learning.results.review') }}
            </AppButton>
          </li>
        </ul>
      </section>

      <!-- grading panel -->
      <section v-if="openFor !== null" class="bg-white border border-primary-200 rounded-xl p-4 space-y-3" aria-live="polite">
        <div class="flex items-center justify-between gap-2">
          <h2 class="text-lg font-semibold text-gray-900">
            {{ t('learning.results.answersOf', { name: members.find((m) => m.user_id === openFor)?.name ?? '' }) }}
          </h2>
          <button type="button" class="text-sm text-gray-600 hover:underline min-h-[44px] px-2" @click="openFor = null">
            {{ t('learning.common.close') }}
          </button>
        </div>
        <div v-if="answersLoading" class="py-4"><BaseSpinner class="h-5 w-5 text-primary-600" /></div>
        <ErrorBanner v-else-if="answersError" :message="answersError" :retryable="false" dense />
        <p v-else-if="!answers.length" class="text-sm text-gray-500">{{ t('learning.results.noOpenAnswers') }}</p>
        <article
          v-for="a in answers"
          v-else
          :key="a.id"
          class="border rounded-lg p-3 space-y-2"
          :class="a.is_correct === null ? 'border-amber-300 bg-amber-50/40' : 'border-gray-200'"
        >
          <p class="text-sm font-medium text-gray-900">{{ a.prompt }}</p>
          <blockquote class="text-sm text-gray-800 bg-gray-50 rounded px-3 py-2 whitespace-pre-line">{{ a.response_display || responseText(a.response) || '—' }}</blockquote>
          <template v-if="drafts[a.id]">
            <fieldset class="flex flex-wrap gap-2">
              <legend class="sr-only">{{ t('learning.results.verdict') }}</legend>
              <label class="flex items-center gap-2 px-3 border rounded-lg min-h-[44px] cursor-pointer" :class="drafts[a.id]!.is_correct === true ? 'border-green-500 bg-green-50' : 'border-gray-300'">
                <input type="radio" :name="`verdict-${a.id}`" :checked="drafts[a.id]!.is_correct === true" class="h-4 w-4" @change="setCorrect(a, true)" />
                {{ t('learning.results.correct') }}
              </label>
              <label class="flex items-center gap-2 px-3 border rounded-lg min-h-[44px] cursor-pointer" :class="drafts[a.id]!.is_correct === false ? 'border-red-500 bg-red-50' : 'border-gray-300'">
                <input type="radio" :name="`verdict-${a.id}`" :checked="drafts[a.id]!.is_correct === false" class="h-4 w-4" @change="setCorrect(a, false)" />
                {{ t('learning.results.incorrect') }}
              </label>
              <div class="flex items-center gap-2">
                <label :for="`points-${a.id}`" class="text-sm text-gray-700">{{ t('learning.questions.points') }}</label>
                <input
                  :id="`points-${a.id}`"
                  v-model="drafts[a.id]!.points"
                  type="number"
                  min="0"
                  :max="a.max_points"
                  step="0.5"
                  class="w-20 px-2 py-2 border border-gray-300 rounded-lg min-h-[44px]"
                />
                <span class="text-xs text-gray-500">/ {{ a.max_points }}</span>
              </div>
            </fieldset>
            <div>
              <label :for="`fb-${a.id}`" class="block text-xs text-gray-600 mb-0.5">{{ t('learning.results.feedback') }}</label>
              <textarea :id="`fb-${a.id}`" v-model="drafts[a.id]!.feedback" rows="2" maxlength="2000" class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"></textarea>
            </div>
            <p v-if="drafts[a.id]!.error" class="text-sm text-red-700" role="alert">{{ drafts[a.id]!.error }}</p>
            <AppButton size="sm" class="min-h-[44px]" :loading="drafts[a.id]!.saving" @click="grade(a)">{{ t('learning.results.saveGrade') }}</AppButton>
          </template>
        </article>
      </section>

      <!-- per question -->
      <section>
        <h2 class="text-lg font-semibold text-gray-900 mb-2">{{ t('learning.results.perQuestion') }}</h2>
        <p v-if="!data.questions.length" class="text-sm text-gray-500">{{ t('learning.results.noQuestions') }}</p>
        <ol v-else class="space-y-3">
          <li v-for="(q, qi) in data.questions" :key="q.question" class="bg-white border border-gray-200 rounded-xl p-3">
            <p class="text-sm text-gray-900"><span class="text-gray-500">{{ qi + 1 }}.</span> {{ q.prompt }}</p>
            <div class="mt-2 flex items-center gap-3">
              <div class="flex-grow h-3 rounded-full bg-gray-200 overflow-hidden" aria-hidden="true">
                <div class="h-full bg-green-600" :style="{ width: `${percent(q.correct, q.answered) ?? 0}%` }"></div>
              </div>
              <span class="text-sm tabular-nums text-gray-700 w-12 text-right">{{ percent(q.correct, q.answered) ?? 0 }}%</span>
            </div>
            <p class="mt-1 text-xs text-gray-500">
              {{ t('learning.results.correctOf', { correct: q.correct, answered: q.answered }) }}
              <template v-if="q.pending"> · {{ t('learning.player.pendingReview', q.pending) }}</template>
            </p>
          </li>
        </ol>
      </section>
    </template>
  </div>
</template>
