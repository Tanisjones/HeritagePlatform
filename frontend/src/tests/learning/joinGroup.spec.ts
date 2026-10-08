import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { normalizeJoinCode, validateJoin } from '@/utils/learning'

const join = vi.fn()
vi.mock('@/services/learning', () => ({
  learningGroupService: { join: (...a: unknown[]) => join(...a) },
}))
let query: Record<string, string> = {}
vi.mock('vue-router', () => ({ useRoute: () => ({ query, params: {} }) }))
vi.mock('@/stores/city', () => ({
  useCityStore: () => ({ cities: [{ slug: 'riobamba', name: 'Riobamba' }] }),
}))

import JoinGroupView from '@/views/learning/JoinGroupView.vue'

describe('join validation', () => {
  it('normalises case, spaces and dashes', () => {
    expect(normalizeJoinCode(' k7q-m2p ')).toBe('K7QM2P')
    expect(normalizeJoinCode(undefined)).toBe('')
  })

  it('requires a code of 4–12 letters/digits and the adult confirmation', () => {
    expect(validateJoin('', false)).toEqual({ code: 'required', adult: 'required' })
    expect(validateJoin('AB', true)).toEqual({ code: 'format' })
    expect(validateJoin('ABC$12', true)).toEqual({ code: 'format' })
    expect(validateJoin('k7qm2p', false)).toEqual({ adult: 'required' })
    expect(validateJoin('k7qm2p', true)).toEqual({})
  })
})

describe('JoinGroupView', () => {
  beforeEach(() => {
    join.mockReset()
    query = {}
  })

  it('does not call the API until the adult box is ticked', async () => {
    query = { code: 'k7qm2p' }
    const wrapper = mount(JoinGroupView)
    expect((wrapper.find('#join-code').element as HTMLInputElement).value).toBe('K7QM2P')
    await wrapper.find('form').trigger('submit')
    expect(join).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('Debes confirmar que eres mayor de edad')
    expect(wrapper.find('#join-adult').attributes('aria-invalid')).toBe('true')
  })

  it('joins with the normalised code and adult_confirmed=true, then invites to the study', async () => {
    join.mockResolvedValue({
      data: { id: 'g1', title: 'Grado de Educación', city: 'riobamba', study: 's1', study_join_code: 'EST123' },
    })
    const wrapper = mount(JoinGroupView)
    await wrapper.find('#join-code').setValue('k7q m2p')
    await wrapper.find('#join-adult').setValue(true)
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(join).toHaveBeenCalledWith('K7QM2P', true)
    const success = wrapper.find('[data-testid="join-success"]')
    expect(success.text()).toContain('Grado de Educación')
    expect(success.text()).toContain('Riobamba')
    expect(success.text()).toContain('Ver el estudio')
  })

  it('explains an unknown or closed code', async () => {
    join.mockRejectedValue({ response: { status: 400, data: { code: ['Unknown or closed group code.'] } } })
    const wrapper = mount(JoinGroupView)
    await wrapper.find('#join-code').setValue('ZZZZZZ')
    await wrapper.find('#join-adult').setValue(true)
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').text()).toContain('no admite nuevos miembros')
  })
})
