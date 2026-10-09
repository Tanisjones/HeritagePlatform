import { getCurrentScope, onScopeDispose, readonly, ref } from 'vue'

/**
 * Screen Wake Lock for walk mode: keeps the phone's screen on while walking.
 * `request()` says "I want it"; the lock is held only while the page is
 * visible — it is released when the page is hidden (the browser would drop it
 * anyway) and re-acquired when it comes back. `release()` (exit) and scope
 * disposal (unmount) give it up for good. Unsupported browsers: a no-op.
 */

interface SentinelLike {
  release: () => Promise<void>
  addEventListener?: (type: 'release', listener: () => void) => void
}

export interface WakeLockDeps {
  wakeLock?: { request: (type: 'screen') => Promise<SentinelLike> } | null
  doc?: Pick<Document, 'addEventListener' | 'removeEventListener'> & { readonly visibilityState: DocumentVisibilityState }
}

export function useWakeLock(deps: WakeLockDeps = {}) {
  const nav = typeof navigator !== 'undefined' ? (navigator as unknown as { wakeLock?: WakeLockDeps['wakeLock'] }) : null
  const api = deps.wakeLock !== undefined ? deps.wakeLock : (nav?.wakeLock ?? null)
  const doc = deps.doc ?? (typeof document !== 'undefined' ? document : null)

  const supported = !!api
  const held = ref(false)
  let wanted = false
  let sentinel: SentinelLike | null = null
  let pending: Promise<void> | null = null

  async function acquire() {
    if (!api || !wanted || sentinel || pending) return
    if (doc && doc.visibilityState !== 'visible') return
    pending = (async () => {
      try {
        const s = await api.request('screen')
        if (!wanted) {
          // Released while the request was in flight.
          await s.release().catch(() => undefined)
          return
        }
        sentinel = s
        held.value = true
        s.addEventListener?.('release', () => {
          if (sentinel === s) {
            sentinel = null
            held.value = false
          }
        })
      } catch {
        held.value = false // denied (battery saver, policy): walking still works
      } finally {
        pending = null
      }
    })()
    await pending
  }

  async function drop() {
    const s = sentinel
    sentinel = null
    held.value = false
    if (s) await s.release().catch(() => undefined)
  }

  function onVisibility() {
    if (!doc) return
    if (doc.visibilityState === 'visible') void acquire()
    else void drop()
  }

  doc?.addEventListener('visibilitychange', onVisibility)

  async function request() {
    wanted = true
    await acquire()
  }

  async function release() {
    wanted = false
    await drop()
  }

  if (getCurrentScope()) {
    onScopeDispose(() => {
      doc?.removeEventListener('visibilitychange', onVisibility)
      void release()
    })
  }

  return { supported, held: readonly(held), request, release }
}
