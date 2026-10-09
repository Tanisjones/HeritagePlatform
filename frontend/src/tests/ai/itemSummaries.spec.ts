import { describe, it, expect, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import {
  approvedSummary,
  baseLanguage,
  canApproveSummary,
  hasApprovedIn,
  summaryForDisplay,
  upsertSummary,
} from '@/utils/itemSummaries'
import type { ItemSummary } from '@/types/ai'

const list = vi.fn()
const approve = vi.fn()
const generate = vi.fn()
const update = vi.fn()
vi.mock('@/services/aiAssistants', () => ({
  itemSummaryService: {
    list: (...a: unknown[]) => list(...a),
    approve: (...a: unknown[]) => approve(...a),
    generate: (...a: unknown[]) => generate(...a),
    update: (...a: unknown[]) => update(...a),
  },
}))
vi.mock('@/services/aiAvailability', async () => {
  const { ref } = await import('vue')
  const isAvailable = ref(true)
  return { useAIAvailability: () => ({ isAvailable, refresh: vi.fn(), markUnavailable: vi.fn() }) }
})
const auth = vi.hoisted(() => ({
  isTeacher: false,
  isCurator: false,
  user: null as null | { is_staff?: boolean },
  curatorOf: [] as string[],
  // Education author = teacher, curator of ANY city (CityRole grant) or staff.
  get isEducationAuthor() {
    return this.isTeacher || this.curatorOf.length > 0 || !!this.user?.is_staff
  },
  isCuratorOf(slug: string | null) {
    return !!slug && this.curatorOf.includes(slug)
  },
}))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }))

const summary = (over: Partial<ItemSummary>): ItemSummary => ({
  id: 's1',
  heritage_item: 'item-1',
  level: 'general',
  language: 'es',
  text: 'Resumen general',
  status: 'approved',
  ai_model: 'glm-5.3-flash',
  created_at: '',
  updated_at: '',
  ...over,
})

describe('summary helpers', () => {
  const items = [
    summary({ id: 'a', level: 'easy', status: 'approved', text: 'Fácil ES' }),
    summary({ id: 'b', level: 'general', status: 'draft', text: 'Borrador' }),
    summary({ id: 'c', level: 'advanced', language: 'en', text: 'Advanced EN' }),
  ]

  it('learners get approved summaries in their language, else the description', () => {
    expect(summaryForDisplay(items, 'easy', 'es', 'Desc')).toMatchObject({ text: 'Fácil ES', source: 'summary' })
    // A draft is never shown to the public…
    expect(summaryForDisplay(items, 'general', 'es', 'Desc')).toMatchObject({ text: 'Desc', source: 'description' })
    // …nor another language's summary.
    expect(summaryForDisplay(items, 'advanced', 'es', 'Desc').source).toBe('description')
    expect(approvedSummary(items, 'advanced', 'en-US')?.id).toBe('c')
    expect(baseLanguage('es-EC')).toBe('es')
    expect(hasApprovedIn(items, 'es')).toBe(true)
    expect(hasApprovedIn([items[1]!], 'es')).toBe(false)
  })

  it('approve is gated on a draft AND a curator of the item city', () => {
    expect(canApproveSummary(items[1]!, true)).toBe(true)
    expect(canApproveSummary(items[1]!, false)).toBe(false)
    expect(canApproveSummary(items[0]!, true)).toBe(false) // already approved
    expect(canApproveSummary(null, true)).toBe(false)
  })

  it('upsert replaces by id or by level+language', () => {
    const next = upsertSummary(items, summary({ id: 'b', level: 'general', status: 'approved', text: 'Ok' }))
    expect(next.filter((s) => s.level === 'general')).toHaveLength(1)
    expect(next.find((s) => s.id === 'b')!.status).toBe('approved')
  })
})

describe('ItemSummaries component', () => {
  async function mountIt(citySlug = 'riobamba') {
    const { default: ItemSummaries } = await import('@/components/ai/ItemSummaries.vue')
    const w = mount(ItemSummaries, { props: { itemId: 'item-1', citySlug, description: 'La descripción original' } })
    await flushPromises()
    return w
  }
  const asPublic = () => Object.assign(auth, { isTeacher: false, isCurator: false, user: null, curatorOf: [] })

  it('is hidden for the public when nothing is approved in their language', async () => {
    asPublic()
    list.mockResolvedValue([summary({ status: 'draft' })])
    const w = await mountIt()
    expect(w.find('[data-testid="item-summaries"]').exists()).toBe(false)
  })

  it('switches levels, falling back to the description where no approved summary exists', async () => {
    asPublic()
    list.mockResolvedValue([summary({ level: 'easy', text: 'Texto fácil' })])
    const w = await mountIt()
    expect(list).toHaveBeenLastCalledWith('item-1')
    // Default level is "general": no summary there → description.
    expect(w.find('[data-testid="summary-text"]').text()).toBe('La descripción original')
    expect(w.find('[data-testid="summary-fallback"]').exists()).toBe(true)
    await w.find('input[data-level="easy"]').setValue(true)
    expect(w.find('[data-testid="summary-text"]').text()).toBe('Texto fácil')
    expect(w.find('[data-testid="ai-badge"]').exists()).toBe(true)
    // No author tools for the public.
    expect(w.find('[data-action="generate-summary"]').exists()).toBe(false)
  })

  it('a teacher sees the draft but cannot approve it', async () => {
    Object.assign(auth, { isTeacher: true, isCurator: false, user: { is_staff: false }, curatorOf: [] })
    list.mockResolvedValue([summary({ status: 'draft', text: 'Borrador IA' })])
    const w = await mountIt()
    expect(w.find('[data-testid="summary-draft"]').text()).toContain('Borrador IA')
    // The public text is still the description (the draft isn't approved).
    expect(w.find('[data-testid="summary-text"]').text()).toBe('La descripción original')
    expect(w.find('[data-action="approve-summary"]').exists()).toBe(false)
    expect(w.find('[data-action="generate-summary"]').exists()).toBe(true)
  })

  it("a curator of ANOTHER city can't approve; a curator of the item's city can", async () => {
    Object.assign(auth, { isTeacher: false, isCurator: true, user: { is_staff: false }, curatorOf: ['tarragona'] })
    list.mockResolvedValue([summary({ status: 'draft', text: 'Borrador IA' })])
    let w = await mountIt('riobamba')
    expect(w.find('[data-action="approve-summary"]').exists()).toBe(false)

    auth.curatorOf = ['riobamba']
    approve.mockResolvedValue(summary({ status: 'approved', text: 'Borrador IA' }))
    w = await mountIt('riobamba')
    await w.find('[data-action="approve-summary"]').trigger('click')
    await flushPromises()
    expect(approve).toHaveBeenCalledWith('s1')
    expect(w.find('[data-testid="summary-text"]').text()).toBe('Borrador IA')
    expect(w.find('[data-action="approve-summary"]').exists()).toBe(false)
  })

  it('generates a draft for the chosen level and language', async () => {
    Object.assign(auth, { isTeacher: true, isCurator: false, user: {}, curatorOf: [] })
    list.mockResolvedValue([])
    generate.mockResolvedValue(summary({ id: 'n1', level: 'general', status: 'draft', text: 'Nuevo borrador' }))
    const w = await mountIt()
    await w.find('[data-action="generate-summary"]').trigger('click')
    await flushPromises()
    expect(generate).toHaveBeenCalledWith({ heritage_item: 'item-1', level: 'general', language: 'es' }, 'riobamba')
    expect(w.find('[data-testid="summary-draft"]').text()).toContain('Nuevo borrador')
  })

  it('an APPROVED summary: Editar/Regenerar only for a curator of the item city', async () => {
    list.mockResolvedValue([summary({ status: 'approved', text: 'Aprobado' })])
    // A teacher (and a curator of another city) sees it, locked.
    for (const who of [
      { isTeacher: true, isCurator: false, user: {}, curatorOf: [] },
      { isTeacher: false, isCurator: true, user: {}, curatorOf: ['tarragona'] },
    ]) {
      Object.assign(auth, who)
      const w = await mountIt('riobamba')
      expect(w.find('[data-testid="summary-draft"]').text()).toContain('Aprobado')
      expect(w.find('[data-action="edit-summary"]').exists()).toBe(false)
      expect(w.find('[data-action="generate-summary"]').exists()).toBe(false)
      expect(w.find('[data-testid="summary-locked"]').exists()).toBe(true)
    }
    // The item's city curator can edit and regenerate it.
    Object.assign(auth, { isTeacher: false, isCurator: true, user: {}, curatorOf: ['riobamba'] })
    const w = await mountIt('riobamba')
    expect(w.find('[data-action="edit-summary"]').exists()).toBe(true)
    expect(w.find('[data-action="generate-summary"]').text()).toBe('Regenerar')
    expect(w.find('[data-testid="summary-locked"]').exists()).toBe(false)
  })

  it('teachers "Proponer borrador" where no summary exists; a 403 says why', async () => {
    Object.assign(auth, { isTeacher: true, isCurator: false, user: {}, curatorOf: [] })
    list.mockResolvedValue([])
    generate.mockRejectedValueOnce({ response: { status: 403, data: { detail: 'no' } } })
    const w = await mountIt()
    const button = w.find('[data-action="generate-summary"]')
    expect(button.text()).toBe('Proponer borrador')
    await button.trigger('click')
    await flushPromises()
    expect(w.text()).toContain('Solo un curador de la ciudad de esta ficha puede cambiar un resumen aprobado.')

    Object.assign(auth, { isTeacher: false, isCurator: true, user: {}, curatorOf: ['riobamba'] })
    const w2 = await mountIt()
    expect(w2.find('[data-action="generate-summary"]').text()).toBe('Generar resumen')
  })

  it('the legacy profile role "curator" alone grants no author tools', async () => {
    Object.assign(auth, { isTeacher: false, isCurator: true, user: {}, curatorOf: [] })
    list.mockResolvedValue([summary({ status: 'approved' })])
    const w = await mountIt()
    expect(w.find('[data-testid="summary-draft"]').exists()).toBe(false)
    expect(w.find('[data-action="generate-summary"]').exists()).toBe(false)
  })
})
