import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import LicenseBadge from '@/components/common/LicenseBadge.vue'
import es from '@/i18n/locales/es.json'
import { isOpenLicense } from '@/utils/licenses'

const i18n = createI18n({ legacy: false, locale: 'es', messages: { es } })
const mountBadge = (props: Record<string, unknown>) =>
  mount(LicenseBadge, { props, global: { plugins: [i18n] } })

describe('LicenseBadge', () => {
  it('links a CC licence to its deed and marks it open', () => {
    const wrapper = mountBadge({ license: 'CC-BY-SA-4.0', attribution: 'Foto: Ana' })
    const link = wrapper.get('a')
    expect(link.text()).toBe('CC BY-SA 4.0')
    expect(link.attributes('href')).toBe('https://creativecommons.org/licenses/by-sa/4.0/')
    expect(wrapper.text()).toContain('Recurso abierto')
    expect(wrapper.text()).toContain('Foto: Ana')
  })

  it('says when no licence is specified and does not claim openness', () => {
    const wrapper = mountBadge({ license: '' })
    expect(wrapper.find('a').exists()).toBe(false)
    expect(wrapper.text()).toContain('Licencia no especificada')
    expect(wrapper.text()).not.toContain('Recurso abierto')
  })

  it('treats all-rights-reserved as closed', () => {
    expect(isOpenLicense('all-rights-reserved')).toBe(false)
    expect(isOpenLicense('CC0-1.0')).toBe(true)
  })
})
