import { computed, getCurrentScope, onScopeDispose, ref, watch, type Ref } from 'vue'
import { routeService } from '@/services/api'
import { trackRouteStopArrived } from '@/composables/useLearningTracker'
import type { LngLat } from '@/utils/geo'
import {
  bearingDegrees,
  compassPoint,
  distanceMeters,
  isArrival,
  isLowBattery,
  nextPendingStop,
  orderedStops,
  stopLngLat,
  walkGeolocationOptions,
  walkingMinutes,
  type BatteryInfo,
} from '@/utils/walk'
import type { HeritageRoute, RouteStop, UserRouteProgress } from '@/types/heritage'
import { WALK_STORAGE_PREFIX, walkStorageKey } from '@/utils/walkStorage'

/**
 * "Modo paseo" (V3 Fase 3, F4): walking a route on a phone.
 *
 *   - Follows the position with watchPosition (battery-aware options, paused
 *     while the page is hidden) and computes distance, direction and minutes
 *     on foot to the next stop.
 *   - Auto-arrival within ARRIVAL_RADIUS_M of the next stop on a usable fix;
 *     "He llegado" (manual) and "Saltar" are always available.
 *   - Each arrival emits the tracker's `arrived` statement ONCE per stop
 *     (consenting study participants only — the tracker is a no-op
 *     otherwise); a skip emits nothing.
 *   - Progress is local first (sessionStorage per user AND route, so a
 *     reload or a dead zone doesn't lose it; utils/walkStorage.ts) and synced
 *     to the server's route progress when the walker has started the route.
 *     Arrivals/skips made before that (route not started yet, offline at
 *     start) and failed syncs are queued; when the connection comes back the
 *     route is started first (`ensureStarted`), then the queue is flushed.
 *     A queue belongs to its user: a sign-out / user switch never sends it
 *     with another user's token.
 */

export type GeoStatus = 'idle' | 'locating' | 'tracking' | 'denied' | 'unavailable' | 'unsupported'
export type StopOutcome = 'arrived' | 'skipped'

interface GeoLike {
  watchPosition: (ok: PositionCallback, fail: PositionErrorCallback, options?: PositionOptions) => number
  clearWatch: (id: number) => void
}

export interface WalkDeps {
  geolocation: GeoLike | null
  getBattery: (() => Promise<BatteryInfo>) | null
  storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'> | null
  trackArrived: typeof trackRouteStopArrived
  /** Server sync (only called when `canSync`). */
  checkIn: (routeId: string, stopId: string, coords?: { latitude: number; longitude: number }) => Promise<UserRouteProgress | null>
  skip: (routeId: string, stopId: string) => Promise<UserRouteProgress | null>
  doc: (Pick<Document, 'addEventListener' | 'removeEventListener'> & { readonly visibilityState: DocumentVisibilityState }) | null
  win: Pick<Window, 'addEventListener' | 'removeEventListener'> | null
}

export { WALK_STORAGE_PREFIX }

interface Persisted {
  v: 1
  done: Record<string, StopOutcome>
  emitted: string[]
  pending: Array<{ stopId: string; kind: StopOutcome }>
}

function defaultDeps(): WalkDeps {
  const nav = typeof navigator !== 'undefined' ? navigator : null
  let storage: WalkDeps['storage'] = null
  try {
    storage = typeof sessionStorage !== 'undefined' ? sessionStorage : null
  } catch {
    storage = null
  }
  const battery = nav && 'getBattery' in nav
    ? () => (nav as unknown as { getBattery: () => Promise<BatteryInfo> }).getBattery()
    : null
  return {
    geolocation: nav?.geolocation ?? null,
    getBattery: battery,
    storage,
    trackArrived: trackRouteStopArrived,
    checkIn: async (routeId, stopId, coords) =>
      (await routeService.checkIn(routeId, { stop_id: stopId, ...(coords ?? {}) })).data as UserRouteProgress,
    skip: async (routeId, stopId) => (await routeService.skipStop(routeId, { stop_id: stopId })).data as UserRouteProgress,
    doc: typeof document !== 'undefined' ? document : null,
    win: typeof window !== 'undefined' ? window : null,
  }
}

/** A network failure (no HTTP answer) is worth retrying; a 4xx is not. */
function isNetworkError(err: unknown): boolean {
  return !(err as { response?: unknown } | null)?.response
}

export function useWalkMode(
  route: Ref<HeritageRoute | null>,
  options: {
    canSync: Ref<boolean>
    /** Who is walking (user id), null when signed out: scopes the local progress. */
    userKey?: Ref<string | null>
    /** Start the route on the server when it isn't yet (called before a flush). */
    ensureStarted?: () => Promise<unknown>
    onProgress?: (progress: UserRouteProgress) => void
    /** Every arrival, in order (several can happen in one position update). */
    onArrived?: (stop: RouteStop) => void
  },
  overrides: Partial<WalkDeps> = {},
) {
  const deps: WalkDeps = { ...defaultDeps(), ...overrides }

  const position = ref<LngLat | null>(null)
  const accuracy = ref<number | null>(null)
  const geoStatus = ref<GeoStatus>(deps.geolocation ? 'idle' : 'unsupported')
  const lowBattery = ref(false)
  const done = ref<Record<string, StopOutcome>>({})
  /** The stop just reached (the view opens its sheet). */
  const lastArrived = ref<RouteStop | null>(null)
  const emitted = new Set<string>()
  let pending: Persisted['pending'] = []
  let watchId: number | null = null
  let active = false
  let loadedFor: string | null = null
  const owner = () => options.userKey?.value ?? null

  const stops = computed(() => orderedStops(route.value?.stops))
  const nextStop = computed(() => nextPendingStop(stops.value, done.value))
  const total = computed(() => stops.value.length)
  const completedCount = computed(() => stops.value.filter((s) => done.value[s.id]).length)
  const finished = computed(() => total.value > 0 && !nextStop.value)

  const distance = computed(() => distanceMeters(position.value, stopLngLat(nextStop.value)))
  const bearing = computed(() => {
    const target = stopLngLat(nextStop.value)
    return position.value && target ? bearingDegrees(position.value, target) : null
  })
  const direction = computed(() => (bearing.value === null ? null : compassPoint(bearing.value)))
  const minutes = computed(() => walkingMinutes(distance.value))

  const storageKey = (id: string) => walkStorageKey(owner(), id)

  function persist() {
    const id = route.value?.id
    if (!id || !deps.storage) return
    try {
      deps.storage.setItem(
        storageKey(id),
        JSON.stringify({ v: 1, done: done.value, emitted: [...emitted], pending } satisfies Persisted),
      )
    } catch {
      /* private mode: progress lives in memory only */
    }
  }

  /** Restore this user's local walk (once per user + route). */
  function restoreLocal(r: HeritageRoute | null) {
    if (!r) return
    const key = storageKey(r.id)
    if (loadedFor === key) return
    loadedFor = key
    done.value = {}
    emitted.clear()
    pending = []
    lastArrived.value = null
    try {
      const raw = deps.storage?.getItem(storageKey(r.id))
      const data = raw ? (JSON.parse(raw) as Persisted) : null
      if (data?.v === 1) {
        done.value = { ...(data.done ?? {}) }
        for (const id of data.emitted ?? []) emitted.add(id)
        pending = Array.isArray(data.pending) ? data.pending : []
      }
    } catch {
      /* corrupt: start fresh */
    }
  }

  /** Fold in what the server already knows (visits recorded elsewhere). */
  function foldServer(r: HeritageRoute | null) {
    const progress = r?.user_progress
    if (progress && !progress.completed_at) {
      // Check-ins made elsewhere were already recorded (by the store).
      for (const s of progress.visited_stops ?? []) {
        if (!done.value[s.id]) done.value[s.id] = 'arrived'
        emitted.add(s.id)
      }
    }
  }

  watch(
    route,
    (r) => {
      restoreLocal(r)
      foldServer(r)
    },
    { immediate: true },
  )
  // Another user (or none) now: their own walk, never the previous one's
  // queue. The route's server progress is the previous user's until the view
  // refetches it, so it is not folded in here.
  if (options.userKey) {
    watch(options.userKey, () => restoreLocal(route.value), { flush: 'sync' })
  }

  // ── geolocation ──────────────────────────────────────────────────────────
  async function startWatch() {
    if (!deps.geolocation || watchId !== null) return
    let battery: BatteryInfo | null = null
    try {
      battery = deps.getBattery ? await deps.getBattery() : null
    } catch {
      battery = null
    }
    if (!active || watchId !== null) return
    lowBattery.value = isLowBattery(battery)
    if (geoStatus.value !== 'tracking') geoStatus.value = 'locating'
    watchId = deps.geolocation.watchPosition(
      (pos) => {
        position.value = [pos.coords.longitude, pos.coords.latitude]
        accuracy.value = Number.isFinite(pos.coords.accuracy) ? pos.coords.accuracy : null
        geoStatus.value = 'tracking'
      },
      (err) => {
        if (err.code === 1) {
          geoStatus.value = 'denied'
          stopWatch()
        } else if (err.code === 2) {
          geoStatus.value = 'unavailable'
        }
        // 3 (timeout): keep waiting for the next fix.
      },
      walkGeolocationOptions(battery),
    )
  }

  function stopWatch() {
    if (watchId !== null && deps.geolocation) deps.geolocation.clearWatch(watchId)
    watchId = null
  }

  function onVisibility() {
    if (!active || !deps.doc) return
    if (deps.doc.visibilityState === 'visible') void startWatch()
    else stopWatch() // no GPS in the background
  }

  function onOnline() {
    void resume()
  }

  /** Back online / just started: start the route if needed, then flush the queue. */
  async function resume() {
    if (!pending.length) return
    if (!options.canSync.value && options.ensureStarted) {
      const who = owner()
      try {
        await options.ensureStarted()
      } catch {
        return // still offline / not allowed: the queue waits
      }
      if (owner() !== who) return
    }
    await flushPending()
  }

  async function start() {
    if (active) return
    active = true
    deps.doc?.addEventListener('visibilitychange', onVisibility)
    deps.win?.addEventListener('online', onOnline)
    if (!deps.geolocation) {
      geoStatus.value = 'unsupported'
      return
    }
    await startWatch()
    void resume()
  }

  /** "Reintentar" after a denial (the user may have changed the permission). */
  async function retryLocation() {
    if (!active || !deps.geolocation) return
    stopWatch()
    geoStatus.value = 'locating'
    await startWatch()
  }

  function stop() {
    active = false
    stopWatch()
    deps.doc?.removeEventListener('visibilitychange', onVisibility)
    deps.win?.removeEventListener('online', onOnline)
  }

  // ── progress ─────────────────────────────────────────────────────────────
  function enqueue(stopId: string, kind: StopOutcome) {
    if (pending.some((p) => p.stopId === stopId)) return
    pending.push({ stopId, kind })
    persist()
  }

  async function sync(stopId: string, kind: StopOutcome) {
    const r = route.value
    if (!r) return
    // Not started on the server yet (or signed out): keep it for later.
    if (!options.canSync.value) {
      enqueue(stopId, kind)
      return
    }
    const who = owner()
    try {
      const coords = kind === 'arrived' && position.value
        ? { latitude: position.value[1], longitude: position.value[0] }
        : undefined
      const progress = kind === 'arrived' ? await deps.checkIn(r.id, stopId, coords) : await deps.skip(r.id, stopId)
      if (owner() !== who) return
      if (progress) options.onProgress?.(progress)
    } catch (err) {
      // The user changed meanwhile: this entry belonged to the previous one.
      if (owner() !== who) return
      if (isNetworkError(err)) enqueue(stopId, kind)
    }
  }

  let flushing = false
  async function flushPending() {
    if (flushing || !pending.length || !options.canSync.value) return
    flushing = true
    const who = owner()
    try {
      const queue = pending
      pending = []
      persist()
      for (const item of queue) {
        // Signed out / switched user mid-flush: the rest is not theirs to send.
        if (owner() !== who) return
        await sync(item.stopId, item.kind)
      }
    } finally {
      flushing = false
    }
  }

  function arrive(stopId: string) {
    const r = route.value
    const stop = stops.value.find((s) => s.id === stopId)
    if (!r || !stop || done.value[stopId]) return
    done.value = { ...done.value, [stopId]: 'arrived' }
    if (!emitted.has(stopId)) {
      emitted.add(stopId)
      deps.trackArrived(r.id, stopId, { name: stop.heritage_item?.title, city: r.city?.slug ?? null })
    }
    lastArrived.value = stop
    persist()
    options.onArrived?.(stop)
    void sync(stopId, 'arrived')
  }

  function skip(stopId: string) {
    const stop = stops.value.find((s) => s.id === stopId)
    if (!stop || done.value[stopId]) return
    done.value = { ...done.value, [stopId]: 'skipped' }
    persist()
    void sync(stopId, 'skipped')
  }

  // Auto-arrival at the NEXT stop only (walking past a later one doesn't count).
  watch([position, accuracy, nextStop], () => {
    const target = nextStop.value
    if (!active || !target) return
    if (isArrival(distance.value, accuracy.value)) arrive(target.id)
  })

  // A route gaining a user_progress after start() (the view starts it) can sync from now on.
  watch(options.canSync, (can) => {
    if (can) void flushPending()
  })

  if (getCurrentScope()) onScopeDispose(stop)

  return {
    position,
    accuracy,
    geoStatus,
    lowBattery,
    stops,
    done,
    nextStop,
    total,
    completedCount,
    finished,
    distance,
    bearing,
    direction,
    minutes,
    lastArrived,
    start,
    stop,
    retryLocation,
    arrive,
    skip,
  }
}
