import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import type { SSEMessage } from '@/services/aiStream'

const backing = new Map<string, string>()
vi.stubGlobal('sessionStorage', {
  getItem: (k: string) => backing.get(k) ?? null,
  setItem: (k: string, v: string) => void backing.set(k, String(v)),
  removeItem: (k: string) => void backing.delete(k),
})

const chat = vi.fn()
const create = vi.fn()
vi.mock('@/services/aiAssistants', () => ({
  unitDesignerService: {
    chat: (...a: unknown[]) => chat(...a),
    create: (...a: unknown[]) => create(...a),
  },
}))
vi.mock('@/services/api', () => ({ ALL_CITIES: '__all__', default: {} }))
vi.mock('@/services/aiAvailability', async () => {
  const { ref, computed } = await import('vue')
  const available = ref(true)
  return {
    useAIAvailability: () => ({
      isAvailable: computed(() => available.value),
      isKnown: computed(() => true),
      refresh: vi.fn(),
      markUnavailable: vi.fn(),
    }),
  }
})
const push = vi.fn()
vi.mock('vue-router', () => ({
  useRouter: () => ({ push }),
  useRoute: () => ({ params: {} }),
  RouterLink: { template: '<a><slot /></a>' },
}))
vi.mock('@/stores/city', () => ({
  useCityStore: () => ({
    activeCitySlug: 'riobamba',
    cities: [{ slug: 'riobamba', name: 'Riobamba' }],
    loaded: true,
    load: vi.fn(),
  }),
}))
const toast = { success: vi.fn(), error: vi.fn(), info: vi.fn() }
vi.mock('@/composables/useDialogs', () => ({ useToast: () => toast, useConfirm: () => ({ confirm: vi.fn() }) }))

const proposal = {
  unit: {
    title: 'Patrimonio colonial',
    summary: '',
    subject: 'Historia',
    grade_level: '8.º',
    estimated_total_minutes: null,
    objectives: ['Conocer la catedral'],
    activities: [
      {
        title: 'Visita a la catedral', activity_type: 'explore', kind: 'quiz', instructions: '<p>Mira</p>', duration_minutes: 30,
        heritage_item_id: 'i1', heritage_item_title: 'Catedral', route_id: null, route_title: null,
        questions: [{ question_type: 'true_false', prompt: '¿Colonial?', choices: [], correct_response: 'true' }],
      },
    ],
  },
  warnings: ['Una ruta propuesta no existe; se ha quitado.'],
}

describe('UnitDesignerView', () => {
  beforeEach(() => push.mockClear())

  it('streams the reply with tool chips, shows the proposal, and "Crear borrador" opens the editor', async () => {
    backing.clear()
    chat.mockImplementation(async (_payload: unknown, { onEvent }: { onEvent: (m: SSEMessage) => void }) => {
      onEvent({ event: 'status', data: { text: 'search_heritage' } })
      onEvent({ event: 'delta', data: { text: 'He preparado **una unidad**:' } })
      onEvent({ event: 'proposal', data: proposal })
      onEvent({ event: 'done', data: {} })
    })
    create.mockResolvedValue({ id: 'plan-7', warnings: [] })

    const { default: View } = await import('@/views/education/UnitDesignerView.vue')
    const w = mount(View)
    await flushPromises()

    await w.find('#designer-input').setValue('Una unidad sobre la catedral')
    await w.find('form').trigger('submit')
    await flushPromises()

    expect(chat).toHaveBeenCalledTimes(1)
    expect(chat.mock.calls[0]![1].citySlug).toBe('riobamba')
    const log = w.find('[data-testid="designer-log"]')
    expect(log.text()).toContain('Una unidad sobre la catedral')
    expect(log.text()).toContain('Buscando fichas…')
    expect(log.find('strong').text()).toBe('una unidad') // **bold** rendered as an element, never v-html
    const card = w.find('[data-testid="unit-proposal"]')
    expect(card.text()).toContain('Patrimonio colonial')
    expect(card.text()).toContain('Catedral')
    expect(card.text()).toContain('1 pregunta')
    expect(card.text()).toContain('Una ruta propuesta no existe')
    expect(w.find('[data-testid="designer-live"]').text()).toContain('Propuesta de unidad lista')

    await card.find('[data-action="create-draft"]').trigger('click')
    await flushPromises()
    expect(create).toHaveBeenCalledWith(proposal.unit, 'riobamba')
    expect(push).toHaveBeenCalledWith({ name: 'lesson-plan-edit', params: { id: 'plan-7' } })
    expect(toast.success).toHaveBeenCalled()
  })

  it('"Pedir cambios" focuses the composer in changes mode; the conversation survives a remount', async () => {
    const { default: View } = await import('@/views/education/UnitDesignerView.vue')
    const w = mount(View, { attachTo: document.body })
    await flushPromises()
    // Restored from sessionStorage (written by the previous test).
    expect(w.find('[data-testid="unit-proposal"]').exists()).toBe(true)
    await w.find('[data-action="request-changes"]').trigger('click')
    await flushPromises()
    expect(w.find('label[for="designer-input"]').text()).toBe('¿Qué quieres cambiar de la propuesta?')
    expect(document.activeElement?.id).toBe('designer-input')
    w.unmount()
  })
})
