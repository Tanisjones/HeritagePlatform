import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { DESIGNER_STORAGE_PREFIX, clearDesignerConversations, designerStorageKey } from '@/utils/designerStorage'

/**
 * The AI designer's conversation (sessionStorage) belongs to one signed-in
 * user: a logout wipes every conversation, an expiry / a sign-in keeps only
 * the conversations of the user who comes back.
 */
const backing = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (key: string) => backing.get(key) ?? null,
  setItem: (key: string, value: string) => void backing.set(key, String(value)),
  removeItem: (key: string) => void backing.delete(key),
  clear: () => backing.clear(),
})
vi.stubGlobal('caches', { keys: async () => [], delete: async () => true })

import { useAuthStore } from '@/stores/auth'

function seed() {
  sessionStorage.clear()
  sessionStorage.setItem(designerStorageKey('7', 'riobamba'), '{"v":1}')
  sessionStorage.setItem(designerStorageKey('7', 'tarragona'), '{"v":1}')
  sessionStorage.setItem(designerStorageKey('8', 'riobamba'), '{"v":1}')
  sessionStorage.setItem(`${DESIGNER_STORAGE_PREFIX}riobamba`, '{"v":1}') // pre-fix, city-only key
  sessionStorage.setItem('unrelated', 'x')
}
const designerKeys = () =>
  Object.keys(sessionStorage).filter((k) => k.startsWith(DESIGNER_STORAGE_PREFIX)).sort()

describe('designer conversations follow the session', () => {
  beforeEach(() => {
    backing.clear()
    setActivePinia(createPinia())
    seed()
  })

  it('clearDesignerConversations keeps only the given user (and never other keys)', () => {
    clearDesignerConversations('7')
    expect(designerKeys()).toEqual([designerStorageKey('7', 'riobamba'), designerStorageKey('7', 'tarragona')].sort())
    clearDesignerConversations()
    expect(designerKeys()).toEqual([])
    expect(sessionStorage.getItem('unrelated')).toBe('x')
  })

  it('logout wipes every conversation', () => {
    const auth = useAuthStore()
    auth.setAuth('jwt', { id: 7 })
    auth.logout()
    expect(designerKeys()).toEqual([])
  })

  it("an expiry keeps the user's own; a different user signing in drops it", () => {
    const auth = useAuthStore()
    auth.setAuth('jwt', { id: 7 })
    // Signing in as 7 already dropped user 8's and the legacy entry.
    expect(designerKeys()).toEqual([designerStorageKey('7', 'riobamba'), designerStorageKey('7', 'tarragona')].sort())
    auth.expireSession()
    expect(designerKeys()).toHaveLength(2)
    auth.setAuth('jwt-2', { id: 7 }) // same user back
    expect(designerKeys()).toHaveLength(2)
    auth.expireSession()
    auth.setAuth('jwt-3', { id: 9 }) // someone else on this tab
    expect(designerKeys()).toEqual([])
  })

  it('isEducationAuthor ignores the legacy profile role slug "curator"', () => {
    const auth = useAuthStore()
    auth.setAuth('jwt', { id: 1, profile: { role: { slug: 'curator' } }, city_roles: [] })
    expect(auth.isCurator).toBe(true) // legacy nav fallback
    expect(auth.isEducationAuthor).toBe(false)
    auth.setAuth('jwt', { id: 1, city_roles: [{ city: { id: 1, slug: 'riobamba', name: 'R' }, role: 'curator' }] })
    expect(auth.isEducationAuthor).toBe(true)
    auth.setAuth('jwt', { id: 1, profile: { role: { slug: 'teacher' } } })
    expect(auth.isEducationAuthor).toBe(true)
    auth.setAuth('jwt', { id: 1, is_staff: true })
    expect(auth.isEducationAuthor).toBe(true)
  })
})
