import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import type { PublicInstrument } from '@/types/research'

const instrumentMock = vi.fn()
const answerMock = vi.fn()
vi.mock('@/services/research', () => ({
  participationService: {
    instrument: (...a: unknown[]) => instrumentMock(...a),
    answer: (...a: unknown[]) => answerMock(...a),
  },
}))
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { id: 'i-1' } }),
  useRouter: () => ({ back: vi.fn(), push: vi.fn() }),
}))

import QuestionnaireView from '@/views/research/QuestionnaireView.vue'

const INSTRUMENT: PublicInstrument = {
  id: 'i-1', code: 'pre', title: 'Pretest', instructions: '', kind: 'pretest', is_open: true,
  items: [
    { order: 0, code: 'q1', item_type: 'likert', prompt: '¿Cuánto sabes?', options: [], scale: { min: 1, max: 5, labels: { '1': 'Nada' } }, required: true },
    { order: 1, code: 'q2', item_type: 'single_choice', prompt: '¿Siglo?', options: [{ value: 'xvi', label: 'XVI' }, { value: 'xix', label: 'XIX' }], scale: {}, required: true },
    { order: 2, code: 'q3', item_type: 'text', prompt: 'Comentario', options: [], scale: {}, required: false },
  ],
}

describe('QuestionnaireView', () => {
  beforeEach(() => {
    instrumentMock.mockReset().mockResolvedValue(INSTRUMENT)
    answerMock.mockReset()
  })

  it('renders likert, choice and text items with bound labels', async () => {
    const wrapper = mount(QuestionnaireView)
    await flushPromises()
    expect(wrapper.findAll('input[type="radio"][name="answer-q1"]')).toHaveLength(5)
    expect(wrapper.text()).toContain('Nada')
    expect(wrapper.find('label[for="answer-q2-xvi"]').exists()).toBe(true)
    expect(wrapper.find('textarea#answer-q3').exists()).toBe(true)
  })

  it('blocks submission until required items are answered', async () => {
    const wrapper = mount(QuestionnaireView)
    await flushPromises()
    await wrapper.get('form').trigger('submit')
    expect(answerMock).not.toHaveBeenCalled()
    expect(wrapper.findAll('[id$="-error"]')).toHaveLength(2)

    await wrapper.get('#answer-q1-4').setValue(true)
    await wrapper.get('#answer-q2-xvi').setValue(true)
    answerMock.mockResolvedValue({ submitted: true })
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(answerMock).toHaveBeenCalledWith('i-1', { q1: 4, q2: 'xvi' })
    expect(wrapper.text()).toContain('Tus respuestas se han guardado.')
  })

  it('treats the one-shot refusal as "already answered"', async () => {
    const wrapper = mount(QuestionnaireView)
    await flushPromises()
    await wrapper.get('#answer-q1-2').setValue(true)
    await wrapper.get('#answer-q2-xix').setValue(true)
    answerMock.mockRejectedValue({ response: { status: 400, data: ['You already answered this questionnaire.'] } })
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('Ya respondiste')
  })

  it('shows server-side per-item errors', async () => {
    const wrapper = mount(QuestionnaireView)
    await flushPromises()
    await wrapper.get('#answer-q1-2').setValue(true)
    await wrapper.get('#answer-q2-xix').setValue(true)
    answerMock.mockRejectedValue({ response: { status: 400, data: { answers: { q2: ['Not one of the options.'] } } } })
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('#answer-q2-error').text()).toBe('Not one of the options.')
  })

  it('explains when the questionnaire is not available (no consent / closed)', async () => {
    instrumentMock.mockRejectedValue({ response: { status: 403 } })
    const wrapper = mount(QuestionnaireView)
    await flushPromises()
    expect(wrapper.text()).toContain('Cuestionario no disponible')
  })
})
