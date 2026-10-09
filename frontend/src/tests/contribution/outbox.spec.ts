import { describe, it, expect, vi, beforeEach } from 'vitest'
import { createFakeIndexedDB, type FakeIDB } from './fakeIndexedDB'
import { createMemoryOutboxDb, createOutboxDb, OUTBOX_DB_NAME, OUTBOX_STORE, type OutboxDb } from '@/utils/outboxDb'
import { replayOutbox, ownedBy, claimable, STALE_SENDING_MS, type ReplayDeps } from '@/services/contributionOutbox'
import {
  buildContributionPayload,
  classifySendError,
  isTokenUsable,
  sendContributionEntry,
  type SendResult,
} from '@/services/contributionSender'
import type { CapturedMedia, OutboxEntry } from '@/types/contribution'

const media = (localId: string, kind: CapturedMedia['kind'] = 'image', mediaId?: string): CapturedMedia => ({
  localId,
  kind,
  source: kind === 'audio' ? 'recording' : 'camera',
  blob: new Blob([`bytes-${localId}`], { type: kind === 'audio' ? 'audio/webm' : 'image/jpeg' }),
  name: `${localId}.${kind === 'audio' ? 'webm' : 'jpg'}`,
  mimeType: kind === 'audio' ? 'audio/webm' : 'image/jpeg',
  size: 10,
  mediaId,
  ...(kind === 'image' ? { altText: `Foto ${localId} de la fachada` } : {}),
})

const entry = (id: string, over: Partial<OutboxEntry> = {}): OutboxEntry => ({
  id,
  createdAt: Number(id.replace(/\D/g, '')) || 1,
  updatedAt: 0,
  ownerId: 7,
  citySlug: 'riobamba',
  fields: { title: `Item ${id}`, description: 'd', heritage_type: 1, heritage_category: 2, tags: [] },
  media: [],
  mediaIds: { images: [], audio: [], video: [], documents: [] },
  status: 'pending',
  attempts: 0,
  ...over,
})

const httpError = (status: number, data?: unknown) => ({ response: { status, data } })

describe('outboxDb (IndexedDB wrapper over a fake IndexedDB)', () => {
  let fake: FakeIDB
  let db: OutboxDb
  beforeEach(() => {
    fake = createFakeIndexedDB()
    db = createOutboxDb(fake.factory)
  })

  it('creates the store on first open and round-trips entries with their Blobs', async () => {
    expect(db.persistent).toBe(true)
    const e = entry('e2', { media: [media('m1'), media('m2', 'audio')] })
    await db.put(e)
    await db.put(entry('e1'))

    const all = await db.getAll()
    expect(all.map((x) => x.id)).toEqual(['e1', 'e2']) // oldest first
    const back = await db.get('e2')
    expect(back?.media).toHaveLength(2)
    expect(back?.media[0]!.blob).toBeInstanceOf(Blob)
    expect(await back!.media[1]!.blob.text()).toBe('bytes-m2')
  })

  it('stores a copy: later mutations of the object do not leak into the db', async () => {
    const e = entry('e1')
    await db.put(e)
    e.status = 'failed'
    expect((await db.get('e1'))?.status).toBe('pending')
  })

  it('deletes', async () => {
    await db.put(entry('e1'))
    await db.delete('e1')
    expect(await db.getAll()).toEqual([])
    expect(fake.dump(OUTBOX_DB_NAME, OUTBOX_STORE)).toEqual([])
  })

  it('surfaces write failures (e.g. quota) as rejections', async () => {
    fake.failNextWrites(1)
    await expect(db.put(entry('e1'))).rejects.toThrow(/Quota/)
  })

  it('degrades to a non-persistent memory store without IndexedDB', async () => {
    const mem = createOutboxDb(undefined)
    expect(mem.persistent).toBe(false)
    await mem.put(entry('e1'))
    expect((await mem.getAll()).length).toBe(1)
  })
})

describe('sendContributionEntry', () => {
  it('uploads only what has no media id yet, then posts every id to ?city=', async () => {
    const e = entry('e1', {
      media: [media('a', 'image', 'already-up'), media('b', 'image'), media('c', 'audio')],
      mediaIds: { images: [], audio: [], video: [], documents: ['doc-1'] },
    })
    const upload = vi.fn(async (file: File, _kind: string) => `srv-${file.name}`)
    const post = vi.fn(async () => ({ data: { id: 'item-1' } }))
    const persist = vi.fn(async () => {})

    const res = await sendContributionEntry(e, { upload, post, persist })

    expect(res.ok).toBe(true)
    expect(upload).toHaveBeenCalledTimes(2)
    expect(upload.mock.calls.map((c) => c[1])).toEqual(['image', 'audio'])
    expect(persist).toHaveBeenCalledTimes(2) // progress saved after each file
    const [payload, city] = post.mock.calls[0] as unknown as [Record<string, unknown>, string]
    expect(city).toBe('riobamba')
    expect(payload.images).toEqual(['already-up', 'srv-b.jpg'])
    expect(payload.audio).toEqual(['srv-c.webm'])
    expect(payload.documents).toEqual(['doc-1'])
    expect(payload).not.toHaveProperty('tags') // empty list dropped
  })

  it('keeps the ids uploaded before a network drop so the retry skips them', async () => {
    const e = entry('e1', { media: [media('a'), media('b')] })
    const upload = vi
      .fn()
      .mockResolvedValueOnce('srv-a')
      .mockRejectedValueOnce({ message: 'Network error' })
    const res = await sendContributionEntry(e, { upload, post: vi.fn() })
    expect(res).toMatchObject({ ok: false, reason: 'network' })
    expect(e.media.map((m) => m.mediaId)).toEqual(['srv-a', undefined])
  })

  it('reports API validation messages', async () => {
    const res = await sendContributionEntry(entry('e1'), {
      upload: vi.fn(),
      post: vi.fn().mockRejectedValue(httpError(400, { title: ['Este campo es obligatorio.'] })),
    })
    expect(res).toMatchObject({ ok: false, reason: 'invalid', message: 'title: Este campo es obligatorio.' })
  })

  it('classifies failures', () => {
    expect(classifySendError({ message: 'Network Error' })).toBe('network')
    expect(classifySendError({ code: 'ERR_CANCELED' })).toBe('network')
    expect(classifySendError(httpError(401))).toBe('auth')
    expect(classifySendError(httpError(400))).toBe('invalid')
    expect(classifySendError(httpError(413))).toBe('invalid')
    expect(classifySendError(httpError(500))).toBe('server')
    expect(classifySendError(httpError(429))).toBe('server')
  })

  it('builds the payload with the entry fields', () => {
    const payload = buildContributionPayload(
      entry('e1', { fields: { title: 'T', tags: ['a'], suggested_category: '  ' }, media: [media('x', 'video', 'v1')] }),
    )
    expect(payload).toMatchObject({ title: 'T', tags: ['a'], video: ['v1'], images: [] })
    expect(payload).not.toHaveProperty('suggested_category')
  })
})

describe('isTokenUsable (JWT expiry before replay)', () => {
  const jwt = (payload: object) =>
    `h.${btoa(JSON.stringify(payload)).replace(/=+$/, '').replace(/\+/g, '-').replace(/\//g, '_')}.s`
  const now = 1_700_000_000_000

  it('rejects a missing or expired token', () => {
    expect(isTokenUsable(null, now)).toBe(false)
    expect(isTokenUsable(jwt({ exp: now / 1000 - 60 }), now)).toBe(false)
    // Within the skew window counts as expired.
    expect(isTokenUsable(jwt({ exp: now / 1000 + 10 }), now)).toBe(false)
  })

  it('accepts a live token, and lets the server judge undecodable ones', () => {
    expect(isTokenUsable(jwt({ exp: now / 1000 + 600 }), now)).toBe(true)
    expect(isTokenUsable('not-a-jwt', now)).toBe(true)
    expect(isTokenUsable(jwt({ sub: 1 }), now)).toBe(true)
  })
})

describe('replayOutbox', () => {
  let db: OutboxDb
  let deps: ReplayDeps
  let send: ReturnType<typeof vi.fn>
  beforeEach(() => {
    db = createOutboxDb(createFakeIndexedDB().factory)
    send = vi.fn(async (): Promise<SendResult> => ({ ok: true, data: {} }))
    deps = {
      send: send as unknown as ReplayDeps['send'],
      isOnline: () => true,
      currentOwnerId: () => 7,
      tokenUsable: () => true,
      now: () => 1_000_000,
    }
  })

  it('sends every pending entry in order and deletes it on success', async () => {
    await db.put(entry('e2'))
    await db.put(entry('e1'))
    const report = await replayOutbox(db, deps)
    expect(report).toEqual({ sent: 2, failed: 0, stopped: null })
    expect(send.mock.calls.map((c) => (c[0] as OutboxEntry).id)).toEqual(['e1', 'e2'])
    expect(await db.getAll()).toEqual([])
  })

  it('does nothing offline', async () => {
    await db.put(entry('e1'))
    deps.isOnline = () => false
    expect(await replayOutbox(db, deps)).toMatchObject({ sent: 0, stopped: 'offline' })
    expect(send).not.toHaveBeenCalled()
  })

  it('stops at the first network failure and keeps the rest pending', async () => {
    await db.put(entry('e1'))
    await db.put(entry('e2'))
    send.mockResolvedValueOnce({ ok: false, reason: 'network', error: {} })
    const report = await replayOutbox(db, deps)
    expect(report.stopped).toBe('offline')
    expect(send).toHaveBeenCalledTimes(1)
    const left = await db.getAll()
    expect(left.map((e) => [e.id, e.status, e.attempts])).toEqual([
      ['e1', 'pending', 1],
      ['e2', 'pending', 0],
    ])
  })

  it('parks entries as needs_auth without sending when the token has expired', async () => {
    await db.put(entry('e1'))
    deps.tokenUsable = () => false
    const report = await replayOutbox(db, deps)
    expect(report.stopped).toBe('auth')
    expect(send).not.toHaveBeenCalled()
    expect((await db.get('e1'))?.status).toBe('needs_auth')

    // After signing in again, the parked entry goes out.
    deps.tokenUsable = () => true
    expect((await replayOutbox(db, deps)).sent).toBe(1)
    expect(await db.getAll()).toEqual([])
  })

  it('marks needs_auth when the server answers 401', async () => {
    await db.put(entry('e1'))
    send.mockResolvedValueOnce({ ok: false, reason: 'auth', error: {} })
    expect((await replayOutbox(db, deps)).stopped).toBe('auth')
    expect((await db.get('e1'))?.status).toBe('needs_auth')
  })

  it('flags API-rejected entries as failed, keeps going, and skips them next time', async () => {
    await db.put(entry('e1'))
    await db.put(entry('e2'))
    send.mockResolvedValueOnce({ ok: false, reason: 'invalid', message: 'title: requerido', error: {} })
    const report = await replayOutbox(db, deps)
    expect(report).toEqual({ sent: 1, failed: 1, stopped: null })
    expect(await db.get('e1')).toMatchObject({ status: 'failed', lastError: 'title: requerido' })

    send.mockClear()
    await replayOutbox(db, deps)
    expect(send).not.toHaveBeenCalled()
    // ...unless the user explicitly retries.
    await replayOutbox(db, deps, { includeFailed: true })
    expect(send).toHaveBeenCalledTimes(1)
  })

  it("never replays another user's entries", async () => {
    await db.put(entry('e1', { ownerId: 99 }))
    await db.put(entry('e2', { ownerId: 7 }))
    await replayOutbox(db, deps)
    expect(send.mock.calls.map((c) => (c[0] as OutboxEntry).id)).toEqual(['e2'])
    expect((await db.getAll()).map((e) => e.id)).toEqual(['e1'])

    deps.currentOwnerId = () => null // signed out: nothing at all
    send.mockClear()
    await replayOutbox(db, deps)
    expect(send).not.toHaveBeenCalled()
  })

  it('skips an entry another tab is sending, but recovers it once stale', async () => {
    await db.put(entry('e1', { status: 'sending', updatedAt: 1_000_000 - 1000 }))
    await replayOutbox(db, deps)
    expect(send).not.toHaveBeenCalled()

    deps.now = () => 1_000_000 + STALE_SENDING_MS
    await replayOutbox(db, deps)
    expect(send).toHaveBeenCalledTimes(1)
  })

  it('persists media ids uploaded before a failure (end-to-end with the sender)', async () => {
    await db.put(entry('e1', { media: [media('a'), media('b')] }))
    const upload = vi.fn().mockResolvedValueOnce('srv-a').mockRejectedValueOnce({ message: 'Network error' })
    deps.send = (e) => sendContributionEntry(e, { upload, post: vi.fn(), persist: (x) => db.put(x) })

    await replayOutbox(db, deps)
    const stored = await db.get('e1')
    expect(stored?.status).toBe('pending')
    expect(stored?.media.map((m) => m.mediaId)).toEqual(['srv-a', undefined])

    // Next replay uploads only "b", then posts both ids.
    const post = vi.fn(async () => ({ data: {} }))
    const upload2 = vi.fn(async () => 'srv-b')
    deps.send = (e) => sendContributionEntry(e, { upload: upload2, post, persist: (x) => db.put(x) })
    expect((await replayOutbox(db, deps)).sent).toBe(1)
    expect(upload2).toHaveBeenCalledTimes(1)
    expect((post.mock.calls[0] as unknown as [Record<string, unknown>])[0].images).toEqual(['srv-a', 'srv-b'])
  })

  it('never attributes an owner-less (anonymous) draft to whoever signs in — F4 review #8', () => {
    expect(ownedBy(entry('e', { ownerId: null }), 3)).toBe(false)
    expect(claimable(entry('e', { ownerId: null }), 3)).toBe(true)
    expect(ownedBy(entry('e', { ownerId: null }), null)).toBe(true) // the signed-out view lists it
    expect(ownedBy(entry('e', { ownerId: '3' }), 3)).toBe(true)
    expect(ownedBy(entry('e', { ownerId: 4 }), 3)).toBe(false)
    expect(claimable(entry('e', { ownerId: 4 }), 3)).toBe(false)
  })

  it('does not replay anonymous drafts under the signed-in account', async () => {
    await db.put(entry('e1', { ownerId: null }))
    await replayOutbox(db, deps)
    expect(send).not.toHaveBeenCalled()
  })

  it('marks entries queued without alt text as needs_alt and never uploads them — F4 review #4', async () => {
    const noAlt = { ...media('a'), altText: undefined }
    await db.put(entry('e1', { media: [noAlt] }))
    await db.put(entry('e2'))
    const upload = vi.fn(async () => 'srv')
    const post = vi.fn(async () => ({ data: {} }))
    deps.send = (e) => sendContributionEntry(e, { upload, post })
    const report = await replayOutbox(db, deps)
    expect(report).toMatchObject({ sent: 1, failed: 1 })
    expect(upload).not.toHaveBeenCalled()
    const stored = await db.get('e1')
    expect(stored?.status).toBe('needs_alt')
    expect(stored?.lastError).toBe('needs_alt')
    // Even a manual "Enviar ahora" (includeFailed) does not upload it.
    await replayOutbox(db, deps, { includeFailed: true })
    expect(upload).not.toHaveBeenCalled()
  })

  it('a 400 {alt_text} from the API also parks the entry as needs_alt', async () => {
    await db.put(entry('e1', { media: [media('a')] }))
    deps.send = (e) => sendContributionEntry(e, {
      upload: vi.fn().mockRejectedValue(httpError(400, { alt_text: ['Las imágenes necesitan texto alternativo.'] })),
      post: vi.fn(),
    })
    await replayOutbox(db, deps)
    expect((await db.get('e1'))?.status).toBe('needs_alt')
  })

  it('works the same on the memory fallback store', async () => {
    const mem = createMemoryOutboxDb()
    await mem.put(entry('e1'))
    expect((await replayOutbox(mem, deps)).sent).toBe(1)
  })
})
