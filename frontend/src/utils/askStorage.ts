/**
 * Where "Pregúntale al patrimonio" keeps its conversation between reloads
 * (sessionStorage, one entry per signed-in user AND city):
 *
 *   hp_ask_heritage:<userId>:<citySlug>
 *
 * Same rules as the unit designer's (utils/designerStorage.ts), and a pure
 * helper for the same reason (the auth store imports it without a cycle):
 *   - explicit logout            → every entry goes (shared device);
 *   - session expiry / sign-in   → only OTHER users' entries go.
 */
export const ASK_STORAGE_PREFIX = 'hp_ask_heritage:'

type KeyedStorage = Pick<Storage, 'removeItem' | 'key'> & { readonly length: number }

export function askStorageKey(userKey: string, citySlug: string | null | undefined): string {
  return `${ASK_STORAGE_PREFIX}${userKey}:${citySlug || 'default'}`
}

function sessionStore(): KeyedStorage | null {
  try {
    return typeof sessionStorage !== 'undefined' ? sessionStorage : null
  } catch {
    return null
  }
}

/** Remove ask-heritage conversations; with `keepUserKey`, that user's stay. */
export function clearAskConversations(
  keepUserKey: string | null = null,
  storage: KeyedStorage | null = sessionStore(),
): void {
  if (!storage) return
  try {
    const doomed: string[] = []
    for (let i = 0; i < storage.length; i++) {
      const key = storage.key(i)
      if (!key || !key.startsWith(ASK_STORAGE_PREFIX)) continue
      if (keepUserKey && key.startsWith(`${ASK_STORAGE_PREFIX}${keepUserKey}:`)) continue
      doomed.push(key)
    }
    for (const key of doomed) storage.removeItem(key)
  } catch {
    /* blocked storage: nothing was persisted either */
  }
}
