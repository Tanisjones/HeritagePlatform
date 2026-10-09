import { describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick, ref } from 'vue'
import {
  bearingDegrees,
  compassPoint,
  isArrival,
  nextPendingStop,
  roundDistance,
  stopLngLat,
  walkGeolocationOptions,
  walkingMinutes,
} from '@/utils/walk'
import { useWalkMode, WALK_STORAGE_PREFIX, type WalkDeps } from '@/composables/useWalkMode'
import { useWakeLock } from '@/composables/useWakeLock'
import type { HeritageRoute, RouteStop } from '@/types/heritage'

// Riobamba centre-ish: ~0.00027° of latitude ≈ 30 m.
const ORIGIN: [number, number] = [-78.6483, -1.6710]

function stop(id: string, order: number, lng: number, lat: number): RouteStop {
  return {
    id,
    order,
    arrival_instructions: '',
    suggested_time: null,
    heritage_item: { id: `item-${id}`, title: `Parada ${id}`, location: { type: 'Point', coordinates: [lng, lat] } } as never,
  }
}

const ROUTE: HeritageRoute = {
  id: 'r1',
  title: 'Centro',
  description: '',
  city: { id: 1, slug: 'riobamba', name: 'Riobamba' },
  stops: [
    stop('s2', 2, ORIGIN[0], ORIGIN[1] + 0.01),
    stop('s1', 1, ORIGIN[0], ORIGIN[1] + 0.002), // ~220 m north
    stop('s3', 3, ORIGIN[0] + 0.01, ORIGIN[1]),
  ],
} as HeritageRoute

describe('walk helpers', () => {
  it('reads stop locations as the API sends them (EWKT) and as GeoJSON', () => {
    const stop = (location: unknown) => ({ heritage_item: { location } }) as never
    expect(stopLngLat(stop('SRID=4326;POINT (-78.6502 -1.6738)'))).toEqual([-78.6502, -1.6738])
    expect(stopLngLat(stop({ type: 'Point', coordinates: [-78.65, -1.67] }))).toEqual([-78.65, -1.67])
    expect(stopLngLat(stop(null))).toBeNull()
  })

  it('bearing and compass point', () => {
    expect(Math.round(bearingDegrees(ORIGIN, [ORIGIN[0], ORIGIN[1] + 0.01]))).toBe(0)
    expect(Math.round(bearingDegrees(ORIGIN, [ORIGIN[0] + 0.01, ORIGIN[1]]))).toBe(90)
    expect(compassPoint(0)).toBe('n')
    expect(compassPoint(44)).toBe('ne')
    expect(compassPoint(181)).toBe('s')
    expect(compassPoint(350)).toBe('n')
    expect(compassPoint(-90)).toBe('w')
  })

  it('walking minutes and rounded distances', () => {
    expect(walkingMinutes(null)).toBeNull()
    expect(walkingMinutes(0)).toBe(0)
    expect(walkingMinutes(10)).toBe(1)
    expect(walkingMinutes(750)).toBe(10)
    expect(roundDistance(234)).toEqual({ value: 230, unit: 'm' })
    expect(roundDistance(1260)).toEqual({ value: 1.3, unit: 'km' })
  })

  it('arrival needs the radius AND a usable fix', () => {
    expect(isArrival(25, 10)).toBe(true)
    expect(isArrival(25, null)).toBe(true)
    expect(isArrival(31, 5)).toBe(false)
    expect(isArrival(10, 80)).toBe(false) // jittery fix
    expect(isArrival(null, 5)).toBe(false)
  })

  it('next pending stop follows the order and skips done ones', () => {
    const ordered = [...ROUTE.stops!].sort((a, b) => a.order - b.order)
    expect(nextPendingStop(ordered, {})?.id).toBe('s1')
    expect(nextPendingStop(ordered, { s1: 'arrived' })?.id).toBe('s2')
    expect(nextPendingStop(ordered, { s1: 'arrived', s2: 'skipped', s3: 'arrived' })).toBeNull()
  })

  it('battery-aware geolocation options', () => {
    expect(walkGeolocationOptions(null).enableHighAccuracy).toBe(true)
    expect(walkGeolocationOptions({ level: 0.9, charging: false }).enableHighAccuracy).toBe(true)
    expect(walkGeolocationOptions({ level: 0.1, charging: true }).enableHighAccuracy).toBe(true)
    const low = walkGeolocationOptions({ level: 0.15, charging: false })
    expect(low.enableHighAccuracy).toBe(false)
    expect(low.maximumAge).toBeGreaterThan(5000)
  })
})

function memoryStorage() {
  const map = new Map<string, string>()
  return { map, getItem: (k: string) => map.get(k) ?? null, setItem: (k: string, v: string) => void map.set(k, v), removeItem: (k: string) => void map.delete(k) }
}

function fakeGeo() {
  let ok: PositionCallback | null = null
  let fail: PositionErrorCallback | null = null
  const geo = {
    options: null as PositionOptions | null | undefined,
    cleared: 0,
    watchPosition: vi.fn((s: PositionCallback, e: PositionErrorCallback, o?: PositionOptions) => {
      ok = s
      fail = e
      geo.options = o
      return 1
    }),
    clearWatch: vi.fn(() => void geo.cleared++),
    move(lng: number, lat: number, accuracy = 8) {
      ok?.({ coords: { longitude: lng, latitude: lat, accuracy } } as GeolocationPosition)
    },
    deny() {
      fail?.({ code: 1, message: 'denied' } as GeolocationPositionError)
    },
  }
  return geo
}

function setup(over: Partial<WalkDeps> = {}, canSync = false) {
  const geo = fakeGeo()
  const storage = memoryStorage()
  const trackArrived = vi.fn()
  const checkIn = vi.fn(async () => null)
  const skip = vi.fn(async () => null)
  const scope = effectScope()
  const routeRef = ref<HeritageRoute | null>(JSON.parse(JSON.stringify(ROUTE)))
  const walk = scope.run(() =>
    useWalkMode(routeRef, { canSync: ref(canSync) }, {
      geolocation: geo, getBattery: null, storage, trackArrived, checkIn, skip, doc: null, win: null, ...over,
    }),
  )!
  return { walk, geo, storage, trackArrived, checkIn, skip, scope, routeRef }
}

describe('useWalkMode', () => {
  it('computes distance/direction/minutes to the next stop', async () => {
    const { walk, geo } = setup()
    await walk.start()
    geo.move(ORIGIN[0], ORIGIN[1])
    await nextTick()
    expect(walk.nextStop.value?.id).toBe('s1')
    expect(Math.round(walk.distance.value!)).toBeGreaterThan(200)
    expect(walk.direction.value).toBe('n')
    expect(walk.minutes.value).toBe(3)
    expect(walk.geoStatus.value).toBe('tracking')
  })

  it('auto-arrives within 30 m and emits `arrived` once per stop', async () => {
    const { walk, geo, trackArrived } = setup()
    await walk.start()
    geo.move(ORIGIN[0], ORIGIN[1] + 0.00185) // ~17 m from s1
    await nextTick()
    expect(walk.done.value.s1).toBe('arrived')
    expect(walk.nextStop.value?.id).toBe('s2')
    expect(trackArrived).toHaveBeenCalledTimes(1)
    expect(trackArrived).toHaveBeenCalledWith('r1', 's1', { name: 'Parada s1', city: 'riobamba' })
    // Jitter around the same stop, and a manual tap on it: nothing more.
    geo.move(ORIGIN[0], ORIGIN[1] + 0.0019)
    await nextTick()
    walk.arrive('s1')
    expect(trackArrived).toHaveBeenCalledTimes(1)
    expect(walk.lastArrived.value?.id).toBe('s1')
  })

  it('ignores a low-quality fix and stops that are not next', async () => {
    const { walk, geo, trackArrived } = setup()
    await walk.start()
    geo.move(ORIGIN[0], ORIGIN[1] + 0.002, 120) // on s1 but ±120 m
    await nextTick()
    expect(walk.done.value.s1).toBeUndefined()
    geo.move(ORIGIN[0], ORIGIN[1] + 0.01, 5) // on s2 (not next)
    await nextTick()
    expect(walk.done.value.s2).toBeUndefined()
    expect(trackArrived).not.toHaveBeenCalled()
  })

  it('manual arrival and skip: skip emits nothing; progress survives a reload', async () => {
    const { walk, trackArrived, storage, scope } = setup()
    walk.arrive('s1')
    walk.skip('s2')
    expect(trackArrived).toHaveBeenCalledTimes(1)
    expect(walk.completedCount.value).toBe(2)
    expect(walk.nextStop.value?.id).toBe('s3')
    scope.stop()

    // Same tab, page reloaded: the walk resumes and doesn't re-emit.
    const again = setup({ storage })
    expect(again.walk.done.value).toEqual({ s1: 'arrived', s2: 'skipped' })
    again.walk.arrive('s1')
    expect(again.trackArrived).not.toHaveBeenCalled()
    again.walk.arrive('s3')
    expect(again.trackArrived).toHaveBeenCalledTimes(1)
    expect(again.walk.finished.value).toBe(true)
    expect(JSON.parse(storage.map.get(`${WALK_STORAGE_PREFIX}anon:r1`)!).emitted.sort()).toEqual(['s1', 's3'])
  })

  it('syncs check-ins/skips with the server only when allowed', async () => {
    const off = setup({}, false)
    off.walk.arrive('s1')
    expect(off.checkIn).not.toHaveBeenCalled()

    const on = setup({}, true)
    on.walk.arrive('s1')
    on.walk.skip('s2')
    await nextTick()
    expect(on.checkIn).toHaveBeenCalledWith('r1', 's1', undefined)
    expect(on.skip).toHaveBeenCalledWith('r1', 's2')
  })

  it('a permission denial stops watching and shows the denied state', async () => {
    const { walk, geo } = setup()
    await walk.start()
    geo.deny()
    expect(walk.geoStatus.value).toBe('denied')
    expect(geo.clearWatch).toHaveBeenCalled()
  })

  it('no geolocation → unsupported (manual arrival still works)', async () => {
    const { walk, trackArrived } = setup({ geolocation: null })
    await walk.start()
    expect(walk.geoStatus.value).toBe('unsupported')
    walk.arrive('s1')
    expect(trackArrived).toHaveBeenCalledTimes(1)
  })

  it('uses battery-saving options on a low battery and pauses while hidden', async () => {
    const listeners: Record<string, () => void> = {}
    const doc = {
      visibilityState: 'visible' as DocumentVisibilityState,
      addEventListener: (type: string, fn: () => void) => void (listeners[type] = fn),
      removeEventListener: vi.fn(),
    }
    const { walk, geo } = setup({ getBattery: async () => ({ level: 0.1, charging: false }), doc: doc as never })
    await walk.start()
    expect(geo.options?.enableHighAccuracy).toBe(false)
    expect(walk.lowBattery.value).toBe(true)
    doc.visibilityState = 'hidden'
    listeners.visibilitychange?.()
    expect(geo.clearWatch).toHaveBeenCalledTimes(1)
    doc.visibilityState = 'visible'
    listeners.visibilitychange?.()
    await Promise.resolve()
    await Promise.resolve()
    expect(geo.watchPosition).toHaveBeenCalledTimes(2)
  })

  it('seeds progress from the server visits without re-emitting', () => {
    const route = JSON.parse(JSON.stringify(ROUTE)) as HeritageRoute
    route.user_progress = {
      id: 'p', route: 'r1', started_at: '', completed_at: null, current_stop: null,
      visited_stops: [route.stops!.find((s) => s.id === 's1')!],
    }
    const scope = effectScope()
    const trackArrived = vi.fn()
    const walk = scope.run(() =>
      useWalkMode(ref(route), { canSync: ref(true) }, {
        geolocation: null, getBattery: null, storage: memoryStorage(), trackArrived,
        checkIn: vi.fn(), skip: vi.fn(), doc: null, win: null,
      }),
    )!
    expect(walk.nextStop.value?.id).toBe('s2')
    walk.arrive('s1')
    expect(trackArrived).not.toHaveBeenCalled()
  })
})

describe('useWakeLock', () => {
  function fakes() {
    const released: string[] = []
    let n = 0
    const wakeLock = {
      request: vi.fn(async () => {
        const id = `lock-${++n}`
        return { release: vi.fn(async () => void released.push(id)) }
      }),
    }
    const listeners: Record<string, () => void> = {}
    const doc = {
      visibilityState: 'visible' as DocumentVisibilityState,
      addEventListener: (type: string, fn: () => void) => void (listeners[type] = fn),
      removeEventListener: vi.fn((type: string) => void delete listeners[type]),
    }
    return { wakeLock, doc, listeners, released }
  }

  it('holds the lock while visible, releases on hide, re-acquires on show, releases on exit', async () => {
    const { wakeLock, doc, listeners, released } = fakes()
    const scope = effectScope()
    const wake = scope.run(() => useWakeLock({ wakeLock, doc: doc as never }))!
    await wake.request()
    expect(wake.held.value).toBe(true)

    doc.visibilityState = 'hidden'
    listeners.visibilitychange?.()
    await Promise.resolve()
    expect(released).toEqual(['lock-1'])
    expect(wake.held.value).toBe(false)

    doc.visibilityState = 'visible'
    listeners.visibilitychange?.()
    await vi.waitFor(() => expect(wake.held.value).toBe(true))
    expect(wakeLock.request).toHaveBeenCalledTimes(2)

    await wake.release()
    expect(released).toEqual(['lock-1', 'lock-2'])
    // After exit, coming back to the page doesn't grab it again.
    listeners.visibilitychange?.()
    await Promise.resolve()
    expect(wakeLock.request).toHaveBeenCalledTimes(2)
  })

  it('releases on unmount (scope dispose)', async () => {
    const { wakeLock, doc, released } = fakes()
    const scope = effectScope()
    const wake = scope.run(() => useWakeLock({ wakeLock, doc: doc as never }))!
    await wake.request()
    scope.stop()
    await Promise.resolve()
    expect(released).toEqual(['lock-1'])
    expect(doc.removeEventListener).toHaveBeenCalledWith('visibilitychange', expect.any(Function))
  })

  it('is a no-op without support', async () => {
    const wake = useWakeLock({ wakeLock: null, doc: undefined })
    expect(wake.supported).toBe(false)
    await wake.request()
    expect(wake.held.value).toBe(false)
  })
})

describe('useWalkMode — per-user storage and the offline queue', () => {
  function fakeWin() {
    const listeners: Record<string, () => void> = {}
    return {
      listeners,
      addEventListener: (type: string, fn: () => void) => void (listeners[type] = fn),
      removeEventListener: vi.fn((type: string) => void delete listeners[type]),
    }
  }

  function setupUser(opts: { user?: string | null; canSync?: boolean; ensureStarted?: () => Promise<unknown>; storage?: ReturnType<typeof memoryStorage> } = {}) {
    const storage = opts.storage ?? memoryStorage()
    const win = fakeWin()
    const canSync = ref(opts.canSync ?? false)
    const userKey = ref<string | null>(opts.user === undefined ? 'u1' : opts.user)
    const checkIn = vi.fn(async () => null)
    const skip = vi.fn(async () => null)
    const arrived: string[] = []
    const scope = effectScope()
    const walk = scope.run(() =>
      useWalkMode(
        ref<HeritageRoute | null>(JSON.parse(JSON.stringify(ROUTE))),
        { canSync, userKey, ensureStarted: opts.ensureStarted, onArrived: (s) => void arrived.push(s.id) },
        { geolocation: null, getBattery: null, storage, trackArrived: vi.fn(), checkIn, skip, doc: null, win: win as never },
      ),
    )!
    return { walk, storage, win, canSync, userKey, checkIn, skip, arrived, scope }
  }

  it('keys the local walk by user and route', () => {
    const { walk, storage, userKey } = setupUser({ user: 'u1' })
    walk.arrive('s1')
    expect([...storage.map.keys()]).toEqual(['hp_walk:u1:r1'])
    // Another user on the same device starts fresh, under their own key.
    userKey.value = 'u2'
    expect(walk.done.value).toEqual({})
    walk.skip('s1')
    expect(JSON.parse(storage.map.get('hp_walk:u2:r1')!).done).toEqual({ s1: 'skipped' })
    expect(JSON.parse(storage.map.get('hp_walk:u1:r1')!).done).toEqual({ s1: 'arrived' })
    // Signed out: "anon".
    userKey.value = null
    walk.arrive('s1')
    expect(storage.map.has('hp_walk:anon:r1')).toBe(true)
  })

  it('queues arrivals made before the route is started, then starts it and flushes when back online', async () => {
    const order: string[] = []
    let canSyncRef: { value: boolean } | null = null
    const ensureStarted = vi.fn(async () => {
      order.push('start')
      canSyncRef!.value = true
    })
    const t = setupUser({ canSync: false, ensureStarted })
    canSyncRef = t.canSync
    t.checkIn.mockImplementation(async () => (order.push('checkIn'), null))
    await t.walk.start()
    t.walk.arrive('s1')
    t.walk.skip('s2')
    expect(t.checkIn).not.toHaveBeenCalled()
    expect(JSON.parse(t.storage.map.get('hp_walk:u1:r1')!).pending).toEqual([
      { stopId: 's1', kind: 'arrived' },
      { stopId: 's2', kind: 'skipped' },
    ])

    t.win.listeners.online?.()
    await vi.waitFor(() => expect(t.skip).toHaveBeenCalledWith('r1', 's2'))
    expect(order).toEqual(['start', 'checkIn'])
    expect(t.checkIn).toHaveBeenCalledWith('r1', 's1', undefined)
    expect(JSON.parse(t.storage.map.get('hp_walk:u1:r1')!).pending).toEqual([])
  })

  it('a failed start keeps the queue for the next attempt', async () => {
    const ensureStarted = vi.fn(async () => {
      throw new Error('offline')
    })
    const t = setupUser({ canSync: false, ensureStarted })
    await t.walk.start()
    t.walk.arrive('s1')
    t.win.listeners.online?.()
    await flushPromisesLocal()
    expect(ensureStarted).toHaveBeenCalled()
    expect(t.checkIn).not.toHaveBeenCalled()
    expect(JSON.parse(t.storage.map.get('hp_walk:u1:r1')!).pending).toHaveLength(1)
  })

  it("never sends one user's pending entries with another user's token", async () => {
    const storage = memoryStorage()
    // u1 arrives offline: the check-in fails with no HTTP answer → queued.
    const a = setupUser({ user: 'u1', canSync: true, storage })
    a.checkIn.mockRejectedValueOnce(new Error('Network Error'))
    await a.walk.start()
    a.walk.arrive('s1')
    await flushPromisesLocal()
    expect(JSON.parse(storage.map.get('hp_walk:u1:r1')!).pending).toEqual([{ stopId: 's1', kind: 'arrived' }])

    // u2 signs in on the same tab; the connection comes back.
    a.userKey.value = 'u2'
    a.checkIn.mockClear()
    a.win.listeners.online?.()
    await flushPromisesLocal()
    expect(a.checkIn).not.toHaveBeenCalled()
    expect(a.walk.done.value).toEqual({})
  })

  it('reports every arrival of a chain, in order', () => {
    const t = setupUser()
    t.walk.arrive('s1')
    t.walk.arrive('s2')
    expect(t.arrived).toEqual(['s1', 's2'])
  })
})

async function flushPromisesLocal() {
  for (let i = 0; i < 5; i++) await Promise.resolve()
}

describe('clearWalkProgress', () => {
  it('logout drops every walk; sign-in / expiry keep only that user\'s', async () => {
    const { clearWalkProgress } = await import('@/utils/walkStorage')
    const map = new Map<string, string>([
      ['hp_walk:u1:r1', '{}'], ['hp_walk:u2:r1', '{}'], ['hp_walk:anon:r1', '{}'], ['hp_walk:r1', '{}'], ['other', 'x'],
    ])
    const storage = {
      get length() { return map.size },
      key: (i: number) => [...map.keys()][i] ?? null,
      removeItem: (k: string) => void map.delete(k),
    }
    clearWalkProgress('u1', storage)
    expect([...map.keys()]).toEqual(['hp_walk:u1:r1', 'other'])
    clearWalkProgress(null, storage)
    expect([...map.keys()]).toEqual(['other'])
  })
})
