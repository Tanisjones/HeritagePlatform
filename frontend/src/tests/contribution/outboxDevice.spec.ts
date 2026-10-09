import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import { createFakeIndexedDB } from './fakeIndexedDB'
import { createOutboxDb, type OutboxDb } from '@/utils/outboxDb'
import type { CapturedMedia, OutboxEntry } from '@/types/contribution'

// F4 review #4 (outbox entries without alt) and #8 (device cleanup after an
// account deletion; anonymous drafts never attributed to whoever signs in).
const backing = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (key: string) => backing.get(key) ?? null,
  setItem: (key: string, value: string) => void backing.set(key, String(value)),
  removeItem: (key: string) => void backing.delete(key),
  clear: () => backing.clear(),
})

const uploadFile = vi.fn(async () => 'srv-1')
vi.mock('@/composables/useFileUpload', async () => {
  const { ref } = await import('vue')
  return { useFileUpload: () => ({ uploading: ref(false), progress: ref(0), uploadFile, abort: vi.fn() }) }
})
const post = vi.fn(async () => ({ data: { id: 'c1' } }))
vi.mock('@/services/api', () => ({ default: { post: (...a: unknown[]) => post(...(a as [])) } }))
vi.mock('@/services/aiAssistants', () => ({ mediaService: { update: vi.fn(async () => ({})) } }))
const clearApiCache = vi.fn(async () => undefined)
vi.mock('@/utils/swCache', () => ({ clearApiCache: () => clearApiCache(), clearAllCaches: vi.fn() }))
vi.mock('vue-router', () => ({ useRoute: () => ({ fullPath: '/contribute' }) }))

import { useOutboxStore } from '@/stores/outbox'
import OutboxPanel from '@/components/contribution/quick/OutboxPanel.vue'

const image = (localId: string, altText?: string): CapturedMedia => ({
  localId, kind: 'image', source: 'camera', blob: new Blob(['x'], { type: 'image/jpeg' }),
  name: `${localId}.jpg`, mimeType: 'image/jpeg', size: 1, altText,
})

const raw = (id: string, ownerId: OutboxEntry['ownerId'], over: Partial<OutboxEntry> = {}): OutboxEntry => ({
  id, createdAt: 1, updatedAt: 0, ownerId, citySlug: 'riobamba', clientUuid: `u-${id}`,
  fields: { title: id }, media: [], mediaIds: { images: [], audio: [], video: [], documents: [] },
  status: 'needs_auth', attempts: 0, ...over,
})

function signIn(id: number) {
  // A token with no exp claim: usable client-side.
  backing.set('token', 'h.eyJ1c2VyX2lkIjoxfQ.s')
  backing.set('user', JSON.stringify({ id }))
}

describe('outbox store on a shared device', () => {
  let db: OutboxDb
  beforeEach(() => {
    backing.clear()
    uploadFile.mockClear()
    post.mockClear()
    clearApiCache.mockClear()
    const fake = createFakeIndexedDB()
    vi.stubGlobal('indexedDB', fake.factory)
    db = createOutboxDb(fake.factory)
    setActivePinia(createPinia())
  })

  it('never lists an anonymous draft as the signed-in user’s; it is offered for an explicit claim', async () => {
    await db.put(raw('anon', null))
    await db.put(raw('mine', 7))
    await db.put(raw('theirs', 9))
    signIn(7)
    const outbox = useOutboxStore()
    await outbox.refresh()
    expect(outbox.entries.map((e) => e.id)).toEqual(['mine'])
    expect(outbox.unclaimed.map((e) => e.id)).toEqual(['anon'])
    await outbox.claim('anon')
    expect((await db.get('anon'))?.ownerId).toBe(7)
  })

  it('signed out, only the anonymous drafts are listed', async () => {
    await db.put(raw('anon', null))
    await db.put(raw('mine', 7))
    const outbox = useOutboxStore()
    await outbox.refresh()
    expect(outbox.entries.map((e) => e.id)).toEqual(['anon'])
    expect(outbox.unclaimed).toEqual([])
  })

  it('account deletion wipes the user’s and anonymous drafts plus per-user offline caches, not other accounts’', async () => {
    await db.put(raw('anon', null))
    await db.put(raw('mine', 7))
    await db.put(raw('theirs', 9))
    backing.set('offlineRoutes', '{"r1":{}}')
    backing.set('hp_offline_area', '{}')
    backing.set('hp_xapi_queue', '[]')
    backing.set('hp_locale', 'ca')
    signIn(7)
    const outbox = useOutboxStore()
    await outbox.purgeOwner(7)
    expect((await db.getAll()).map((e) => e.id)).toEqual(['theirs'])
    expect(backing.has('offlineRoutes')).toBe(false)
    expect(backing.has('hp_offline_area')).toBe(false)
    expect(backing.has('hp_xapi_queue')).toBe(false)
    expect(backing.get('hp_locale')).toBe('ca') // a device preference, not personal data
    expect(clearApiCache).toHaveBeenCalled()
  })

  it('an entry queued without alt text is shown as needs_alt; writing it in the panel sends it with the alt', async () => {
    await db.put(raw('old', 7, { status: 'pending', media: [image('p1')] }))
    signIn(7)
    const outbox = useOutboxStore()
    await outbox.replay()
    expect(uploadFile).not.toHaveBeenCalled()
    expect((await db.get('old'))?.status).toBe('needs_alt')

    const wrapper = mount(OutboxPanel)
    await flushPromises()
    expect(wrapper.get('[data-testid="outbox-needs-alt"]').text()).toContain('texto alternativo')
    const form = wrapper.get('[data-testid="outbox-alt-form"]')
    // Too short → stays, error shown, nothing sent.
    await form.get('textarea').setValue('x')
    await form.trigger('submit')
    await flushPromises()
    expect(form.find('[data-testid="alt-text-error"]').exists()).toBe(true)
    expect(uploadFile).not.toHaveBeenCalled()
    await form.get('textarea').setValue('Portada tallada en piedra')
    await form.trigger('submit')
    await flushPromises()
    await flushPromises()
    await vi.waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    expect(uploadFile).toHaveBeenCalledWith(expect.any(File), 'image', { altText: 'Portada tallada en piedra' })
    await vi.waitFor(async () => expect(await db.get('old')).toBeUndefined())
  })
})
