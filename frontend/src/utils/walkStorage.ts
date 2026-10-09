/**
 * Where "Modo paseo" keeps a walk's local progress (sessionStorage, one entry
 * per user AND route — the pending server syncs live in it too):
 *
 *   hp_walk:<userId|anon>:<routeId>
 *
 * Same rules as utils/askStorage.ts (a pure helper, so the auth store can
 * call it without an import cycle):
 *   - explicit logout            → every entry goes (shared device);
 *   - session expiry / sign-in   → only OTHER users' entries go, so one
 *     user's queued check-ins are never replayed with another user's token.
 */
export const WALK_STORAGE_PREFIX = 'hp_walk:'
export const WALK_ANON_KEY = 'anon'

type KeyedStorage = Pick<Storage, 'removeItem' | 'key'> & { readonly length: number }

export function walkStorageKey(userKey: string | null | undefined, routeId: string): string {
  return `${WALK_STORAGE_PREFIX}${userKey || WALK_ANON_KEY}:${routeId}`
}

function sessionStore(): KeyedStorage | null {
  try {
    return typeof sessionStorage !== 'undefined' ? sessionStorage : null
  } catch {
    return null
  }
}

/** Remove walk progress; with `keepUserKey`, that user's entries stay. */
export function clearWalkProgress(
  keepUserKey: string | null = null,
  storage: KeyedStorage | null = sessionStore(),
): void {
  if (!storage) return
  try {
    const doomed: string[] = []
    for (let i = 0; i < storage.length; i++) {
      const key = storage.key(i)
      if (!key || !key.startsWith(WALK_STORAGE_PREFIX)) continue
      if (keepUserKey && key.startsWith(`${WALK_STORAGE_PREFIX}${keepUserKey}:`)) continue
      doomed.push(key)
    }
    for (const key of doomed) storage.removeItem(key)
  } catch {
    /* blocked storage: nothing was persisted either */
  }
}
