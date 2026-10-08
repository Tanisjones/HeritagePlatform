import { computed, reactive, ref } from 'vue'
import { extractApiError } from '@/utils/apiError'
import { attemptService, playService } from '@/services/learning'
import type {
  ActivityQuestion,
  AnswerResult,
  Assignment,
  Attempt,
  PlayLesson,
} from '@/types/learning'
import type { LessonActivity } from '@/types/heritage'

/**
 * V3 Fase 1B — state machine of the in-platform lesson player.
 *
 *   intro ──start()──▶ playing ──finish()──▶ summary
 *
 * GET /learning/play/{id}/ loads the lesson (learner shape: no answer key)
 * plus my attempts/assignments; start() POSTs /learning/attempts/, which
 * RESUMES the open attempt for the same lesson+assignment (200) or creates
 * one (201), then restores its answers so feedback survives a reload.
 * Answers are graded on the server (formative feedback right away; open
 * short answers come back `is_correct: null` = pending teacher review);
 * next() records progress for the activity left behind; finish() records
 * the last one and completes the attempt.
 */
export type PlayerPhase = 'intro' | 'playing' | 'summary'
export type StartBlock = 'closed' | 'noAttempts' | null

export function useLessonPlayer() {
  const lesson = ref<PlayLesson | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)
  const actionError = ref<string | null>(null)
  const busy = ref(false)
  const phase = ref<PlayerPhase>('intro')
  const index = ref(0)
  const attempt = ref<Attempt | null>(null)
  /** '' = on my own (no assignment). */
  const assignmentId = ref('')

  const answers = reactive<Record<string, AnswerResult>>({})
  const responses = reactive<Record<string, unknown>>({})
  const answering = reactive<Record<string, boolean>>({})
  const answerErrors = reactive<Record<string, string>>({})

  const activities = computed<LessonActivity[]>(() =>
    (lesson.value?.activities || []).slice().sort((a, b) => a.order - b.order),
  )
  const current = computed<LessonActivity | null>(() => activities.value[index.value] ?? null)
  const isLast = computed(() => index.value >= activities.value.length - 1)
  const progressPercent = computed(() =>
    activities.value.length ? Math.round(((index.value + 1) / activities.value.length) * 100) : 0,
  )

  const assignments = computed<Assignment[]>(() => lesson.value?.my_assignments ?? [])
  const assignment = computed<Assignment | null>(
    () => assignments.value.find((a) => a.id === assignmentId.value) ?? null,
  )
  const myAttempts = computed<Attempt[]>(() =>
    (lesson.value?.my_attempts ?? []).filter((a) => (a.assignment ?? '') === assignmentId.value),
  )
  const inProgress = computed(() => myAttempts.value.find((a) => a.status === 'in_progress') ?? null)
  const bestCompleted = computed(() =>
    myAttempts.value
      .filter((a) => a.status === 'completed' && a.score != null)
      .reduce<Attempt | null>((best, a) => (!best || (a.score ?? 0) > (best.score ?? 0) ? a : best), null),
  )
  const attemptsLeft = computed<number | null>(() => {
    const a = assignment.value
    if (!a || !a.max_attempts) return null
    return Math.max(0, a.max_attempts - myAttempts.value.length)
  })
  const startBlock = computed<StartBlock>(() => {
    const a = assignment.value
    if (!a) return null
    if (!a.is_open) return 'closed'
    if (!inProgress.value && attemptsLeft.value === 0) return 'noAttempts'
    return null
  })

  const questionsOf = (activity: LessonActivity | null): ActivityQuestion[] =>
    (activity?.questions || []).slice().sort((a, b) => (a.order ?? 0) - (b.order ?? 0))
  const allQuestions = computed(() => activities.value.flatMap((a) => questionsOf(a)))
  const unansweredCount = computed(
    () => allQuestions.value.filter((q) => q.id && !answers[q.id]).length,
  )

  function pickAssignment(requested?: string | null) {
    const list = assignments.value
    if (requested && list.some((a) => a.id === requested)) return requested
    // Resume where I left off, else the first open assignment, else on my own.
    const open = (lesson.value?.my_attempts ?? []).find(
      (a) => a.status === 'in_progress' && (!a.assignment || list.some((x) => x.id === a.assignment)),
    )
    if (open) return open.assignment ?? ''
    return list.find((a) => a.is_open)?.id ?? ''
  }

  function clearAnswers() {
    for (const store of [answers, responses, answering, answerErrors] as Record<string, unknown>[]) {
      for (const key of Object.keys(store)) delete store[key]
    }
  }

  async function load(lessonId: string, requestedAssignment?: string | null) {
    loading.value = true
    error.value = null
    try {
      lesson.value = (await playService.get(lessonId)).data
      assignmentId.value = pickAssignment(requestedAssignment)
      phase.value = 'intro'
      index.value = 0
    } catch (e) {
      lesson.value = null
      error.value = extractApiError(e)
    } finally {
      loading.value = false
    }
  }

  function rememberAttempt(next: Attempt) {
    attempt.value = next
    if (!lesson.value) return
    const list = (lesson.value.my_attempts ?? []).filter((a) => a.id !== next.id)
    lesson.value.my_attempts = [next, ...list]
  }

  async function start() {
    if (!lesson.value || busy.value || startBlock.value) return
    busy.value = true
    actionError.value = null
    try {
      const started = (await attemptService.start(lesson.value.id, assignmentId.value || null)).data
      rememberAttempt(started)
      clearAnswers()
      // Resume: restore answers (feedback included) and jump to the first
      // activity not done yet.
      const restored = (await attemptService.answers(started.id)).data || []
      for (const a of restored) {
        answers[a.question] = a
        responses[a.question] = a.response
      }
      const done = new Set(started.completed_activities || [])
      const firstOpen = activities.value.findIndex((a) => !a.id || !done.has(String(a.id)))
      index.value = firstOpen === -1 ? Math.max(0, activities.value.length - 1) : firstOpen
      phase.value = 'playing'
    } catch (e) {
      actionError.value = extractApiError(e)
    } finally {
      busy.value = false
    }
  }

  async function answer(question: ActivityQuestion) {
    const id = question.id
    if (!attempt.value || !id || answering[id]) return
    const response = responses[id]
    answering[id] = true
    delete answerErrors[id]
    try {
      answers[id] = (await attemptService.answer(attempt.value.id, id, response)).data
    } catch (e) {
      answerErrors[id] = extractApiError(e)
    } finally {
      answering[id] = false
    }
  }

  async function markDone(activity: LessonActivity | null) {
    if (!attempt.value || !activity?.id) return
    if ((attempt.value.completed_activities || []).includes(String(activity.id))) return
    rememberAttempt((await attemptService.progress(attempt.value.id, String(activity.id))).data)
  }

  async function next() {
    if (busy.value || phase.value !== 'playing') return
    if (isLast.value) return finish()
    busy.value = true
    actionError.value = null
    try {
      await markDone(current.value)
      index.value += 1
    } catch (e) {
      actionError.value = extractApiError(e)
    } finally {
      busy.value = false
    }
  }

  function prev() {
    if (phase.value === 'playing' && index.value > 0) index.value -= 1
  }

  async function finish() {
    if (!attempt.value || busy.value) return
    busy.value = true
    actionError.value = null
    try {
      await markDone(current.value)
      rememberAttempt((await attemptService.complete(attempt.value.id)).data)
      phase.value = 'summary'
    } catch (e) {
      actionError.value = extractApiError(e)
    } finally {
      busy.value = false
    }
  }

  /** Back to the intro (e.g. to start another attempt). */
  function reset() {
    attempt.value = null
    clearAnswers()
    index.value = 0
    phase.value = 'intro'
  }

  return {
    lesson,
    loading,
    error,
    actionError,
    busy,
    phase,
    index,
    attempt,
    assignmentId,
    answers,
    responses,
    answering,
    answerErrors,
    activities,
    current,
    isLast,
    progressPercent,
    assignments,
    assignment,
    myAttempts,
    inProgress,
    bestCompleted,
    attemptsLeft,
    startBlock,
    unansweredCount,
    questionsOf,
    load,
    start,
    answer,
    next,
    prev,
    finish,
    reset,
  }
}
