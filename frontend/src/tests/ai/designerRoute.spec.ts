import { describe, it, expect, vi } from 'vitest'

const backing = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (key: string) => backing.get(key) ?? null,
  setItem: (key: string, value: string) => void backing.set(key, String(value)),
  removeItem: (key: string) => void backing.delete(key),
  clear: () => backing.clear(),
})
// Lazy route components are never rendered here.
vi.mock('@/views/education/UnitDesignerView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/DashboardView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/user/AccountHubView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/LoginView.vue', () => ({ default: { template: '<div />' } }))

describe('/teach/disenar', () => {
  it('is an unprefixed teacher page behind the same guard as /teach', async () => {
    const { default: router } = await import('@/router')
    const resolved = router.resolve('/teach/disenar')
    expect(resolved.name).toBe('unit-designer')
    expect(resolved.meta).toMatchObject({ requiresAuth: true, requiresTeacher: true })
    expect(router.resolve('/teach').meta).toMatchObject({ requiresAuth: true, requiresTeacher: true })

    // Signed out → login, with the way back.
    await router.push('/teach/disenar')
    expect(router.currentRoute.value.path).toBe('/login')
    expect(router.currentRoute.value.query.redirect).toBe('/teach/disenar')
  })
})
