import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { ref } from 'vue'

const backing = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (key: string) => backing.get(key) ?? null,
  setItem: (key: string, value: string) => void backing.set(key, String(value)),
  removeItem: (key: string) => void backing.delete(key),
  clear: () => backing.clear(),
})

const available = ref<boolean | null>(true)
const openToVisitors = ref(false)
vi.mock('@/services/aiAvailability', async () => {
  const { computed } = await import('vue')
  return {
    useAIAvailability: () => ({
      isAvailable: computed(() => available.value === true),
      isKnown: computed(() => available.value !== null),
      refresh: vi.fn(),
      markUnavailable: vi.fn(),
      askOpenToVisitors: computed(() => openToVisitors.value),
    }),
  }
})
vi.mock('vue-router', () => ({
  useRoute: () => ({ fullPath: '/riobamba/preguntale', params: { citySlug: 'riobamba' } }),
}))
vi.mock('@/composables/useCityPath', () => ({
  useCityPath: () => ({ cityPathFor: (slug: string | null | undefined, path = '') => `/${slug || 'riobamba'}${path}` }),
}))
const chatMock = vi.fn()
vi.mock('@/services/askHeritage', () => ({ askHeritageService: { chat: (...a: unknown[]) => chatMock(...a) } }))

import AskHeritageChat from '@/components/ask/AskHeritageChat.vue'
import AskHeritageLauncher from '@/components/ask/AskHeritageLauncher.vue'
import { useAuthStore } from '@/stores/auth'

describe('AskHeritageChat', () => {
  beforeEach(() => {
    openToVisitors.value = false
    backing.clear()
    sessionStorage.clear()
    setActivePinia(createPinia())
    available.value = true
    chatMock.mockReset()
  })

  it('signed out: a sign-in prompt that comes back here, no composer', () => {
    const wrapper = mount(AskHeritageChat, {
      props: { citySlug: 'riobamba', cityName: 'Riobamba' },
      global: { stubs: { RouterLink: { props: ['to'], template: '<a :data-to="JSON.stringify(to)"><slot /></a>' } } },
    })
    const prompt = wrapper.find('[data-testid="ask-signin"]')
    expect(prompt.exists()).toBe(true)
    expect(JSON.parse(prompt.find('a').attributes('data-to')!)).toEqual({ path: '/login', query: { redirect: '/riobamba/preguntale' } })
    expect(wrapper.find('textarea').exists()).toBe(false)
    expect(wrapper.find('[data-testid="ask-notice"]').text()).toContain('Asistido por IA')
  })

  it('signed out but opened to visitors by the server: the composer shows', () => {
    openToVisitors.value = true
    const wrapper = mount(AskHeritageChat, { props: { citySlug: 'riobamba', cityName: 'Riobamba' } })
    expect(wrapper.find('[data-testid="ask-signin"]').exists()).toBe(false)
    expect(wrapper.find('textarea').exists()).toBe(true)
  })

  it('AI unavailable: says so', () => {
    available.value = false
    const wrapper = mount(AskHeritageChat, { props: { citySlug: 'riobamba', cityName: 'Riobamba' } })
    expect(wrapper.find('[data-testid="ask-unavailable"]').exists()).toBe(true)
  })

  it('signed in: sends the question to the city and announces only when done', async () => {
    useAuthStore().setAuth('tok', { id: 7 })
    chatMock.mockImplementation(async (_p: unknown, { onEvent }: { onEvent: (m: unknown) => void }) => {
      onEvent({ event: 'delta', data: { text: 'Hola' } })
      onEvent({ event: 'done', data: {} })
    })
    const wrapper = mount(AskHeritageChat, { props: { citySlug: 'riobamba', cityName: 'Riobamba' } })
    await wrapper.find('textarea').setValue('¿Qué ver?')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(chatMock.mock.calls[0]![1]).toMatchObject({ citySlug: 'riobamba' })
    expect(wrapper.find('[data-testid="ask-live"]').text()).toBe('Respuesta lista. Hola')
  })
})

describe('AskHeritageLauncher', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    available.value = true
  })

  it('hidden in the all-cities mode and when the AI is unavailable', () => {
    expect(mount(AskHeritageLauncher, { props: { citySlug: 'all', cityName: '' } }).find('[data-testid="ask-launcher"]').exists()).toBe(false)
    available.value = false
    expect(mount(AskHeritageLauncher, { props: { citySlug: 'riobamba', cityName: 'Riobamba' } }).find('[data-testid="ask-launcher"]').exists()).toBe(false)
  })

  it('opens a modal dialog and closes it with Escape', async () => {
    const wrapper = mount(AskHeritageLauncher, { props: { citySlug: 'riobamba', cityName: 'Riobamba' }, attachTo: document.body })
    await wrapper.find('[data-testid="ask-launcher"]').trigger('click')
    const dialog = document.body.querySelector('[role="dialog"]')
    expect(dialog).not.toBeNull()
    dialog!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await flushPromises()
    expect(document.body.querySelector('[role="dialog"]')).toBeNull()
    wrapper.unmount()
  })
})
