import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { reactive } from 'vue'
import { toQuestionPayload, validateQuestion, validateQuestions } from '@/utils/questionValidation'
import type { ActivityQuestion, QuestionDraftActivity } from '@/types/learning'

const replace = vi.fn()
const importBank = vi.fn()
vi.mock('@/services/learning', () => ({
  activityQuestionService: {
    replace: (...a: unknown[]) => replace(...a),
    importBank: (...a: unknown[]) => importBank(...a),
  },
}))

import ActivityQuestionEditor from '@/components/learning/ActivityQuestionEditor.vue'

const single = (extra: Partial<ActivityQuestion> = {}): ActivityQuestion => ({
  question_type: 'single_choice',
  prompt: '¿Siglo de fundación?',
  choices: [
    { id: 'a', text: 'XVI', correct: true },
    { id: 'b', text: 'XIX', correct: false },
  ],
  ...extra,
})

describe('validateQuestion (mirrors ActivityQuestionSerializer.validate)', () => {
  it('accepts a well-formed question of each type', () => {
    expect(validateQuestion(single())).toEqual([])
    expect(
      validateQuestion(single({ question_type: 'multiple_choice', choices: [{ id: 'a', text: 'A', correct: true }, { id: 'b', text: 'B', correct: true }] })),
    ).toEqual([])
    expect(validateQuestion({ question_type: 'true_false', prompt: '¿Se refundó?', choices: [], correct_response: 'false' })).toEqual([])
    expect(validateQuestion({ question_type: 'short_answer', prompt: 'Explica', choices: [], correct_response: '' })).toEqual([])
  })

  it('requires at least two choices, each with text', () => {
    expect(validateQuestion(single({ choices: [{ id: 'a', text: 'A', correct: true }] }))).toContain('minChoices')
    expect(validateQuestion(single({ choices: [{ id: 'a', text: 'A', correct: true }, { id: 'b', text: '  ' }] }))).toContain('choiceText')
  })

  it('single choice needs exactly one correct, multiple at least one', () => {
    const none = [{ id: 'a', text: 'A' }, { id: 'b', text: 'B' }]
    const both = [{ id: 'a', text: 'A', correct: true }, { id: 'b', text: 'B', correct: true }]
    expect(validateQuestion(single({ choices: none }))).toContain('singleCorrect')
    expect(validateQuestion(single({ choices: both }))).toContain('singleCorrect')
    expect(validateQuestion(single({ question_type: 'multiple_choice', choices: none }))).toContain('multipleCorrect')
    expect(validateQuestion(single({ question_type: 'multiple_choice', choices: both }))).toEqual([])
  })

  it("true/false needs correct_response 'true' or 'false'", () => {
    expect(validateQuestion({ question_type: 'true_false', prompt: 'x', choices: [], correct_response: '' })).toEqual(['trueFalse'])
    expect(validateQuestion({ question_type: 'true_false', prompt: 'x', choices: [], correct_response: 'TRUE' })).toEqual([])
  })

  it('requires a prompt and whole, non-negative points', () => {
    expect(validateQuestion(single({ prompt: '  ' }))).toContain('prompt')
    expect(validateQuestion(single({ points: -1 }))).toContain('points')
    expect(validateQuestion(single({ points: 1.5 }))).toContain('points')
    expect(validateQuestion(single({ points: 0 }))).toEqual([])
  })

  it('validateQuestions reports per index', () => {
    const result = validateQuestions([single(), single({ prompt: '' })])
    expect(result.valid).toBe(false)
    expect(result.errors).toEqual([[], ['prompt']])
  })

  it('toQuestionPayload keeps ids, renumbers and drops fields that do not apply', () => {
    const payload = toQuestionPayload([
      { id: 'q1', order: 5, question_type: 'true_false', prompt: ' ¿Sí? ', choices: [{ id: 'x', text: 'x' }], correct_response: 'true', source_question: 'bank-1' },
      single({ correct_response: 'stale', points: undefined }),
    ])
    expect(payload[0]).toEqual({ id: 'q1', order: 0, question_type: 'true_false', prompt: '¿Sí?', choices: [], correct_response: 'true', feedback: '', points: 1 })
    expect(payload[1]).toMatchObject({ order: 1, correct_response: '', points: 1 })
    expect(payload[1]).not.toHaveProperty('id')
    expect(payload[1]!.choices).toEqual([{ id: 'a', text: 'XVI', correct: true }, { id: 'b', text: 'XIX', correct: false }])
  })
})

describe('ActivityQuestionEditor', () => {
  beforeEach(() => {
    replace.mockReset()
    importBank.mockReset()
  })

  const activity = (extra: Partial<QuestionDraftActivity> = {}) =>
    reactive<QuestionDraftActivity>({ order: 0, title: 'Quiz', activity_type: 'assess', kind: 'quiz', questions: [], ...extra })

  it('drafts on an unsaved activity and asks to save the plan', async () => {
    const a = activity()
    const wrapper = mount(ActivityQuestionEditor, { props: { activity: a, bankBindingSaved: false } })
    expect(wrapper.text()).toContain('las preguntas se guardarán junto con el plan')
    await wrapper.findAll('button').find((b) => b.text() === 'Añadir pregunta')!.trigger('click')
    expect(a._questions).toHaveLength(1)
    expect(a._questionsDirty).toBe(true)
    await wrapper.findAll('button').find((b) => b.text() === 'Guardar el plan ahora')!.trigger('click')
    expect(wrapper.emitted('request-save')).toHaveLength(1)
  })

  it('blocks an invalid PUT with inline errors, then saves a valid list', async () => {
    const a = activity({ id: 'act-1' })
    const wrapper = mount(ActivityQuestionEditor, { props: { activity: a, bankBindingSaved: true } })
    await wrapper.findAll('button').find((b) => b.text() === 'Añadir pregunta')!.trigger('click')
    const save = () => wrapper.findAll('button').find((b) => b.text() === 'Guardar preguntas')!.trigger('click')

    await save()
    await flushPromises()
    expect(replace).not.toHaveBeenCalled()
    expect(wrapper.find('[role="alert"]').text()).toContain('Escribe el enunciado')

    await wrapper.find('textarea').setValue('¿Siglo de fundación?')
    const options = wrapper.findAll('input[type="text"]')
    await options[0]!.setValue('XVI')
    await options[1]!.setValue('XIX')
    replace.mockImplementation((_id: string, list: ActivityQuestion[]) =>
      Promise.resolve({ data: list.map((q, i) => ({ ...q, id: `q${i}` })) }),
    )
    await save()
    await flushPromises()
    expect(replace).toHaveBeenCalledTimes(1)
    const [id, body] = replace.mock.calls[0]!
    expect(id).toBe('act-1')
    expect(body[0]).toMatchObject({ question_type: 'single_choice', prompt: '¿Siglo de fundación?', points: 1 })
    expect(body[0].choices.filter((c: { correct: boolean }) => c.correct)).toHaveLength(1)
    expect(a._questionsDirty).toBe(false)
    expect(a.questions?.[0]?.id).toBe('q0')
  })

  it('offers the bank import only when the saved activity has a saved quiz binding', async () => {
    const unsaved = mount(ActivityQuestionEditor, {
      props: { activity: activity({ id: 'act-1', lom_general: 'lom-1' }), bankBindingSaved: false },
    })
    expect(unsaved.text()).not.toContain('Importar preguntas de la ficha')

    const a = activity({ id: 'act-1', lom_general: 'lom-1' })
    importBank.mockResolvedValue({ data: [{ id: 'q9', question_type: 'true_false', prompt: '¿Piedra?', choices: [], correct_response: 'true', source_question: 'b1' }] })
    const wrapper = mount(ActivityQuestionEditor, { props: { activity: a, bankBindingSaved: true } })
    await wrapper.findAll('button').find((b) => b.text() === 'Importar preguntas de la ficha')!.trigger('click')
    await flushPromises()
    expect(importBank).toHaveBeenCalledWith('act-1')
    expect(a._questions?.[0]?.prompt).toBe('¿Piedra?')
  })
})
