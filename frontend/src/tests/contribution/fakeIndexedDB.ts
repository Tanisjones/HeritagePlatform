/**
 * Minimal in-memory IndexedDB shim for tests — just the surface
 * utils/outboxDb.ts uses: open (+ upgradeneeded), objectStoreNames.contains,
 * createObjectStore({ keyPath }), transaction(...).objectStore(...) with
 * put / get / getAll / delete, request onsuccess/onerror and transaction
 * oncomplete. Events fire asynchronously, like the real thing. Values are
 * deep-copied on write (Blobs kept by reference, as structured clone would
 * keep their bytes), so mutating an object after put() doesn't leak into the store.
 */

type Handler = ((ev?: unknown) => void) | null

class FakeRequest<T = unknown> {
  result!: T
  error: unknown = null
  onsuccess: Handler = null
  onerror: Handler = null
  onupgradeneeded: Handler = null
  onblocked: Handler = null
}

function clone<T>(value: T): T {
  if (value instanceof Blob) return value
  if (Array.isArray(value)) return value.map(clone) as unknown as T
  if (value && typeof value === 'object') {
    const out: Record<string, unknown> = {}
    for (const [k, v] of Object.entries(value)) out[k] = clone(v)
    return out as T
  }
  return value
}

const later = (fn: () => void) => setTimeout(fn, 0)

export interface FakeIDB {
  factory: IDBFactory
  /** Raw records of a store, for assertions. */
  dump: (dbName: string, store: string) => unknown[]
  /** Make the next N writes fail (to exercise error paths). */
  failNextWrites: (n: number) => void
}

export function createFakeIndexedDB(): FakeIDB {
  const dbs = new Map<string, { stores: Map<string, Map<IDBValidKey, unknown>>; keyPaths: Map<string, string> }>()
  let failWrites = 0

  function makeDb(name: string) {
    const entry = dbs.get(name)!
    return {
      objectStoreNames: { contains: (n: string) => entry.stores.has(n) },
      createObjectStore(n: string, opts: { keyPath: string }) {
        entry.stores.set(n, new Map())
        entry.keyPaths.set(n, opts.keyPath)
      },
      transaction(storeName: string, _mode: IDBTransactionMode) {
        const tx = {
          oncomplete: null as Handler,
          onerror: null as Handler,
          onabort: null as Handler,
          error: null as unknown,
          objectStore(n: string) {
            const records = entry.stores.get(n)
            if (!records) throw new Error(`NotFoundError: ${n}`)
            const keyPath = entry.keyPaths.get(n)!
            let pending = 0
            const op = <T>(fn: () => T, isWrite = false) => {
              const req = new FakeRequest<T>()
              pending += 1
              later(() => {
                if (isWrite && failWrites > 0) {
                  failWrites -= 1
                  req.error = new Error('QuotaExceededError')
                  tx.error = req.error
                  req.onerror?.()
                  tx.onerror?.()
                  return
                }
                req.result = fn()
                req.onsuccess?.()
                pending -= 1
                if (pending === 0) later(() => tx.oncomplete?.())
              })
              return req
            }
            return {
              put: (value: Record<string, unknown>) =>
                op(() => {
                  const key = value[keyPath] as IDBValidKey
                  records.set(key, clone(value))
                  return key
                }, true),
              get: (key: IDBValidKey) => op(() => clone(records.get(key))),
              getAll: () => op(() => [...records.values()].map(clone)),
              delete: (key: IDBValidKey) =>
                op(() => {
                  records.delete(key)
                  return undefined
                }, true),
            }
          },
        }
        void storeName
        return tx
      },
    }
  }

  const factory = {
    open(name: string, _version?: number) {
      const req = new FakeRequest<unknown>()
      later(() => {
        const isNew = !dbs.has(name)
        if (isNew) dbs.set(name, { stores: new Map(), keyPaths: new Map() })
        req.result = makeDb(name)
        if (isNew) req.onupgradeneeded?.()
        req.onsuccess?.()
      })
      return req
    },
  } as unknown as IDBFactory

  return {
    factory,
    dump: (dbName, store) => [...(dbs.get(dbName)?.stores.get(store)?.values() ?? [])],
    failNextWrites: (n) => {
      failWrites = n
    },
  }
}
