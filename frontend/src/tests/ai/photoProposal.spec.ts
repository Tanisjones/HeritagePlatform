import { describe, it, expect, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { reactive } from 'vue'
import { buildContributionPayload, sendContributionEntry, uploadDraftImages } from '@/services/contributionSender'
import { buildProposals, withEditedValue } from '@/utils/aiProposal'
import type { CapturedMedia, OutboxEntry, QuickContributionFields } from '@/types/contribution'

const propose = vi.fn()
vi.mock('@/services/aiAssistants', () => ({
  photoAssistService: { propose: (...a: unknown[]) => propose(...a) },
}))
const contributionDraft = vi.fn()
vi.mock('@/services/api', () => ({
  default: { get: vi.fn(), post: vi.fn(), defaults: { baseURL: '/api/v1' } },
  aiService: { contributionDraft: (...a: unknown[]) => contributionDraft(...a), contributionMetadata: vi.fn() },
}))
vi.mock('@/services/aiAvailability', () => ({
  useAIAvailability: () => ({ markUnavailable: vi.fn() }),
}))

const photo = (localId: string, mediaId?: string): CapturedMedia => ({
  localId,
  kind: 'image',
  source: 'camera',
  blob: new Blob([`bytes-${localId}`], { type: 'image/jpeg' }),
  name: `${localId}.jpg`,
  mimeType: 'image/jpeg',
  size: 10,
  mediaId,
})

const fields = (): QuickContributionFields =>
  reactive({
    title: 'Mural',
    description: '',
    heritage_type: null,
    heritage_category: null,
    parish: null,
    address: '',
    location: { type: 'Point', coordinates: [-78.6, -1.6] },
    historical_period: '',
    external_registry_url: '',
    tags: [],
    suggested_category: '',
    ai_assisted: false,
  }) as QuickContributionFields

describe('uploading the draft photos early (no double upload)', () => {
  it('uploads only photos without an id, writes the id on the same media object, max 4', async () => {
    const media = [photo('a', 'm-a'), photo('b'), { ...photo('rec'), kind: 'audio' as const }, photo('c'), photo('d'), photo('e')]
    let n = 0
    const upload = vi.fn(async () => `m-${++n}`)
    const ids = await uploadDraftImages(media, upload)
    expect(upload).toHaveBeenCalledTimes(3) // b, c, d — a already had one, e is the 5th photo
    expect(ids).toEqual(['m-a', 'm-1', 'm-2', 'm-3'])
    expect(media[1]!.mediaId).toBe('m-1')
    expect(media[2]!.mediaId).toBeUndefined() // audio untouched
    // The ONE provisional upload: no alt text written yet (F4 review #4).
    expect(upload).toHaveBeenCalledWith(expect.any(File), 'image', { provisional: true })

    // The later send (live or outbox replay) skips what is already uploaded.
    const entry: OutboxEntry = {
      id: 'e', createdAt: 0, updatedAt: 0, ownerId: 1, citySlug: 'riobamba', clientUuid: 'u',
      // The quick flow requires alt text on every image before it sends.
      fields: { title: 'T', ai_assisted: true },
      media: media.map((m) => (m.kind === 'image' ? { ...m, altText: `Foto ${m.localId} del mural` } : { ...m })),
      mediaIds: { images: [], audio: [], video: [], documents: [] }, status: 'pending', attempts: 0,
    }
    const sendUpload = vi.fn(async () => 'late')
    const post = vi.fn(async (_payload: Record<string, unknown>, _city: string | null) => ({ data: {} }))
    const setAlt = vi.fn(async () => ({}))
    await sendContributionEntry(entry, { upload: sendUpload, post, setAlt })
    expect(sendUpload).toHaveBeenCalledTimes(2) // only the audio and the 5th photo
    // The provisional uploads get their alt PATCHed before the POST.
    expect(setAlt).toHaveBeenCalledWith('m-1', 'Foto b del mural')
    const payload = post.mock.calls[0]![0]
    expect(payload.images).toEqual(expect.arrayContaining(['m-a', 'm-1', 'm-2', 'm-3']))
    expect(payload.ai_assisted).toBe(true)
  })

  it('ai_assisted is sent only when true', () => {
    const base: OutboxEntry = {
      id: 'e', createdAt: 0, updatedAt: 0, ownerId: 1, citySlug: null, fields: { title: 'T', ai_assisted: false },
      media: [], mediaIds: { images: [], audio: [], video: [], documents: [] }, status: 'pending', attempts: 0,
    }
    expect(buildContributionPayload(base)).not.toHaveProperty('ai_assisted')
    expect(buildContributionPayload({ ...base, fields: { title: 'T', ai_assisted: true } }).ai_assisted).toBe(true)
  })

  it('an edited tags proposal adds the edited list', () => {
    const [tags] = buildProposals({ tags: [] }, { keywords: ['iglesia', 'barroco'] })
    expect(withEditedValue(tags!, 'iglesia,  fe popular ,')).toMatchObject({ addTags: ['iglesia', 'fe popular'] })
  })
})

describe('WhatStep "Rellenar con IA a partir de la foto"', () => {
  async function mountStep(f: QuickContributionFields, media: CapturedMedia[], prepareImages = vi.fn(async () => ['m-1'])) {
    const { default: WhatStep } = await import('@/components/contribution/quick/WhatStep.vue')
    const w = mount(WhatStep, {
      props: { fields: f, types: [], categories: [], aiAvailable: true, media, prepareImages, citySlug: 'riobamba' },
    })
    return { w, prepareImages }
  }
  const photoButton = (w: Awaited<ReturnType<typeof mountStep>>['w']) =>
    w.find('[data-test="photo-ai"] button')

  it('is offered only when the draft has a photo', async () => {
    const { w } = await mountStep(fields(), [])
    expect(w.find('[data-test="photo-ai"]').exists()).toBe(false)
  })

  it('uploads first, proposes per field, and accepting any field marks ai_assisted', async () => {
    propose.mockResolvedValue({
      title: 'Mural del mercado',
      description: 'Pintura mural en la fachada del mercado.',
      historical_period: 'contemporary',
      keywords: ['mural', 'mercado'],
    })
    const f = fields()
    const { w, prepareImages } = await mountStep(f, [photo('a')])
    await photoButton(w).trigger('click')
    await flushPromises()

    expect(prepareImages).toHaveBeenCalledTimes(1)
    expect(propose).toHaveBeenLastCalledWith({ media: ['m-1'], notes: 'Mural', language: 'es' }, 'riobamba', expect.any(AbortSignal))
    // Proposals shown, nothing overwritten yet.
    expect(w.find('[data-field="title"]').exists()).toBe(true)
    expect(w.find('[data-field="historical_period"]').exists()).toBe(true)
    expect(f.title).toBe('Mural')
    expect(f.ai_assisted).toBe(false)

    await w.find('[data-action="discard-title"]').trigger('click')
    expect(f.ai_assisted).toBe(false) // discarding is not AI-assisted

    // Edit the description proposal, then accept the edited text.
    await w.find('[data-action="edit-description"]').trigger('click')
    await w.find('[data-field="description"] textarea').setValue('Mural pintado en 2010 en la fachada.')
    await w.find('[data-action="accept-description"]').trigger('click')
    expect(f.description).toBe('Mural pintado en 2010 en la fachada.')
    expect(f.ai_assisted).toBe(true)
    expect(f.title).toBe('Mural')
  })

  it('an upload failure is explained and the AI is not called', async () => {
    propose.mockClear()
    const prepare = vi.fn(async () => {
      throw { message: 'Network error' }
    })
    const { w } = await mountStep(fields(), [photo('a')], prepare)
    await photoButton(w).trigger('click')
    await flushPromises()
    expect(propose).not.toHaveBeenCalled()
    expect(w.text()).toContain('No se pudieron subir las fotos')
  })

  it('AI calls skip the anonymous retry and report a 401 to the flow (no redirect)', async () => {
    contributionDraft.mockRejectedValueOnce({ response: { status: 401, data: {} } })
    const { w } = await mountStep(fields(), [])
    await w.findAll('button').find((b) => b.text().includes('Sugerir'))!.trigger('click')
    await flushPromises()
    expect(contributionDraft).toHaveBeenCalledWith(expect.any(Object), expect.objectContaining({ skipAnonymousRetry: true }))
    expect(w.emitted('session-expired')).toHaveLength(1)
    expect(w.text()).toContain('Tu sesión ha caducado.')

    // An upload 401 too.
    const prepare = vi.fn(async () => {
      throw { response: { status: 401 } }
    })
    const { w: w2 } = await mountStep(fields(), [photo('a')], prepare)
    await photoButton(w2).trigger('click')
    await flushPromises()
    expect(w2.emitted('session-expired')).toHaveLength(1)
  })
})
