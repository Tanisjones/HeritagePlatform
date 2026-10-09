import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import {
  buildContributionPayload,
  classifyLiveSubmitError,
  sendContributionEntry,
} from '@/services/contributionSender'
import { replayOutbox } from '@/services/contributionOutbox'
import { createMemoryOutboxDb } from '@/utils/outboxDb'
import type { OutboxEntry } from '@/types/contribution'

/**
 * Outbox duplicates: every draft carries a `client_uuid` from the moment it is
 * created/queued, kept across every retry, so the API can answer a repeat with
 * the contribution it already created (200) instead of filing a second one.
 */
const backing = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (key: string) => backing.get(key) ?? null,
  setItem: (key: string, value: string) => void backing.set(key, String(value)),
  removeItem: (key: string) => void backing.delete(key),
  clear: () => backing.clear(),
})

const entry = (over: Partial<OutboxEntry> = {}): OutboxEntry => ({
  id: 'e1',
  createdAt: 1,
  updatedAt: 0,
  ownerId: 7,
  citySlug: 'riobamba',
  fields: { title: 'Mural', description: 'd', heritage_type: 1, heritage_category: 2 },
  media: [],
  mediaIds: { images: [], audio: [], video: [], documents: [] },
  status: 'pending',
  attempts: 0,
  ...over,
})

describe('client_uuid on the contribution POST', () => {
  it('is sent in the body', () => {
    const payload = buildContributionPayload(entry({ clientUuid: 'uuid-1' }))
    expect(payload.client_uuid).toBe('uuid-1')
  })

  it('an entry from an older version gets one pinned before the first POST, reused on retry', async () => {
    const e = entry()
    const post = vi
      .fn()
      .mockRejectedValueOnce({ message: 'Network Error' }) // response lost
      .mockResolvedValueOnce({ status: 200, data: { id: 'c1' } }) // server: "already have it"
    const first = await sendContributionEntry(e, { upload: vi.fn(), post })
    expect(first.ok).toBe(false)
    const second = await sendContributionEntry(e, { upload: vi.fn(), post })
    expect(second.ok).toBe(true) // 200 (dedup) is success, like 201
    const [p1] = post.mock.calls[0] as [Record<string, unknown>]
    const [p2] = post.mock.calls[1] as [Record<string, unknown>]
    expect(typeof p1.client_uuid).toBe('string')
    expect(p1.client_uuid).toBe(p2.client_uuid)
  })

  it('the replay persists the key so a later session retries with the same one', async () => {
    const db = createMemoryOutboxDb()
    await db.put(entry())
    const post = vi.fn().mockRejectedValue({ message: 'Network Error' })
    const deps = {
      isOnline: () => true,
      currentOwnerId: () => 7,
      tokenUsable: () => true,
      send: (e: OutboxEntry) => sendContributionEntry(e, { upload: vi.fn(), post }),
    }
    await replayOutbox(db, deps)
    const stored = await db.get('e1')
    expect(stored?.clientUuid).toBeTruthy()
    await replayOutbox(db, deps)
    const uuids = post.mock.calls.map((c) => (c[0] as Record<string, unknown>).client_uuid)
    expect(new Set(uuids).size).toBe(1)
    expect(uuids[0]).toBe(stored?.clientUuid)
  })
})

describe('outbox store enqueue', () => {
  beforeEach(() => {
    backing.clear()
    setActivePinia(createPinia())
  })

  it('generates a client_uuid when the draft is queued, and keeps one already used live', async () => {
    const { useOutboxStore } = await import('@/stores/outbox')
    const outbox = useOutboxStore()
    const fresh = await outbox.enqueue({ fields: { title: 'A' }, citySlug: 'riobamba', ownerId: 7 })
    expect(fresh.clientUuid).toMatch(/^[0-9a-f-]{36}$/)
    const reused = await outbox.enqueue({ fields: { title: 'B' }, citySlug: 'riobamba', clientUuid: 'live-uuid', ownerId: 7 })
    expect(reused.clientUuid).toBe('live-uuid')
  })

  it('keeps the owner captured before the send even though a 401 already reset the auth store', async () => {
    const { useOutboxStore } = await import('@/stores/outbox')
    const outbox = useOutboxStore()
    // auth store: signed out (the 401 handler ran before the caller's catch)
    const queued = await outbox.enqueue({ fields: { title: 'A' }, citySlug: 'riobamba', ownerId: 7, status: 'needs_auth' })
    expect(queued.ownerId).toBe(7)
  })
})

describe('full-mode wizard failure classification', () => {
  it('a 401 is a session expiry, not "no connection"', () => {
    expect(classifyLiveSubmitError({ response: { status: 401 } })).toBe('session')
    expect(classifyLiveSubmitError({ message: 'Network Error' })).toBe('offline')
    expect(classifyLiveSubmitError({ code: 'ERR_CANCELED' })).toBe('other')
    expect(classifyLiveSubmitError({ response: { status: 400 } })).toBe('other')
  })
})
