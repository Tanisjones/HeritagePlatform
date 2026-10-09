import { describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

// The hub's tab views are not under test here — stub them so navigation
// resolves without pulling in the API layer.
const Stub = { template: '<div />' }
vi.mock('@/views/user/AccountHubView.vue', () => ({ default: { template: '<router-view />' } }))
vi.mock('@/views/DashboardView.vue', () => ({ default: Stub }))
vi.mock('@/views/user/MyProgressView.vue', () => ({ default: Stub }))
vi.mock('@/views/user/UserProfileView.vue', () => ({ default: Stub }))

import { accountRoutes } from '@/router/accountRoutes'

function makeRouter() {
  return createRouter({ history: createMemoryHistory(), routes: accountRoutes })
}

describe('account hub routes', () => {
  it.each([
    ['/dashboard', 'dashboard', '/dashboard'],
    ['/dashboard/achievements', 'my-progress', '/dashboard/achievements'],
    ['/dashboard/profile', 'profile', '/dashboard/profile'],
  ])('%s is the %s tab', async (path, name, finalPath) => {
    const router = makeRouter()
    await router.push(path)
    expect(router.currentRoute.value.name).toBe(name)
    expect(router.currentRoute.value.path).toBe(finalPath)
  })

  it.each([
    ['/progress', 'my-progress', '/dashboard/achievements'],
    ['/profile', 'profile', '/dashboard/profile'],
  ])('legacy %s redirects to the %s tab', async (path, name, finalPath) => {
    const router = makeRouter()
    await router.push(path)
    expect(router.currentRoute.value.name).toBe(name)
    expect(router.currentRoute.value.path).toBe(finalPath)
  })

  it('keeps query and hash through the legacy redirect', async () => {
    const router = makeRouter()
    await router.push('/profile?from=mail#interests')
    expect(router.currentRoute.value.fullPath).toBe('/dashboard/profile?from=mail#interests')
  })

  it('keeps the route names other code links to', () => {
    const router = makeRouter()
    expect(router.resolve({ name: 'dashboard' }).path).toBe('/dashboard')
    expect(router.resolve({ name: 'my-progress' }).path).toBe('/dashboard/achievements')
    expect(router.resolve({ name: 'profile' }).path).toBe('/dashboard/profile')
  })

  it('requires auth on every hub tab (meta inherited from the hub record)', () => {
    const router = makeRouter()
    for (const name of ['dashboard', 'my-progress', 'profile']) {
      expect(router.resolve({ name }).matched.some((r) => r.meta.requiresAuth)).toBe(true)
    }
  })

  it.each([
    ['/dashboard', 'account.tabs.activity'],
    ['/dashboard/achievements', 'account.tabs.achievements'],
    ['/dashboard/profile', 'account.tabs.profile'],
  ])('%s has its own title and is a tab of the hub (no focus yank on switch)', async (path, titleKey) => {
    const router = makeRouter()
    await router.push(path)
    expect(router.currentRoute.value.meta.titleKey).toBe(titleKey)
    expect(router.currentRoute.value.meta.tabGroup).toBe('account-hub')
  })
})
