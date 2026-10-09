import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { defineComponent, h, nextTick } from 'vue'
import { UnsentUploads, syncMediaIds, uploadDraftImages } from '@/services/contributionSender'
import type { CapturedMedia } from '@/types/contribution'

/**
 * V3 Fase 2 review fixes — early photo uploads of the quick flow ("Rellenar
 * con IA a partir de la foto"): navigation waits for them, nothing is
 * uploaded twice, dropped uploads are deleted, and a 401 from an AI call
 * parks the in-memory draft in the outbox before signing in again.
 */
const backing = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (key: string) => backing.get(key) ?? null,
  setItem: (key: string, value: string) => void backing.set(key, String(value)),
  removeItem: (key: string) => void backing.delete(key),
  clear: () => backing.clear(),
})
vi.stubGlobal('caches', { keys: async () => [], delete: async () => true })

const io = vi.hoisted(() => ({
  uploads: [] as { resolve: (id: string) => void; reject: (e: unknown) => void; name: string }[],
  autoId: 0,
  auto: true,
  remove: vi.fn(async (_id: string) => undefined),
  propose: vi.fn(),
  post: vi.fn(),
  enqueue: vi.fn(async (input: unknown) => input),
  push: vi.fn(async (_to: unknown) => undefined),
}))

vi.mock('@/services/api', () => ({
  default: {
    get: vi.fn(async (url: string) => ({ data: url === '/parishes/' ? [{ id: 1, name: 'Veloz' }] : [{ id: 3, name: 'X' }] })),
    post: vi.fn(),
    delete: vi.fn(),
    defaults: { baseURL: '/api/v1' },
  },
  aiService: { contributionDraft: vi.fn(), contributionMetadata: vi.fn(), status: vi.fn() },
  ALL_CITIES: '__all__',
  CITY_STORAGE_KEY: 'hp_city',
  cityService: { list: vi.fn(async () => ({ data: [] })) },
  authService: { me: vi.fn() },
  setRequestCity: vi.fn(),
}))
vi.mock('@/services/aiAssistants', () => ({
  mediaService: { remove: (id: string) => io.remove(id), update: async () => undefined },
  photoAssistService: { propose: (...a: unknown[]) => io.propose(...a) },
}))
vi.mock('@/services/aiAvailability', async () => {
  const { ref } = await import('vue')
  return { useAIAvailability: () => ({ isAvailable: ref(true), refresh: vi.fn(), markUnavailable: vi.fn() }) }
})
vi.mock('@/composables/useFileUpload', async () => {
  const { ref } = await import('vue')
  return {
    useFileUpload: () => ({
      uploading: ref(false),
      progress: ref(0),
      abort: vi.fn(),
      uploadFile: (file: File) =>
        io.auto
          ? Promise.resolve(`srv-${++io.autoId}`)
          : new Promise<string>((resolve, reject) => io.uploads.push({ resolve, reject, name: file.name })),
    }),
  }
})
vi.mock('@/stores/outbox', () => ({
  postContribution: (...a: unknown[]) => io.post(...a),
  useOutboxStore: () => ({ init: vi.fn(), enqueue: io.enqueue }),
}))
vi.mock('vue-router', () => ({
  useRoute: () => ({ fullPath: '/riobamba/contribute' }),
  useRouter: () => ({ push: io.push }),
}))

import { useAuthStore } from '@/stores/auth'

const photo = (localId: string, mediaId?: string): CapturedMedia => ({
  localId,
  kind: 'image',
  source: 'camera',
  blob: new Blob([`bytes-${localId}`], { type: 'image/jpeg' }),
  name: `${localId}.jpg`,
  mimeType: 'image/jpeg',
  size: 10,
  mediaId,
  // Images need alternative text before they can be sent (WCAG 1.1.1).
  altText: `Foto de prueba ${localId}`,
})

describe('early-upload bookkeeping helpers', () => {
  it('uploadDraftImages reports each new upload; syncMediaIds copies ids back by localId', async () => {
    const media = [photo('a', 'm-a'), photo('b')]
    const seen: string[] = []
    await uploadDraftImages(media, async () => 'm-b', undefined, (m, id) => seen.push(`${m.localId}:${id}`))
    expect(seen).toEqual(['b:m-b'])

    const draft = [photo('a'), photo('b'), photo('c')]
    const synced = syncMediaIds([photo('a', 'x'), photo('c', 'z')], draft)
    expect(draft.map((m) => m.mediaId)).toEqual(['x', undefined, 'z'])
    expect(synced.map((m) => m.localId)).toEqual(['a', 'c'])
  })

  it('UnsentUploads: orphans, release, take all', () => {
    const u = new UnsentUploads()
    u.add('m1', 'a')
    u.add('m2', 'b')
    u.add('m3', 'c')
    expect(u.takeOrphans([photo('a'), photo('c')])).toEqual(['m2'])
    u.release(['m1'])
    expect(u.takeAll()).toEqual(['m3'])
    expect(u.size).toBe(0)
  })
})

describe('QuickContributionFlow early uploads', () => {
  const WhereStub = defineComponent({ name: 'WhereStep', setup: () => () => h('div') })

  beforeEach(() => {
    backing.clear()
    setActivePinia(createPinia())
    useAuthStore().setAuth('jwt', { id: 7 })
    io.uploads = []
    io.autoId = 0
    io.auto = true
    io.remove.mockClear()
    io.propose.mockReset()
    io.post.mockReset()
    io.enqueue.mockClear()
    io.push.mockClear()
  })

  type FlowApi = {
    step: string
    media: CapturedMedia[]
    fields: Record<string, unknown>
    outcome: string | null
    earlyUploading: boolean
    sessionLost: boolean
    goTo: (s: string) => Promise<void>
    next: () => void
    submit: () => Promise<void>
    reset: () => void
    prepareImagesForAi: () => Promise<string[]>
    parkAndSignIn: () => Promise<void>
  }

  async function mountFlow(media: CapturedMedia[]) {
    const { default: Flow } = await import('@/components/contribution/quick/QuickContributionFlow.vue')
    const w = mount(Flow, {
      attachTo: document.body,
      global: { stubs: { WhereStep: WhereStub, RouterLink: { template: '<a><slot /></a>' } } },
    })
    await flushPromises()
    const vm = w.vm as unknown as FlowApi
    vm.media = media
    Object.assign(vm.fields, {
      title: 'Mural',
      description: 'Pintura en la fachada',
      heritage_type: 3,
      heritage_category: 3,
      parish: 1,
    })
    await vm.goTo('what')
    await flushPromises()
    return { w, vm }
  }

  it('blocks navigation and "Enviar" while photos upload; a second call shares the upload', async () => {
    io.auto = false
    const { w, vm } = await mountFlow([photo('a'), photo('b')])
    const first = vm.prepareImagesForAi()
    const again = vm.prepareImagesForAi() // "Regenerar" while uploading
    await nextTick()
    expect(vm.earlyUploading).toBe(true)
    expect(w.find('[data-test="next"]').attributes('disabled')).toBeDefined()
    expect(w.find('[data-test="early-uploading"]').exists()).toBe(true)
    vm.next()
    await flushPromises()
    expect(vm.step).toBe('what')

    io.uploads[0]!.resolve('srv-a')
    await flushPromises()
    io.uploads[1]!.resolve('srv-b')
    expect(await first).toEqual(['srv-a', 'srv-b'])
    expect(await again).toEqual(['srv-a', 'srv-b'])
    expect(io.uploads).toHaveLength(2) // each photo uploaded once
    await flushPromises()
    expect(vm.earlyUploading).toBe(false)
    vm.next()
    await flushPromises()
    expect(vm.step).toBe('review')
    w.unmount()
  })

  it('the send reuses the early ids (no second upload) and keeps sent files', async () => {
    const { w, vm } = await mountFlow([photo('a'), photo('b')])
    await vm.prepareImagesForAi()
    expect(io.autoId).toBe(2)
    io.post.mockResolvedValue({ data: { id: 'c1' } })
    await vm.submit()
    await flushPromises()
    expect(io.autoId).toBe(2) // nothing uploaded again
    expect(io.post.mock.calls[0]![0].images).toEqual(['srv-1', 'srv-2'])
    expect(vm.outcome).toBe('sent')
    vm.reset()
    w.unmount()
    expect(io.remove).not.toHaveBeenCalled()
  })

  it('removing a photo deletes its early upload; so does a reset or leaving the page', async () => {
    const { w, vm } = await mountFlow([photo('a'), photo('b'), photo('c')])
    await vm.prepareImagesForAi()
    vm.media = vm.media.filter((m) => m.localId !== 'b')
    await flushPromises()
    expect(io.remove).toHaveBeenCalledWith('srv-2')

    vm.reset()
    await flushPromises()
    expect(io.remove.mock.calls.map((c) => c[0]).sort()).toEqual(['srv-1', 'srv-2', 'srv-3'])
    w.unmount()

    io.remove.mockClear()
    const again = await mountFlow([photo('x')])
    await again.vm.prepareImagesForAi()
    again.w.unmount()
    expect(io.remove).toHaveBeenCalledWith('srv-4')
  })

  it('a photo removed while uploading is deleted once its upload lands', async () => {
    io.auto = false
    const { w, vm } = await mountFlow([photo('a')])
    const pending = vm.prepareImagesForAi()
    await nextTick()
    vm.media = []
    await flushPromises()
    io.uploads[0]!.resolve('srv-late')
    await pending
    await flushPromises()
    expect(io.remove).toHaveBeenCalledWith('srv-late')
    w.unmount()
  })

  it('ids uploaded by a failed send are kept: the retry does not upload again', async () => {
    const { w, vm } = await mountFlow([photo('a')])
    io.post.mockRejectedValueOnce({ response: { status: 400, data: { title: ['Demasiado corto'] } } })
    await vm.submit()
    await flushPromises()
    expect(io.autoId).toBe(1)
    expect(vm.media[0]!.mediaId).toBe('srv-1')
    io.post.mockResolvedValueOnce({ data: {} })
    await vm.submit()
    await flushPromises()
    expect(io.autoId).toBe(1)
    expect(vm.outcome).toBe('sent')
    w.unmount()
  })

  it('a 401 from the photo AI offers to park the draft in the outbox before signing in', async () => {
    io.propose.mockImplementation(async () => {
      useAuthStore().expireSession() // what the API client does on a 401
      throw { response: { status: 401, data: {} } }
    })
    const { w, vm } = await mountFlow([photo('a')])
    expect(w.find('[data-test="photo-ai-notice"]').text()).toContain('servicio de IA externo')
    await w.find('[data-test="photo-ai"] button').trigger('click')
    await flushPromises()
    expect(vm.sessionLost).toBe(true)
    expect(io.push).not.toHaveBeenCalled() // no redirect that would lose the draft
    await w.find('[data-test="park-and-login"]').trigger('click')
    await flushPromises()
    expect(io.enqueue).toHaveBeenCalledTimes(1)
    const queued = io.enqueue.mock.calls[0]![0] as { status: string; ownerId: unknown; media: CapturedMedia[]; fields: { title: string } }
    expect(queued).toMatchObject({ status: 'needs_auth', ownerId: 7 })
    expect(queued.media[0]!.mediaId).toBe('srv-1') // the early upload travels with it
    expect(queued.fields.title).toBe('Mural')
    expect(io.push).toHaveBeenCalledWith({ path: '/login', query: { redirect: '/riobamba/contribute' } })
    w.unmount()
    expect(io.remove).not.toHaveBeenCalled() // the outbox owns that file now
  })
})

describe('WhatStep photo AI request lifecycle', () => {
  it('aborts the photo proposal when the step unmounts', async () => {
    let signal: AbortSignal | undefined
    io.propose.mockImplementation((_payload: unknown, _city: unknown, s: AbortSignal) => {
      signal = s
      return new Promise(() => undefined)
    })
    const { default: WhatStep } = await import('@/components/contribution/quick/WhatStep.vue')
    const w = mount(WhatStep, {
      props: {
        fields: { title: '', description: '', tags: [] } as never,
        types: [],
        categories: [],
        aiAvailable: true,
        media: [photo('a')],
        prepareImages: async () => ['m-1'],
      },
    })
    await w.find('[data-test="photo-ai"] button').trigger('click')
    await flushPromises()
    expect(signal?.aborted).toBe(false)
    w.unmount()
    expect(signal?.aborted).toBe(true)
  })
})
