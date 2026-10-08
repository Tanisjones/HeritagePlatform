import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import ConsentPanel from '@/components/research/ConsentPanel.vue'
import ObservationFormBuilder from '@/components/research/team/ObservationFormBuilder.vue'
import type { ObservationField, PublicConsentForm } from '@/types/research'

const FORM: PublicConsentForm = {
  version: 2,
  title: 'Consentimiento informado',
  body: 'Primer párrafo.\n\nSegundo párrafo.',
  data_uses: ['Análisis estadístico', 'Publicación agregada'],
  allows_ai_processing: false,
}

describe('ConsentPanel', () => {
  it('shows the text, the data uses and the AI note', () => {
    const wrapper = mount(ConsentPanel, { props: { form: FORM } })
    expect(wrapper.text()).toContain('Segundo párrafo.')
    expect(wrapper.findAll('li').map((li) => li.text())).toEqual(FORM.data_uses)
    expect(wrapper.text()).toContain('no se enviarán a ningún asistente')
    // Labels are bound to their checkboxes.
    expect(wrapper.find('label[for="consent-read"]').exists()).toBe(true)
    expect(wrapper.find('label[for="consent-adult"]').exists()).toBe(true)
  })

  it('needs both confirmations before it can accept', async () => {
    const wrapper = mount(ConsentPanel, { props: { form: FORM } })
    const button = wrapper.get('[data-test="consent-accept"]')
    expect(button.attributes('disabled')).toBeDefined()

    await wrapper.get('#consent-read').setValue(true)
    expect(button.attributes('disabled')).toBeDefined()
    await button.trigger('click')
    expect(wrapper.emitted('accept')).toBeUndefined()

    await wrapper.get('#consent-adult').setValue(true)
    expect(button.attributes('disabled')).toBeUndefined()
    await button.trigger('click')
    expect(wrapper.emitted('accept')).toEqual([[{ version: 2, adult_confirmed: true }]])
  })

  it('asks again when a new version is shown', async () => {
    const wrapper = mount(ConsentPanel, { props: { form: FORM } })
    await wrapper.get('#consent-read').setValue(true)
    await wrapper.get('#consent-adult').setValue(true)
    await wrapper.setProps({ form: { ...FORM, version: 3, allows_ai_processing: true } })
    await nextTick()
    expect((wrapper.get('#consent-read').element as HTMLInputElement).checked).toBe(false)
    expect(wrapper.get('[data-test="consent-accept"]').attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('inteligencia artificial, sin tu nombre')
  })

  it('cannot accept twice while submitting', async () => {
    const wrapper = mount(ConsentPanel, { props: { form: FORM, submitting: true } })
    await wrapper.get('#consent-read').setValue(true)
    await wrapper.get('#consent-adult').setValue(true)
    expect(wrapper.get('[data-test="consent-accept"]').attributes('disabled')).toBeDefined()
  })
})

describe('ObservationFormBuilder', () => {
  function mountBuilder(initial: ObservationField[] = []) {
    const wrapper = mount(ObservationFormBuilder, {
      props: {
        modelValue: initial,
        'onUpdate:modelValue': (value: ObservationField[]) => wrapper.setProps({ modelValue: value }),
      },
    })
    return wrapper
  }
  const model = (w: ReturnType<typeof mountBuilder>) => w.props('modelValue') as ObservationField[]

  it('adds a field and derives its code from the label', async () => {
    const wrapper = mountBuilder()
    await wrapper.get('[data-test="builder-add"]').trigger('click')
    expect(model(wrapper)).toHaveLength(1)
    await wrapper.get('#of-label-0').setValue('Oficio artesanal')
    expect(model(wrapper)[0]).toMatchObject({ label: 'Oficio artesanal', code: 'oficio_artesanal', type: 'text' })
    // A hand-edited code is no longer overwritten.
    await wrapper.get('#of-code-0').setValue('oficio')
    await wrapper.get('#of-label-0').setValue('Oficio')
    expect(model(wrapper)[0]!.code).toBe('oficio')
  })

  it('switching to a choice type adds an option row, and back removes options', async () => {
    const wrapper = mountBuilder([{ code: 'a', label: 'A', type: 'text' }])
    await wrapper.get('#of-type-0').setValue('single_choice')
    expect(model(wrapper)[0]!.options).toEqual([{ value: '', label: '' }])
    await wrapper.get('#of-0-opt-label-0').setValue('Telar')
    expect(model(wrapper)[0]!.options).toEqual([{ value: 'telar', label: 'Telar' }])
    await wrapper.get('#of-type-0').setValue('boolean')
    expect(model(wrapper)[0]!.options).toBeUndefined()
  })

  it('reorders and removes rows', async () => {
    const wrapper = mountBuilder([
      { code: 'a', label: 'A', type: 'text' },
      { code: 'b', label: 'B', type: 'number' },
    ])
    const rows = wrapper.findAll('[data-test="builder-row"]')
    await rows[1]!.findAll('button')[0]!.trigger('click') // ↑ on row 2
    expect(model(wrapper).map((f) => f.code)).toEqual(['b', 'a'])
    await wrapper.findAll('[data-test="builder-row"]')[0]!.findAll('button')[2]!.trigger('click') // remove
    expect(model(wrapper).map((f) => f.code)).toEqual(['a'])
  })

  it('shows translated per-row errors', () => {
    const wrapper = mount(ObservationFormBuilder, {
      props: { modelValue: [{ code: '', label: '', type: 'text' }], errors: { '0.code': 'codeRequired', '0.label': 'labelRequired' } },
    })
    expect(wrapper.text()).toContain('Falta el código.')
    expect(wrapper.text()).toContain('Falta la etiqueta.')
  })
})
