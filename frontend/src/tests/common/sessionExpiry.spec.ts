import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { AxiosHeaders, type InternalAxiosRequestConfig } from 'axios'

/**
 * An expired JWT (401 to an authenticated request) must reset the auth STORE,
 * not only localStorage: otherwise the guestOnly guard bounces /login to
 * /dashboard and nobody can sign back in.
 */
const backing = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (key: string) => backing.get(key) ?? null,
  setItem: (key: string, value: string) => void backing.set(key, String(value)),
  removeItem: (key: string) => void backing.delete(key),
  clear: () => backing.clear(),
})

const cacheDelete = vi.fn(async () => true)
vi.stubGlobal('caches', {
  keys: async () => ['api-v1', 'images-v1', 'map-tiles-osm', 'workbox-precache-v2'],
  delete: cacheDelete,
})

import api, { setSessionExpiredHandler } from '@/services/api'
import { useAuthStore } from '@/stores/auth'
import { handleSessionExpired } from '@/router/sessionExpiry'

type Seen = { url?: string; auth: string | null }

/** Fake transport: 401 for any request carrying a Bearer token, 200 otherwise. */
function installAdapter(seen: Seen[]) {
  api.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
    const auth = AxiosHeaders.from(config.headers).get('Authorization')
    seen.push({ url: config.url, auth: typeof auth === 'string' ? auth : null })
    if (typeof auth === 'string' && auth.startsWith('Bearer ')) {
      const response = { status: 401, statusText: 'Unauthorized', data: { detail: 'expired' }, headers: {}, config }
      return Promise.reject(Object.assign(new Error('401'), { config, response, isAxiosError: true }))
    }
    return { status: 200, statusText: 'OK', data: { ok: true }, headers: {}, config }
  }
}

describe('API client — 401 on an authenticated request', () => {
  const handler = vi.fn()
  let seen: Seen[]
  const originalAdapter = api.defaults.adapter

  beforeEach(() => {
    backing.clear()
    seen = []
    handler.mockReset()
    setSessionExpiredHandler(handler)
    installAdapter(seen)
  })
  afterEach(() => {
    setSessionExpiredHandler(null)
    api.defaults.adapter = originalAdapter
  })

  it('notifies the session hook, clears storage and retries once truly anonymously', async () => {
    backing.set('token', 'expired.jwt')
    backing.set('user', '{"id":7}')
    const res = await api.get('/heritage-items/')
    expect(res.status).toBe(200)
    expect(handler).toHaveBeenCalledTimes(1)
    expect(handler).toHaveBeenCalledWith({ handledByCaller: false })
    expect(backing.has('token')).toBe(false)
    expect(backing.has('user')).toBe(false)
    // The retry must NOT re-send the stale Bearer token.
    expect(seen.map((s) => s.auth)).toEqual(['Bearer expired.jwt', null])
  })

  it('writes that own their 401 UX (skipAnonymousRetry) are not retried and say so', async () => {
    backing.set('token', 'expired.jwt')
    await expect(api.post('/contributions/', {}, { skipAnonymousRetry: true })).rejects.toMatchObject({
      response: { status: 401 },
    })
    expect(handler).toHaveBeenCalledWith({ handledByCaller: true })
    expect(seen).toHaveLength(1)
  })

  it('a 401 to an anonymous request (no token) is not a session expiry', async () => {
    api.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      const response = { status: 401, statusText: 'Unauthorized', data: {}, headers: {}, config }
      return Promise.reject(Object.assign(new Error('401'), { config, response }))
    }
    await expect(api.post('/users/login/', { email: 'a', password: 'b' })).rejects.toBeTruthy()
    expect(handler).not.toHaveBeenCalled()
  })
})

describe('auth store — expiry vs logout', () => {
  beforeEach(() => {
    backing.clear()
    cacheDelete.mockClear()
    setActivePinia(createPinia())
  })

  it('expireSession() resets the store and purges only the API cache', async () => {
    const auth = useAuthStore()
    auth.setAuth('tok', { id: 7 })
    auth.expireSession()
    expect(auth.isAuthenticated).toBe(false)
    expect(auth.user).toBeNull()
    expect(auth.signOutReason).toBe('expired')
    await vi.waitFor(() => expect(cacheDelete).toHaveBeenCalled())
    expect(cacheDelete.mock.calls.map((c) => (c as unknown[])[0])).toEqual(['api-v1'])
  })

  it('logout() clears every cache (shared device)', async () => {
    const auth = useAuthStore()
    auth.setAuth('tok', { id: 7 })
    auth.logout()
    expect(auth.signOutReason).toBe('logout')
    await vi.waitFor(() => expect(cacheDelete).toHaveBeenCalledTimes(4))
  })
})

describe('handleSessionExpired', () => {
  beforeEach(() => {
    backing.clear()
    setActivePinia(createPinia())
  })

  function fakeRouter(route: { path: string; fullPath: string; requiresAuth: boolean }) {
    const replace = vi.fn(async () => undefined)
    return {
      replace,
      router: {
        replace,
        currentRoute: {
          value: { path: route.path, fullPath: route.fullPath, matched: [{ meta: { requiresAuth: route.requiresAuth } }] },
        },
      } as never,
    }
  }

  it('on a page that needs a session: resets the store and goes to /login?redirect=', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    const auth = useAuthStore(pinia)
    auth.setAuth('tok', { id: 7 })
    const { router, replace } = fakeRouter({ path: '/dashboard', fullPath: '/dashboard?tab=x', requiresAuth: true })
    handleSessionExpired(router, pinia, { handledByCaller: false })
    expect(auth.isAuthenticated).toBe(false)
    expect(replace).toHaveBeenCalledWith({ path: '/login', query: { redirect: '/dashboard?tab=x' } })
  })

  it('leaves navigation to the caller when it handles the 401 (contribution flows)', () => {
    const pinia = createPinia()
    const auth = useAuthStore(pinia)
    auth.setAuth('tok', { id: 7 })
    const { router, replace } = fakeRouter({ path: '/riobamba/contribute', fullPath: '/riobamba/contribute', requiresAuth: true })
    handleSessionExpired(router, pinia, { handledByCaller: true })
    expect(auth.isAuthenticated).toBe(false)
    expect(replace).not.toHaveBeenCalled()
  })

  it('stays put on public pages', () => {
    const pinia = createPinia()
    useAuthStore(pinia).setAuth('tok', { id: 7 })
    const { router, replace } = fakeRouter({ path: '/riobamba', fullPath: '/riobamba', requiresAuth: false })
    handleSessionExpired(router, pinia, { handledByCaller: false })
    expect(replace).not.toHaveBeenCalled()
  })
})

describe('router — /login is reachable after the session expired', () => {
  it('the guestOnly guard no longer bounces to /dashboard', async () => {
    backing.clear()
    const { pinia } = await import('@/pinia')
    setActivePinia(pinia)
    const { default: router } = await import('@/router')
    const auth = useAuthStore(pinia)
    auth.setAuth('tok', { id: 7 })
    handleSessionExpired(router, pinia, { handledByCaller: true })
    await router.push('/login?redirect=/riobamba/contribute')
    expect(router.currentRoute.value.path).toBe('/login')
    expect(router.currentRoute.value.query.redirect).toBe('/riobamba/contribute')
  })
})

describe('auth store — refreshUserOnce', () => {
  it('re-reads /users/me once so new flags (is_research_team_member) show without re-login', async () => {
    backing.clear()
    setActivePinia(createPinia())
    const seen: Seen[] = []
    const original = api.defaults.adapter
    api.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      seen.push({ url: config.url, auth: null })
      return { status: 200, statusText: 'OK', data: { id: 7, is_research_team_member: true }, headers: {}, config }
    }
    try {
      const auth = useAuthStore()
      auth.setAuth('tok', { id: 7 })
      expect(auth.isResearchTeamMember).toBe(false)
      await auth.refreshUserOnce()
      await auth.refreshUserOnce()
      expect(seen.filter((s) => s.url === '/users/me/')).toHaveLength(1)
      expect(auth.isResearchTeamMember).toBe(true)
      expect(JSON.parse(backing.get('user')!).is_research_team_member).toBe(true)
    } finally {
      api.defaults.adapter = original
    }
  })

  it('keeps the cached user when offline', async () => {
    backing.clear()
    setActivePinia(createPinia())
    const original = api.defaults.adapter
    api.defaults.adapter = async () => Promise.reject(new Error('Network Error'))
    try {
      const auth = useAuthStore()
      auth.setAuth('tok', { id: 7, email: 'a@b.c' })
      await auth.refreshUserOnce()
      expect(auth.isAuthenticated).toBe(true)
      expect(auth.user?.email).toBe('a@b.c')
    } finally {
      api.defaults.adapter = original
    }
  })
})
