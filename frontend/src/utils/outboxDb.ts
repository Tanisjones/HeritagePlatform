import type { OutboxEntry } from '@/types/contribution';

/**
 * Tiny promise wrapper over raw IndexedDB for the contribution outbox — one
 * object store keyed by `id`, holding whole entries (Blobs included; IndexedDB
 * stores them natively through structured clone). No dependency: the factory
 * is injectable so tests can pass a fake.
 *
 * When IndexedDB is unavailable (some private modes) it degrades to an
 * in-memory store: the outbox still works for the session, it just doesn't
 * survive a reload. `persistent` tells the UI which one it got.
 */

export const OUTBOX_DB_NAME = 'hp-outbox';
export const OUTBOX_STORE = 'contributions';
const DB_VERSION = 1;

export interface OutboxDb {
  readonly persistent: boolean;
  getAll(): Promise<OutboxEntry[]>;
  get(id: string): Promise<OutboxEntry | undefined>;
  put(entry: OutboxEntry): Promise<void>;
  delete(id: string): Promise<void>;
}

function promisify<T>(request: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

function txDone(tx: IDBTransaction): Promise<void> {
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error ?? new Error('transaction aborted'));
  });
}

export function createMemoryOutboxDb(): OutboxDb {
  const map = new Map<string, OutboxEntry>();
  return {
    persistent: false,
    async getAll() {
      return [...map.values()].sort((a, b) => a.createdAt - b.createdAt);
    },
    async get(id) {
      return map.get(id);
    },
    async put(entry) {
      map.set(entry.id, entry);
    },
    async delete(id) {
      map.delete(id);
    },
  };
}

export function createOutboxDb(
  factory: IDBFactory | undefined = typeof indexedDB !== 'undefined' ? indexedDB : undefined,
  name = OUTBOX_DB_NAME,
): OutboxDb {
  if (!factory) return createMemoryOutboxDb();

  let dbPromise: Promise<IDBDatabase> | null = null;
  const open = () => {
    if (!dbPromise) {
      dbPromise = new Promise<IDBDatabase>((resolve, reject) => {
        const req = factory.open(name, DB_VERSION);
        req.onupgradeneeded = () => {
          const db = req.result;
          if (!db.objectStoreNames.contains(OUTBOX_STORE)) {
            db.createObjectStore(OUTBOX_STORE, { keyPath: 'id' });
          }
        };
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => reject(req.error);
        req.onblocked = () => reject(new Error('outbox db blocked'));
      }).catch((err) => {
        dbPromise = null; // let a later call retry
        throw err;
      });
    }
    return dbPromise;
  };

  const store = async (mode: IDBTransactionMode) => {
    const db = await open();
    const tx = db.transaction(OUTBOX_STORE, mode);
    return { tx, os: tx.objectStore(OUTBOX_STORE) };
  };

  return {
    persistent: true,
    async getAll() {
      const { os } = await store('readonly');
      const all = (await promisify(os.getAll())) as OutboxEntry[];
      return all.sort((a, b) => a.createdAt - b.createdAt);
    },
    async get(id) {
      const { os } = await store('readonly');
      return (await promisify(os.get(id))) as OutboxEntry | undefined;
    },
    async put(entry) {
      const { tx, os } = await store('readwrite');
      os.put(entry);
      await txDone(tx);
    },
    async delete(id) {
      const { tx, os } = await store('readwrite');
      os.delete(id);
      await txDone(tx);
    },
  };
}
