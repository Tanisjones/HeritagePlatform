/**
 * Where the AI unit-designer keeps its conversation between reloads
 * (sessionStorage, one entry per signed-in user AND city):
 *
 *   hp_unit_designer:<userId>:<citySlug>
 *
 * A pure helper with no store / composable imports, so the auth store can
 * purge conversations on sign-out without an import cycle:
 *   - explicit logout            → every entry goes (shared device);
 *   - session expiry / sign-in   → only OTHER users' entries go, so the same
 *     user finds their conversation again after signing back in, and a
 *     different user never inherits it.
 */
export const DESIGNER_STORAGE_PREFIX = 'hp_unit_designer:'

type KeyedStorage = Pick<Storage, 'removeItem' | 'key'> & { readonly length: number }

export function designerStorageKey(userKey: string, citySlug: string | null | undefined): string {
  return `${DESIGNER_STORAGE_PREFIX}${userKey}:${citySlug || 'default'}`
}

function sessionStore(): KeyedStorage | null {
  try {
    return typeof sessionStorage !== 'undefined' ? sessionStorage : null
  } catch {
    return null
  }
}

/**
 * Remove designer conversations. With `keepUserKey`, that user's entries
 * stay (legacy entries keyed only by city never match and are dropped too).
 */
export function clearDesignerConversations(
  keepUserKey: string | null = null,
  storage: KeyedStorage | null = sessionStore(),
): void {
  if (!storage) return
  try {
    const doomed: string[] = []
    for (let i = 0; i < storage.length; i++) {
      const key = storage.key(i)
      if (!key || !key.startsWith(DESIGNER_STORAGE_PREFIX)) continue
      if (keepUserKey && key.startsWith(`${DESIGNER_STORAGE_PREFIX}${keepUserKey}:`)) continue
      doomed.push(key)
    }
    for (const key of doomed) storage.removeItem(key)
  } catch {
    /* blocked storage: nothing was persisted either */
  }
}
