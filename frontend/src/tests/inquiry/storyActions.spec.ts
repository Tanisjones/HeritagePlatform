import { describe, expect, it, vi, beforeEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const publish = vi.fn()
const unpublish = vi.fn()
const toUnit = vi.fn()
const getStory = vi.fn()
const updateViz = vi.fn()
vi.mock('@/services/inquiry', () => ({
  storyService: {
    publish: (...a: unknown[]) => publish(...a),
    unpublish: (...a: unknown[]) => unpublish(...a),
    toUnit: (...a: unknown[]) => toUnit(...a),
    get: (...a: unknown[]) => getStory(...a),
  },
  visualizationService: { update: (...a: unknown[]) => updateViz(...a) },
}))
const push = vi.fn()
vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))
const auth = { isEducationAuthor: true }
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }))

import StoryActions from '@/components/inquiry/StoryActions.vue'
import type { DataStory } from '@/types/inquiry'

const viz = (id: string, extra: Record<string, unknown> = {}) => ({
  id, city: 'riobamba', question: null, title: `Viz ${id}`, description: '', spec: { source: 'heritage_items' },
  visibility: 'private', is_study_data: false, publication_approved: false, ai_assisted: false,
  author: { id: 1, name: 'Ana' }, is_mine: true, ...extra,
})

const story = (extra: Partial<DataStory> = {}): DataStory => ({
  id: 's-1', city: 'riobamba', question: null, title: 'Siglos de Riobamba', summary: '',
  blocks: [{ type: 'text', html: '<p>Hola</p>' }, { type: 'viz', visualization: 'v-1', caption: '' }],
  status: 'draft', license: 'CC-BY-4.0', published_at: null, lesson: null,
  author: { id: 1, name: 'Ana' }, is_mine: true,
  visualizations: { 'v-1': viz('v-1') as never },
  ...extra,
})

beforeEach(() => {
  for (const fn of [publish, unpublish, toUnit, getStory, updateViz, push]) fn.mockReset()
  auth.isEducationAuthor = true
})

describe('StoryActions', () => {
  it('explains why publishing failed and offers to make my visualizations public', async () => {
    publish.mockRejectedValueOnce({
      response: { status: 400, data: { blocks: "Make these visualizations public (study ones need the lead's approval) before publishing: Viz v-1" } },
    })
    const w = mount(StoryActions, { props: { story: story() } })
    await w.findAll('button').find((b) => b.text() === 'Publicar')!.trigger('click')
    await flushPromises()

    const alert = w.find('[data-testid="story-error"]')
    expect(alert.attributes('role')).toBe('alert')
    expect(alert.text()).toContain('Todavía no se puede publicar:')
    expect(alert.text()).toContain('before publishing: Viz v-1')

    updateViz.mockResolvedValue(viz('v-1', { visibility: 'public' }))
    getStory.mockResolvedValue(story({ visualizations: { 'v-1': viz('v-1', { visibility: 'public' }) as never } }))
    await alert.findAll('button').find((b) => b.text().includes('Hacer pública'))!.trigger('click')
    await flushPromises()
    expect(updateViz).toHaveBeenCalledWith('v-1', { visibility: 'public' })
    expect(w.emitted('updated')).toHaveLength(1)
  })

  it('publishes, and turns a published story into a unit for education authors', async () => {
    publish.mockResolvedValue(story({ status: 'published' }))
    const w = mount(StoryActions, { props: { story: story() } })
    expect(w.text()).not.toContain('Convertir en unidad didáctica')
    await w.findAll('button').find((b) => b.text() === 'Publicar')!.trigger('click')
    await flushPromises()
    expect(w.emitted('updated')?.[0]?.[0]).toMatchObject({ status: 'published' })

    await w.setProps({ story: story({ status: 'published' }) })
    toUnit.mockResolvedValue({ lesson: 'plan-9' })
    await w.findAll('button').find((b) => b.text() === 'Convertir en unidad didáctica')!.trigger('click')
    await flushPromises()
    expect(toUnit).toHaveBeenCalledWith('s-1')
    expect(push).toHaveBeenCalledWith({ name: 'lesson-plan-edit', params: { id: 'plan-9' } })
  })

  it('hides "Convertir en unidad" from non-authors', () => {
    auth.isEducationAuthor = false
    const w = mount(StoryActions, { props: { story: story({ status: 'published' }) } })
    expect(w.text()).not.toContain('Convertir en unidad didáctica')
    expect(w.text()).toContain('Volver a borrador')
  })
})
