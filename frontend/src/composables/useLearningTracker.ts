import { effectScope, reactive, readonly, watch } from 'vue'
import api, { ALL_CITIES, CITY_STORAGE_KEY } from '@/services/api'
import { participationService } from '@/services/research'
import { useAuthStore } from '@/stores/auth'
import { useCityStore } from '@/stores/city'
import i18n from '@/i18n'
import {
  ACCOUNT_HOMEPAGE,
  ACTIVITY_TYPES,
  CATALOGUE_ACTIVITY,
  EXTENSIONS,
  VERBS,
  activityId,
  type VerbKey,
} from '@/constants/xapiProfile'
import type { PublicStudy, XAPIStatement } from '@/types/research'

/**
 * Learning tracker — the SPA side of the research LRS (V3 Fase 1A).
 *
 * PRIVACY CONTRACT (tested in tests/research/learningTracker.spec.ts):
 *   • Nothing is recorded unless the user is signed in AND
 *     GET /research/participation/mine/ returned at least one study (an
 *     active, unrevoked consent). Otherwise track() is a no-op: no statement
 *     is built, nothing is queued, nothing leaves the browser.
 *   • A statement for a city that none of the consented studies covers is not
 *     recorded either (the server would discard it anyway).
 *   • The queue belongs to one user: it is dropped on logout, when the token
 *     disappears, and whenever the signed-in user differs from its owner.
 *   • The actor sent is a placeholder — the server swaps every actor for the
 *     per-study pseudonym before storage (lrs.py), and identity comes from the
 *     JWT, so no name/e-mail is put in the statement.
 *
 * Statements are queued in localStorage (capped) and flushed in batches of
 * ≤ 50 on an interval, when the browser comes back online and when the page
 * is hidden. navigator.sendBeacon cannot carry the Authorization header, so
 * the hidden-page flush uses fetch(..., { keepalive: true }) instead. Re-sending
 * a statement is harmless: the server derives the stored id from ours, so a
 * batch whose response was lost (page closed) is simply sent again later.
 *
 * Flushes deliberately use fetch without X-City (not the axios client): the
 * server narrows the target studies by X-City, so a statement recorded in one
 * city and flushed from a page of another would otherwise be discarded. The
 * city each statement belongs to travels in its own context extension.
 */

export const QUEUE_STORAGE_KEY = 'hp_xapi_queue'
export const MAX_QUEUE = 500
export const BATCH_SIZE = 50
export const FLUSH_INTERVAL_MS = 30_000
export const PARTICIPATION_TTL_MS = 10 * 60_000

export interface KeyValueStorage {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
  removeItem(key: string): void
}

export interface SendResult {
  ok: boolean
  /** HTTP status; 0 for a network failure. */
  status: number
}

export interface TrackerDeps {
  storage: () => KeyValueStorage | null
  getToken: () => string | null
  /** Stable id of the signed-in user (queue owner), or null. */
  getUserKey: () => string | null
  /** Concrete city slug of the browsing context, or null (all-cities / none). */
  getCitySlug: () => string | null
  getLocale: () => string
  fetchParticipation: () => Promise<PublicStudy[]>
  send: (statements: XAPIStatement[], token: string, opts: { keepalive: boolean }) => Promise<SendResult>
  now: () => Date
  uuid: () => string
}

export interface TrackObject {
  /** Full activity IRI. */
  id: string
  /** Activity type IRI. */
  type?: string
  /** Human-readable name (sent in the current UI language). */
  name?: string
}

export interface TrackOptions {
  /** City the activity belongs to (defaults to the browsing context). */
  city?: string | null
  /** Parent activity (e.g. the route of a stop). */
  parent?: string
  result?: Record<string, unknown>
  extensions?: Record<string, unknown>
}

interface StoredQueue {
  owner: string
  items: XAPIStatement[]
}

export type TrackerStatus = 'unknown' | 'inactive' | 'active'

export function createLearningTracker(deps: TrackerDeps) {
  const state = reactive({
    status: 'unknown' as TrackerStatus,
    studies: [] as PublicStudy[],
    queued: 0,
  })

  let checkedToken: string | null = null
  let checkedAt = 0
  let inflight: Promise<void> | null = null
  let flushing: Promise<void> | null = null
  let timer: ReturnType<typeof setInterval> | null = null
  let listenersInstalled = false

  // ── queue persistence (every access guarded: storage may be unavailable) ──

  function readQueue(owner: string | null): XAPIStatement[] {
    const storage = deps.storage()
    if (!storage) return []
    try {
      const raw = storage.getItem(QUEUE_STORAGE_KEY)
      if (!raw) return []
      const parsed = JSON.parse(raw) as StoredQueue
      if (!owner || parsed?.owner !== owner || !Array.isArray(parsed.items)) {
        // Someone else's (or a corrupt) queue: never send it under this user.
        storage.removeItem(QUEUE_STORAGE_KEY)
        return []
      }
      return parsed.items
    } catch {
      try {
        storage.removeItem(QUEUE_STORAGE_KEY)
      } catch {
        /* ignore */
      }
      return []
    }
  }

  function writeQueue(owner: string, items: XAPIStatement[]) {
    const storage = deps.storage()
    state.queued = items.length
    if (!storage) return
    try {
      if (!items.length) storage.removeItem(QUEUE_STORAGE_KEY)
      else storage.setItem(QUEUE_STORAGE_KEY, JSON.stringify({ owner, items } satisfies StoredQueue))
    } catch {
      // Quota exceeded / storage blocked: tracking is best effort.
    }
  }

  /** Drop every queued statement (logout, revoked consent, user switch). */
  function clearQueue() {
    state.queued = 0
    const storage = deps.storage()
    if (!storage) return
    try {
      storage.removeItem(QUEUE_STORAGE_KEY)
    } catch {
      /* ignore */
    }
  }

  // ── participation gate ──

  function resetParticipation() {
    state.status = 'unknown'
    state.studies = []
    checkedToken = null
    checkedAt = 0
  }

  /**
   * (Re)load the studies the user consented to. Cached per token for
   * PARTICIPATION_TTL_MS; `force` after consenting/revoking.
   */
  async function refreshParticipation(force = false): Promise<void> {
    const token = deps.getToken()
    if (!token) {
      resetParticipation()
      state.status = 'inactive'
      return
    }
    const fresh = checkedToken === token && deps.now().getTime() - checkedAt < PARTICIPATION_TTL_MS
    if (!force && fresh && state.status !== 'unknown') return
    if (inflight && !force) return inflight
    const run = (async () => {
      try {
        const studies = await deps.fetchParticipation()
        // The user may have signed out while the request was in flight.
        if (deps.getToken() !== token) return
        state.studies = Array.isArray(studies) ? studies.filter((s) => !!s?.my_consent) : []
        state.status = state.studies.length ? 'active' : 'inactive'
      } catch {
        // Unknown participation = no consent as far as we are concerned.
        state.studies = []
        state.status = 'inactive'
      } finally {
        checkedToken = token
        checkedAt = deps.now().getTime()
      }
      if (state.status !== 'active') clearQueue()
    })()
    inflight = run
    try {
      await run
    } finally {
      if (inflight === run) inflight = null
    }
  }

  function coversCity(city: string | null): boolean {
    if (!city) return true
    return state.studies.some((s) => Array.isArray(s.cities) && s.cities.includes(city))
  }

  // ── statements ──

  function buildStatement(verb: VerbKey, object: TrackObject, opts: TrackOptions, city: string | null): XAPIStatement {
    const locale = deps.getLocale() || 'es'
    const extensions: Record<string, unknown> = { ...(opts.extensions || {}) }
    if (city) extensions[EXTENSIONS.city] = city
    const statement: XAPIStatement = {
      id: deps.uuid(),
      // Placeholder: replaced server-side by the per-study pseudonym.
      actor: { objectType: 'Agent', account: { homePage: ACCOUNT_HOMEPAGE, name: 'platform-user' } },
      verb: { id: VERBS[verb], display: { en: verb } },
      object: {
        objectType: 'Activity',
        id: object.id,
        ...(object.type || object.name
          ? {
              definition: {
                ...(object.type ? { type: object.type } : {}),
                ...(object.name ? { name: { [locale]: object.name } } : {}),
              },
            }
          : {}),
      },
      timestamp: deps.now().toISOString(),
      context: {
        platform: 'Heritage Platform',
        language: locale,
        ...(opts.parent ? { contextActivities: { parent: [{ id: opts.parent, objectType: 'Activity' }] } } : {}),
        ...(Object.keys(extensions).length ? { extensions } : {}),
      },
    }
    if (opts.result) statement.result = opts.result
    return statement
  }

  /**
   * Record one learning event. Resolves true when queued, false when the
   * privacy gate refused it (not signed in / no consent / city not covered).
   */
  async function track(verb: VerbKey, object: TrackObject, opts: TrackOptions = {}): Promise<boolean> {
    try {
      if (!deps.getToken()) return false
      const owner = deps.getUserKey()
      if (!owner) return false
      const at = deps.now() // timestamp of the event, not of the gate check
      await refreshParticipation()
      if (state.status !== 'active' || !deps.getToken()) return false
      const city = opts.city !== undefined ? opts.city || null : deps.getCitySlug()
      if (!coversCity(city)) return false
      const statement = buildStatement(verb, object, opts, city)
      statement.timestamp = at.toISOString()
      const items = readQueue(owner)
      items.push(statement)
      // Cap: drop the oldest beyond MAX_QUEUE (offline for a long time).
      writeQueue(owner, items.length > MAX_QUEUE ? items.slice(items.length - MAX_QUEUE) : items)
      if (items.length >= BATCH_SIZE) void flush()
      return true
    } catch {
      return false
    }
  }

  /** Send queued statements in batches of ≤ BATCH_SIZE. */
  function flush(opts: { keepalive?: boolean } = {}): Promise<void> {
    if (flushing) return flushing
    const run = (async () => {
      const token = deps.getToken()
      const owner = deps.getUserKey()
      if (!token || !owner) {
        clearQueue()
        return
      }
      let items = readQueue(owner)
      if (!items.length) {
        state.queued = 0
        return
      }
      if (state.status === 'inactive') {
        // Consent gone (revoked here or elsewhere): nothing may leave.
        clearQueue()
        return
      }
      // A page being hidden may never see the response: send one batch.
      const maxBatches = opts.keepalive ? 1 : Math.ceil(items.length / BATCH_SIZE)
      for (let i = 0; i < maxBatches && items.length; i++) {
        const batch = items.slice(0, BATCH_SIZE)
        let result: SendResult
        try {
          result = await deps.send(batch, token, { keepalive: !!opts.keepalive })
        } catch {
          result = { ok: false, status: 0 }
        }
        if (result.status === 401) {
          // Signed out server-side: identity is gone, so is the queue.
          clearQueue()
          return
        }
        const permanent = result.status >= 400 && result.status < 500
        if (!result.ok && !permanent) return // network / 5xx: retry later
        // Sent, or rejected for good (malformed): drop this batch either way.
        const sent = new Set(batch.map((s) => s.id))
        items = readQueue(owner).filter((s) => !sent.has(s.id))
        writeQueue(owner, items)
      }
    })()
    flushing = run
    return run.finally(() => {
      if (flushing === run) flushing = null
    })
  }

  /** Auth changed: drop everything on logout, re-check consent on login. */
  function onAuthChange(token: string | null) {
    if (!token) {
      clearQueue()
      resetParticipation()
      state.status = 'inactive'
      return
    }
    resetParticipation()
    void refreshParticipation(true)
  }

  const onOnline = () => void flush()
  const onVisibility = () => {
    if (typeof document !== 'undefined' && document.visibilityState === 'hidden') {
      void flush({ keepalive: true })
    }
  }

  /** Install the interval and browser listeners (idempotent). */
  function start() {
    if (listenersInstalled) return
    listenersInstalled = true
    if (typeof window !== 'undefined') {
      window.addEventListener('online', onOnline)
      timer = setInterval(() => void flush(), FLUSH_INTERVAL_MS)
    }
    if (typeof document !== 'undefined') document.addEventListener('visibilitychange', onVisibility)
  }

  function stop() {
    if (!listenersInstalled) return
    listenersInstalled = false
    if (typeof window !== 'undefined') window.removeEventListener('online', onOnline)
    if (typeof document !== 'undefined') document.removeEventListener('visibilitychange', onVisibility)
    if (timer) clearInterval(timer)
    timer = null
  }

  return {
    state: readonly(state),
    track,
    flush,
    refreshParticipation,
    onAuthChange,
    clearQueue,
    start,
    stop,
  }
}

export type LearningTracker = ReturnType<typeof createLearningTracker>

// ── default wiring (module singleton) ──────────────────────────────────────

function safeLocalStorage(): KeyValueStorage | null {
  try {
    return typeof localStorage !== 'undefined' ? localStorage : null
  } catch {
    return null
  }
}

function randomUuid(): string {
  const c = (globalThis as { crypto?: Crypto }).crypto
  if (c && typeof c.randomUUID === 'function') return c.randomUUID()
  // Non-secure contexts (plain-http LAN dev) lack randomUUID: build a v4.
  const bytes = new Uint8Array(16)
  if (c && typeof c.getRandomValues === 'function') c.getRandomValues(bytes)
  else for (let i = 0; i < 16; i++) bytes[i] = Math.floor(Math.random() * 256)
  bytes[6] = (bytes[6]! & 0x0f) | 0x40
  bytes[8] = (bytes[8]! & 0x3f) | 0x80
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}

async function sendWithFetch(statements: XAPIStatement[], token: string, opts: { keepalive: boolean }): Promise<SendResult> {
  if (typeof fetch !== 'function') return { ok: false, status: 0 }
  const base = String(api.defaults.baseURL || '').replace(/\/+$/, '')
  const res = await fetch(`${base}/xapi/statements`, {
    method: 'POST',
    keepalive: opts.keepalive,
    credentials: 'omit',
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
      // No X-Experience-API-Version: the server does not require it and it is
      // not in CORS_ALLOW_HEADERS, so cross-origin dev (:5173 → :8000) would
      // fail the preflight.
    },
    body: JSON.stringify(statements),
  })
  return { ok: res.ok, status: res.status }
}

function readUserKey(): string | null {
  try {
    const store = useAuthStore()
    const id = store.user?.id
    if (id !== undefined && id !== null && store.token) return String(id)
  } catch {
    /* no active pinia (tests / early boot): fall back to storage */
  }
  try {
    const raw = safeLocalStorage()?.getItem('user')
    const id = raw ? (JSON.parse(raw) as { id?: unknown })?.id : undefined
    return id !== undefined && id !== null ? String(id) : null
  } catch {
    return null
  }
}

function readCitySlug(): string | null {
  let slug: string | null = null
  try {
    slug = useCityStore().activeCitySlug
  } catch {
    try {
      slug = safeLocalStorage()?.getItem(CITY_STORAGE_KEY) ?? null
    } catch {
      slug = null
    }
  }
  return slug && slug !== ALL_CITIES ? slug : null
}

let singleton: LearningTracker | null = null

/**
 * The app-wide tracker. Lazily created on first use; it then follows the auth
 * store (logout drops the queue, login re-checks consent) and flushes on its
 * own schedule.
 */
export function useLearningTracker(): LearningTracker {
  if (singleton) return singleton
  const tracker = createLearningTracker({
    storage: safeLocalStorage,
    // Same source of truth as the axios interceptor (it clears it on 401).
    getToken: () => {
      try {
        return safeLocalStorage()?.getItem('token') ?? null
      } catch {
        return null
      }
    },
    getUserKey: readUserKey,
    getCitySlug: readCitySlug,
    getLocale: () => String((i18n.global.locale as unknown as { value?: string })?.value ?? i18n.global.locale ?? 'es'),
    fetchParticipation: () => participationService.mine(),
    send: sendWithFetch,
    now: () => new Date(),
    uuid: randomUuid,
  })
  singleton = tracker
  try {
    const auth = useAuthStore()
    // Detached scope: the first caller may be a component's setup, and the
    // watcher must outlive that component.
    effectScope(true).run(() => {
      watch(
        () => auth.token,
        (token, previous) => {
          if (token !== previous) tracker.onAuthChange(token)
        },
      )
    })
  } catch {
    /* no active pinia: the token/owner checks on every call still apply */
  }
  tracker.start()
  return tracker
}

// ── convenience helpers for the instrumented views/stores ──────────────────

/** Never throws, never blocks the caller. */
function fire(promise: Promise<unknown>) {
  promise.catch(() => undefined)
}

export function trackHeritageItemViewed(item: { id: string | number; title?: string; city?: { slug?: string } | null }) {
  fire(
    useLearningTracker().track(
      'experienced',
      { id: activityId('heritage-item', item.id), type: ACTIVITY_TYPES['heritage-item'], name: item.title },
      item.city?.slug ? { city: item.city.slug } : {},
    ),
  )
}

export function trackRouteStopArrived(routeId: string, stopId: string, opts: { name?: string; city?: string | null } = {}) {
  fire(
    useLearningTracker().track(
      'arrived',
      { id: activityId('route-stop', stopId), type: ACTIVITY_TYPES['route-stop'], name: opts.name },
      { parent: activityId('route', routeId), ...(opts.city ? { city: opts.city } : {}) },
    ),
  )
}

export function trackRouteCompleted(routeId: string, opts: { name?: string; city?: string | null } = {}) {
  fire(
    useLearningTracker().track(
      'completed',
      { id: activityId('route', routeId), type: ACTIVITY_TYPES.route, name: opts.name },
      { result: { completion: true }, ...(opts.city ? { city: opts.city } : {}) },
    ),
  )
}

export function trackCatalogueSearch(query: string) {
  const q = query.trim()
  if (!q) return
  fire(useLearningTracker().track('searched', { id: CATALOGUE_ACTIVITY }, { result: { response: q.slice(0, 200) } }))
}

export function trackEvidenceSubmitted(campaign: { id: string; title?: string; city?: string; study?: string }) {
  fire(
    useLearningTracker().track(
      'submitted',
      { id: activityId('campaign', campaign.id), type: ACTIVITY_TYPES.campaign, name: campaign.title },
      {
        ...(campaign.city ? { city: campaign.city } : {}),
        ...(campaign.study ? { extensions: { [EXTENSIONS.study]: campaign.study } } : {}),
      },
    ),
  )
}
