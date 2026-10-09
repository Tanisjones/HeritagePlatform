import { describe, it, expect, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { reactive } from 'vue'
import { clampCount, defaultQuizSelection, planQuizItems, toDraftQuestion } from '@/utils/quizProposal'
import { toQuestionPayload } from '@/utils/questionValidation'
import type { QuestionDraftActivity } from '@/types/learning'
import type { DesignerQuestion } from '@/types/ai'

const generate = vi.fn()
vi.mock('@/services/aiAssistants', () => ({
  quizGeneratorService: { generate: (...a: unknown[]) => generate(...a) },
}))
vi.mock('@/services/api', () => ({
  default: { get: vi.fn(async () => ({ data: { results: [] } })), defaults: { baseURL: '/api/v1' } },
}))
vi.mock('@/services/learning', () => ({ activityQuestionService: { replace: vi.fn(), importBank: vi.fn() } }))
vi.mock('@/services/aiAvailability', async () => {
  const { ref } = await import('vue')
  const isAvailable = ref(true)
  return { useAIAvailability: () => ({ isAvailable, markUnavailable: vi.fn() }) }
})

const activity = (over: Partial<QuestionDraftActivity> = {}): QuestionDraftActivity =>
  reactive({
    id: 'act-1',
    order: 0,
    title: 'Quiz',
    activity_type: 'assess',
    kind: 'quiz',
    heritage_item: null,
    heritage_item_title: null,
    questions: [],
    ...over,
  }) as QuestionDraftActivity

const aiQuestions: DesignerQuestion[] = [
  {
    question_type: 'single_choice',
    prompt: '¿En qué siglo se construyó?',
    choices: [
      { id: 'a', text: 'XVI', correct: false },
      { id: 'b', text: 'XVIII', correct: true },
    ],
    correct_response: '',
    feedback: 'Tras el terremoto de 1797.',
    points: 1,
  },
  { question_type: 'true_false', prompt: '¿Es de piedra?', choices: [], correct_response: 'true', points: 1 },
]

describe('quiz proposal helpers', () => {
  const plan = [
    activity({ heritage_item: 'i1', heritage_item_title: 'Catedral' }),
    activity({ heritage_item: 'i2', heritage_item_title: 'Mercado' }),
    activity({ heritage_item: 'i1', heritage_item_title: 'Catedral' }),
  ]

  it("defaults to the activity's own item, else every item of the plan", () => {
    expect(defaultQuizSelection(activity({ heritage_item: 'i9' }), plan)).toEqual(['i9'])
    expect(defaultQuizSelection(activity(), plan)).toEqual(['i1', 'i2'])
    expect(planQuizItems(activity(), plan)).toEqual([
      { id: 'i1', title: 'Catedral' },
      { id: 'i2', title: 'Mercado' },
    ])
  })

  it('clamps the count to 1–15', () => {
    expect(clampCount(0)).toBe(1)
    expect(clampCount(40)).toBe(15)
    expect(clampCount('x')).toBe(5)
  })

  it('an accepted question becomes a fresh draft: new choice ids, marked, sent with the ai_generated flag', () => {
    let n = 0
    const draft = toDraftQuestion(aiQuestions[0]!, () => `c${++n}`)
    expect(draft.choices.map((c) => c.id)).toEqual(['c1', 'c2'])
    expect(draft.choices[1]!.correct).toBe(true)
    expect(draft._aiGenerated).toBe(true)
    expect(draft.id).toBeUndefined()
    // The proposal itself is untouched.
    expect(aiQuestions[0]!.choices[0]!.id).toBe('a')
    const [payload] = toQuestionPayload([draft])
    expect(payload).not.toHaveProperty('_aiGenerated')
    // Provenance is declared on create; the server keeps it from then on.
    expect(payload).toHaveProperty('ai_generated', true)
    expect(toQuestionPayload([{ ...draft, id: 'saved' }])[0]).not.toHaveProperty('ai_generated')
  })
})

describe('QuizGeneratorPanel → ActivityQuestionEditor', () => {
  // Note: no mockReset/mockClear here — under vitest 4 a cleared vi.fn whose
  // implementation then rejects fails the test even when the code catches it.
  // Each test installs its own implementation instead.

  async function mountEditor(a: QuestionDraftActivity, plan: QuestionDraftActivity[] = []) {
    const { default: Editor } = await import('@/components/learning/ActivityQuestionEditor.vue')
    return mount(Editor, { props: { activity: a, bankBindingSaved: false, planActivities: plan, citySlug: 'tarragona' } })
  }

  it('generates from the default items, then appends only the accepted questions to the draft', async () => {
    generate.mockResolvedValue({ questions: aiQuestions })
    const a = activity({ heritage_item: 'i1', heritage_item_title: 'Catedral' })
    const w = await mountEditor(a, [a])

    await w.find('[data-action="open-quiz-generator"] button').trigger('click')
    await w.find('[data-action="generate-questions"]').trigger('click')
    await flushPromises()

    expect(generate).toHaveBeenLastCalledWith(
      { heritage_items: ['i1'], count: 5, types: ['single_choice', 'true_false', 'short_answer'], language: 'es' },
      'tarragona',
    )
    expect(w.findAll('[data-testid="quiz-proposal"]')).toHaveLength(2)
    // Nothing joins the quiz before an explicit accept.
    expect(a._questions).toEqual([])

    await w.findAll('[data-action="accept-question"]')[0]!.trigger('click')
    expect(a._questions).toHaveLength(1)
    expect(a._questions![0]).toMatchObject({ prompt: '¿En qué siglo se construyó?', _aiGenerated: true })
    expect(a._questionsDirty).toBe(true)
    expect(w.findAll('[data-testid="quiz-proposal"]')).toHaveLength(1)

    await w.find('[data-action="discard-question"]').trigger('click')
    expect(a._questions).toHaveLength(1)
    // The accepted one is badged in the editor.
    expect(w.findAll('[data-testid="ai-badge"]').some((b) => b.text().includes('Generada por IA'))).toBe(true)
  })

  it('"Añadir todas" appends every proposal; server-flagged questions keep the badge', async () => {
    generate.mockResolvedValue({ questions: aiQuestions })
    const a = activity({
      heritage_item: 'i1',
      questions: [{ id: 'q1', question_type: 'short_answer', prompt: 'Del diseñador', choices: [], ai_generated: true }],
    })
    const w = await mountEditor(a)
    expect(w.findAll('[data-testid="ai-badge"]').length).toBeGreaterThanOrEqual(1)
    await w.find('[data-action="open-quiz-generator"] button').trigger('click')
    await w.find('[data-action="generate-questions"]').trigger('click')
    await flushPromises()
    await w.find('[data-action="accept-all-questions"]').trigger('click')
    expect(a._questions!.map((q) => q.prompt)).toEqual(['Del diseñador', '¿En qué siglo se construyó?', '¿Es de piedra?'])
  })

  it('shows the typed AI error and adds nothing', async () => {
    generate.mockImplementation(async () => {
      throw { response: { status: 502, data: { code: 'ai_invalid_output' } } }
    })
    const a = activity({ heritage_item: 'i1' })
    const w = await mountEditor(a)
    await w.find('[data-action="open-quiz-generator"] button').trigger('click')
    await w.find('[data-action="generate-questions"]').trigger('click')
    await flushPromises()
    expect(w.text()).toContain('La IA devolvió una respuesta que no se pudo interpretar')
    expect(a._questions).toEqual([])
  })
})
