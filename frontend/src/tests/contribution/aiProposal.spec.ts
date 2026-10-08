import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { reactive } from 'vue'
import { acceptProposal, buildProposals, withoutProposal, MAX_TAGS } from '@/utils/aiProposal'
import AiProposalCard from '@/components/contribution/quick/AiProposalCard.vue'
import type { QuickContributionFields } from '@/types/contribution'

const contributionDraft = vi.fn()
const contributionMetadata = vi.fn()
vi.mock('@/services/api', () => ({
  default: { get: vi.fn(), post: vi.fn(), defaults: { baseURL: '/api/v1' } },
  aiService: {
    contributionDraft: (...a: unknown[]) => contributionDraft(...a),
    contributionMetadata: (...a: unknown[]) => contributionMetadata(...a),
  },
}))
vi.mock('@/services/aiAvailability', () => ({
  useAIAvailability: () => ({ markUnavailable: vi.fn() }),
}))

describe('buildProposals', () => {
  it('proposes only non-empty suggestions that differ from what is there', () => {
    const p = buildProposals(
      { title: 'Iglesia', description: 'Vieja iglesia' },
      { title: 'Iglesia de San Antonio', description: 'Vieja iglesia', historical_period: '' },
    )
    expect(p).toEqual([{ field: 'title', current: 'Iglesia', suggested: 'Iglesia de San Antonio' }])
  })

  it('drops historical periods outside the vocabulary', () => {
    expect(buildProposals({}, { historical_period: 'baroque' }, ['colonial'])).toEqual([])
    expect(buildProposals({}, { historical_period: 'colonial' }, ['colonial'])).toEqual([
      { field: 'historical_period', current: '', suggested: 'colonial' },
    ])
  })

  it('turns keywords into an additive tags proposal without duplicates or overflow', () => {
    const p = buildProposals({ tags: ['Barroco'] }, { keywords: ['barroco', 'iglesia', ' fe,  popular '] })
    expect(p).toEqual([
      { field: 'tags', current: 'Barroco', suggested: 'iglesia, fe popular', addTags: ['iglesia', 'fe popular'] },
    ])
    const full = Array.from({ length: MAX_TAGS }, (_, i) => `t${i}`)
    expect(buildProposals({ tags: full }, { keywords: ['nuevo'] })).toEqual([])
  })
})

describe('acceptProposal / withoutProposal', () => {
  it('accepting writes only that field; discarding changes nothing', () => {
    const target = { title: 'Mío', description: 'Lo que escribí', tags: ['a'] }
    const proposals = buildProposals(target, { title: 'IA', description: 'Texto IA', keywords: ['b'] })
    expect(proposals.map((p) => p.field)).toEqual(['title', 'description', 'tags'])

    acceptProposal(target, proposals[0]!)
    let pending = withoutProposal(proposals, 'title')
    expect(target).toEqual({ title: 'IA', description: 'Lo que escribí', tags: ['a'] })

    pending = withoutProposal(pending, 'description') // discard
    expect(target.description).toBe('Lo que escribí')

    acceptProposal(target, pending[0]!)
    expect(target.tags).toEqual(['a', 'b'])
  })
})

describe('AiProposalCard', () => {
  const proposals = [
    { field: 'title' as const, current: 'Mío', suggested: 'IA' },
    { field: 'description' as const, current: '', suggested: 'Texto IA' },
  ]

  it('shows current vs suggested and emits per-field decisions', async () => {
    const w = mount(AiProposalCard, { props: { proposals } })
    const title = w.find('[data-field="title"]')
    expect(title.text()).toContain('Mío')
    expect(title.text()).toContain('IA')
    // An empty current value is labelled, not blank.
    expect(w.find('[data-field="description"]').text()).toContain('(vacío)')

    await w.find('[data-action="accept-title"]').trigger('click')
    await w.find('[data-action="discard-description"]').trigger('click')
    expect(w.emitted('accept')).toEqual([['title']])
    expect(w.emitted('discard')).toEqual([['description']])
  })

  it('renders nothing without proposals', () => {
    expect(mount(AiProposalCard, { props: { proposals: [] } }).html()).not.toContain('<section')
  })
})

describe('WhatStep "Sugerir con IA"', () => {
  const fields = (): QuickContributionFields =>
    reactive({
      title: 'Mural',
      description: 'Lo escribí yo',
      heritage_type: null,
      heritage_category: null,
      parish: null,
      address: '',
      location: { type: 'Point', coordinates: [-78.6, -1.6] },
      historical_period: '',
      external_registry_url: '',
      tags: [],
      suggested_category: '',
    }) as QuickContributionFields

  beforeEach(() => {
    contributionDraft.mockReset()
    contributionMetadata.mockReset()
  })

  async function mountStep(f: QuickContributionFields) {
    const { default: WhatStep } = await import('@/components/contribution/quick/WhatStep.vue')
    return mount(WhatStep, { props: { fields: f, types: [], categories: [], aiAvailable: true } })
  }

  it('does not overwrite what the user typed until a proposal is accepted', async () => {
    contributionDraft.mockResolvedValue({ title: 'Mural del mercado', description: 'Descripción de la IA' })
    const f = fields()
    const w = await mountStep(f)

    const aiButton = w.findAll('button').find((b) => b.text().includes('Sugerir con IA'))!
    await aiButton.trigger('click')
    await flushPromises()

    // Proposal shown; fields untouched.
    expect(w.find('[data-field="title"]').exists()).toBe(true)
    expect(f.title).toBe('Mural')
    expect(f.description).toBe('Lo escribí yo')

    await w.find('[data-action="accept-title"]').trigger('click')
    expect(f.title).toBe('Mural del mercado')
    expect(f.description).toBe('Lo escribí yo')
    expect(w.find('[data-field="title"]').exists()).toBe(false)

    await w.find('[data-action="discard-description"]').trigger('click')
    expect(f.description).toBe('Lo escribí yo')
    expect(w.find('[data-field="description"]').exists()).toBe(false)
  })

  it('says so when the AI has nothing different to propose', async () => {
    contributionDraft.mockResolvedValue({ title: 'Mural', description: 'Lo escribí yo' })
    const w = await mountStep(fields())
    await w.findAll('button').find((b) => b.text().includes('Sugerir con IA'))!.trigger('click')
    await flushPromises()
    expect(w.text()).toContain('La IA no tiene nada distinto que proponer.')
  })

  it('shows the typed AI error instead of a proposal on failure', async () => {
    contributionDraft.mockRejectedValue({ response: { status: 429, data: { code: 'ai_rate_limited' } } })
    const w = await mountStep(fields())
    await w.findAll('button').find((b) => b.text().includes('Sugerir con IA'))!.trigger('click')
    await flushPromises()
    expect(w.find('[data-field="title"]').exists()).toBe(false)
    expect(w.find('.text-red-700').exists()).toBe(true)
  })
})
