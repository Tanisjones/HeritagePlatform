import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const play = vi.fn()
const start = vi.fn()
const answers = vi.fn()
const answer = vi.fn()
const progress = vi.fn()
const complete = vi.fn()
const heritageItem = vi.fn()

vi.mock('@/services/learning', () => ({
  playService: { get: (...a: unknown[]) => play(...a) },
  attemptService: {
    start: (...a: unknown[]) => start(...a),
    answers: (...a: unknown[]) => answers(...a),
    answer: (...a: unknown[]) => answer(...a),
    progress: (...a: unknown[]) => progress(...a),
    complete: (...a: unknown[]) => complete(...a),
  },
  learningLookupService: { heritageItem: (...a: unknown[]) => heritageItem(...a) },
}))

let routeQuery: Record<string, string> = {}
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { citySlug: 'riobamba', id: 'plan-1' }, query: routeQuery }),
}))
vi.mock('@/composables/useCityPath', () => ({
  useCityPath: () => ({ cityPathFor: (slug: string | null, p = '') => `/${slug || 'riobamba'}${p}` }),
}))

import { useLessonPlayer } from '@/composables/useLessonPlayer'
import LessonPlayerView from '@/views/learning/LessonPlayerView.vue'

const attempt = (extra: Record<string, unknown> = {}) => ({
  id: 'att-1',
  lesson: 'plan-1',
  lesson_title: 'La Riobamba colonial',
  assignment: 'asg-1',
  status: 'in_progress',
  completed_activities: [],
  score: null,
  max_score: null,
  pending_review: 0,
  started_at: '2026-10-01T10:00:00Z',
  completed_at: null,
  ...extra,
})

const assignment = (extra: Record<string, unknown> = {}) => ({
  id: 'asg-1',
  group: 'g-1',
  group_title: 'Grado de Educación',
  lesson: 'plan-1',
  lesson_title: 'La Riobamba colonial',
  opens_at: '2026-10-01T00:00:00Z',
  due_at: null,
  max_attempts: 1,
  is_open: true,
  created_at: '2026-10-01T00:00:00Z',
  ...extra,
})

function lesson(extra: Record<string, unknown> = {}) {
  return {
    id: 'plan-1',
    title: 'La Riobamba colonial',
    summary: '',
    objectives: [],
    status: 'published',
    visibility: 'public',
    city: { slug: 'riobamba', name: 'Riobamba' },
    activities: [
      { id: 'act-read', order: 0, title: 'Lee', activity_type: 'explore', kind: 'content', instructions: '<p>Lee <b>esto</b></p>' },
      {
        id: 'act-quiz',
        order: 1,
        title: 'Quiz',
        activity_type: 'assess',
        kind: 'quiz',
        questions: [
          { id: 'q-single', order: 0, question_type: 'single_choice', prompt: '¿Siglo de fundación?', points: 2,
            choices: [{ id: 'a', text: 'XVI' }, { id: 'b', text: 'XIX' }] },
          { id: 'q-open', order: 1, question_type: 'short_answer', prompt: 'Explica el terremoto de 1797', points: 1, choices: [] },
        ],
      },
    ],
    my_attempts: [],
    my_assignments: [assignment()],
    ...extra,
  }
}

beforeEach(() => {
  for (const fn of [play, start, answers, answer, progress, complete, heritageItem]) fn.mockReset()
  routeQuery = {}
  answers.mockResolvedValue({ data: [] })
  heritageItem.mockResolvedValue({ data: { title: 'Catedral', description: '', primary_image: '' } })
})

describe('useLessonPlayer', () => {
  it('starts an attempt for the requested assignment and walks to completion', async () => {
    play.mockResolvedValue({ data: lesson() })
    start.mockResolvedValue({ data: attempt() })
    progress
      .mockResolvedValueOnce({ data: attempt({ completed_activities: ['act-read'] }) })
      .mockResolvedValueOnce({ data: attempt({ completed_activities: ['act-read', 'act-quiz'] }) })
    complete.mockResolvedValue({
      data: attempt({ status: 'completed', score: 2, max_score: 3, pending_review: 1, completed_activities: ['act-read', 'act-quiz'] }),
    })
    const p = useLessonPlayer()

    await p.load('plan-1', 'asg-1')
    expect(play).toHaveBeenCalledWith('plan-1')
    expect(p.phase.value).toBe('intro')
    expect(p.assignmentId.value).toBe('asg-1')

    await p.start()
    expect(start).toHaveBeenCalledWith('plan-1', 'asg-1')
    expect(p.phase.value).toBe('playing')
    expect(p.current.value?.id).toBe('act-read')

    await p.next()
    expect(progress).toHaveBeenCalledWith('att-1', 'act-read')
    expect(p.current.value?.id).toBe('act-quiz')
    expect(p.isLast.value).toBe(true)

    await p.next() // last activity → finish
    expect(progress).toHaveBeenLastCalledWith('att-1', 'act-quiz')
    expect(complete).toHaveBeenCalledWith('att-1')
    expect(p.phase.value).toBe('summary')
    expect(p.attempt.value?.score).toBe(2)
    // The completed attempt now counts: max_attempts=1 → no retry.
    expect(p.startBlock.value).toBe('noAttempts')
  })

  it('resumes an in-progress attempt: restores answers and skips done activities', async () => {
    const open = attempt({ completed_activities: ['act-read'] })
    play.mockResolvedValue({ data: lesson({ my_attempts: [open] }) })
    start.mockResolvedValue({ data: open })
    answers.mockResolvedValue({
      data: [{ question: 'q-single', response: 'b', is_correct: false, points_awarded: 0, feedback: 'Fundada en 1534.', teacher_feedback: '', answered_at: '' }],
    })
    const p = useLessonPlayer()
    await p.load('plan-1') // no ?assignment=: picks the one with the open attempt
    expect(p.assignmentId.value).toBe('asg-1')
    expect(p.inProgress.value?.id).toBe('att-1')

    await p.start()
    expect(answers).toHaveBeenCalledWith('att-1')
    expect(p.current.value?.id).toBe('act-quiz')
    expect(p.responses['q-single']).toBe('b')
    expect(p.answers['q-single']?.feedback).toBe('Fundada en 1534.')
    expect(p.unansweredCount.value).toBe(1)
  })

  it('records answers and keeps the server feedback per question', async () => {
    play.mockResolvedValue({ data: lesson() })
    start.mockResolvedValue({ data: attempt() })
    const p = useLessonPlayer()
    await p.load('plan-1', 'asg-1')
    await p.start()
    const [single, open] = p.questionsOf(p.activities.value[1] ?? null)

    answer.mockResolvedValueOnce({ data: { question: 'q-single', response: 'a', is_correct: true, points_awarded: 2, feedback: 'Fundada en 1534.', teacher_feedback: '', answered_at: '' } })
    p.responses['q-single'] = 'a'
    await p.answer(single!)
    expect(answer).toHaveBeenCalledWith('att-1', 'q-single', 'a')
    expect(p.answers['q-single']?.is_correct).toBe(true)

    answer.mockResolvedValueOnce({ data: { question: 'q-open', response: 'Destruyó la ciudad', is_correct: null, points_awarded: null, feedback: '', teacher_feedback: '', answered_at: '' } })
    p.responses['q-open'] = 'Destruyó la ciudad'
    await p.answer(open!)
    expect(p.answers['q-open']?.is_correct).toBeNull()

    answer.mockRejectedValueOnce({ response: { data: { detail: 'The assignment is closed.' } } })
    await p.answer(single!)
    expect(p.answerErrors['q-single']).toBe('The assignment is closed.')
  })

  it('blocks starting a closed assignment and plays on my own without one', async () => {
    play.mockResolvedValue({ data: lesson({ my_assignments: [assignment({ is_open: false })] }) })
    start.mockResolvedValue({ data: attempt({ assignment: null }) })
    const p = useLessonPlayer()
    await p.load('plan-1', 'asg-1')
    expect(p.startBlock.value).toBe('closed')
    await p.start()
    expect(start).not.toHaveBeenCalled()

    p.assignmentId.value = ''
    expect(p.startBlock.value).toBeNull()
    await p.start()
    expect(start).toHaveBeenCalledWith('plan-1', null)
  })
})

describe('LessonPlayerView', () => {
  it('renders the intro, the activity, formative feedback and the summary', async () => {
    routeQuery = { assignment: 'asg-1' }
    play.mockResolvedValue({ data: lesson() })
    start.mockResolvedValue({ data: attempt({ completed_activities: ['act-read'] }) })
    const wrapper = mount(LessonPlayerView)
    await flushPromises()

    expect(wrapper.find('[data-testid="player-intro"]').exists()).toBe(true)
    await wrapper.findAll('button').find((b) => b.text() === 'Empezar')!.trigger('click')
    await flushPromises()

    // Resumed at the quiz (the reading is already done).
    expect(wrapper.text()).toContain('Actividad 2 de 2')
    expect(wrapper.find('[role="progressbar"]').attributes('aria-valuenow')).toBe('2')

    answer.mockResolvedValueOnce({ data: { question: 'q-open', response: 'Algo', is_correct: null, points_awarded: null, feedback: '', teacher_feedback: '', answered_at: '' } })
    await wrapper.find('textarea').setValue('Algo')
    const checks = wrapper.findAll('button').filter((b) => b.text() === 'Comprobar')
    await checks[1]!.trigger('click')
    await flushPromises()
    expect(answer).toHaveBeenCalledWith('att-1', 'q-open', 'Algo')
    expect(wrapper.find('[data-testid="answer-feedback"]').text()).toContain('pendiente de revisión del docente')

    progress.mockResolvedValue({ data: attempt({ completed_activities: ['act-read', 'act-quiz'] }) })
    complete.mockResolvedValue({ data: attempt({ status: 'completed', score: 2, max_score: 3, pending_review: 1 }) })
    await wrapper.findAll('button').find((b) => b.text() === 'Terminar')!.trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-testid="summary-score"]').text()).toBe('2 / 3')
    expect(wrapper.text()).toContain('1 respuesta pendiente de revisión')
  })

  it('renders instructions as (server-sanitized) HTML', async () => {
    play.mockResolvedValue({ data: lesson() })
    start.mockResolvedValue({ data: attempt() })
    const wrapper = mount(LessonPlayerView)
    await flushPromises()
    await wrapper.findAll('button').find((b) => b.text() === 'Empezar')!.trigger('click')
    await flushPromises()
    expect(wrapper.find('.prose b').text()).toBe('esto')
  })
})
