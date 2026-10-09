import type { OutboxEntry } from '@/types/contribution';
import type { OutboxDb } from '@/utils/outboxDb';
import type { SendResult } from './contributionSender';
import { imagesMissingAlt } from '@/utils/altText';

/**
 * Offline outbox for contributions (Fase 1) — the queue logic, free of Vue,
 * axios and IndexedDB specifics so it's unit-testable with a fake db.
 *
 * This is the ONLY offline mechanism for contributions: the service worker's
 * Workbox background-sync route for POST /contributions/ was removed because
 *   - it could only replay the JSON POST, never the files (uploaded separately
 *     to /media/ beforehand — offline, that upload is what fails first);
 *   - it replayed the request with the Authorization header captured at
 *     queue time, i.e. a long-expired 15-minute JWT;
 *   - running both would double-submit: the SW queues the POST *and* the page
 *     sees a network error and puts the draft in this outbox.
 */

/** A `sending` entry older than this is assumed orphaned (tab closed mid-send). */
export const STALE_SENDING_MS = 2 * 60 * 1000;

export interface ReplayDeps {
  send: (entry: OutboxEntry) => Promise<SendResult>;
  isOnline: () => boolean;
  /** Current signed-in user id (null = signed out). */
  currentOwnerId: () => number | string | null;
  /** False when there's no token or it has expired — replay would only 401. */
  tokenUsable: () => boolean;
  now?: () => number;
}

export interface ReplayOptions {
  /** Retry entries the API rejected as invalid (manual "Reintentar"). */
  includeFailed?: boolean;
  /** Restrict to one entry. */
  onlyId?: string;
}

export interface ReplayReport {
  sent: number;
  failed: number;
  stopped: null | 'offline' | 'auth' | 'server';
}

export function newOutboxId(): string {
  const c = (globalThis as { crypto?: Crypto }).crypto;
  if (c?.randomUUID) return c.randomUUID();
  return `ob-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

const isOwnerless = (entry: OutboxEntry) => entry.ownerId === null || entry.ownerId === undefined;

/**
 * Entries the given user may see/replay. An owner-less (anonymous) draft is
 * NEVER attributed to whoever signs in on the device: it belongs to the
 * signed-out view only, until someone claims it explicitly (`claimable`).
 */
export function ownedBy(entry: OutboxEntry, ownerId: number | string | null): boolean {
  if (ownerId === null || ownerId === undefined) return isOwnerless(entry);
  return !isOwnerless(entry) && String(entry.ownerId) === String(ownerId);
}

/** Anonymous drafts a signed-in user may be ASKED to claim (never silently). */
export function claimable(entry: OutboxEntry, ownerId: number | string | null): boolean {
  return ownerId !== null && ownerId !== undefined && isOwnerless(entry);
}

export async function replayOutbox(db: OutboxDb, deps: ReplayDeps, options: ReplayOptions = {}): Promise<ReplayReport> {
  const now = deps.now ?? Date.now;
  const report: ReplayReport = { sent: 0, failed: 0, stopped: null };
  if (!deps.isOnline()) {
    report.stopped = 'offline';
    return report;
  }

  const owner = deps.currentOwnerId();
  const entries = (await db.getAll()).filter((e) => ownedBy(e, owner));

  for (const entry of entries) {
    if (options.onlyId && entry.id !== options.onlyId) continue;
    if (entry.status === 'failed' && !options.includeFailed) continue;
    if (entry.status === 'sending' && now() - entry.updatedAt < STALE_SENDING_MS) continue;

    if (imagesMissingAlt(entry.media).length) {
      // Queued without alt text (older version): never upload it like that.
      if (entry.status !== 'needs_alt') {
        await db.put({ ...entry, status: 'needs_alt', lastError: 'needs_alt', updatedAt: now() });
      }
      report.failed += 1;
      continue;
    }

    if (!deps.tokenUsable()) {
      // Don't burn the attempt on a certain 401 (which would also make the
      // API client drop the token): park everything until the user signs in.
      if (entry.status !== 'needs_auth') {
        await db.put({ ...entry, status: 'needs_auth', lastError: 'auth', updatedAt: now() });
      }
      report.stopped = 'auth';
      continue;
    }

    const working: OutboxEntry = { ...entry, status: 'sending', attempts: entry.attempts + 1, updatedAt: now() };
    await db.put(working);

    const result = await deps.send(working);
    if (result.ok) {
      await db.delete(working.id);
      report.sent += 1;
      continue;
    }

    // `working.media` carries any media ids uploaded before the failure.
    const base = { ...working, updatedAt: now() };
    if (result.reason === 'network') {
      await db.put({ ...base, status: 'pending', lastError: 'network' });
      report.stopped = 'offline';
      break;
    }
    if (result.reason === 'auth') {
      await db.put({ ...base, status: 'needs_auth', lastError: 'auth' });
      report.stopped = 'auth';
      break;
    }
    if (result.reason === 'needs_alt') {
      await db.put({ ...base, status: 'needs_alt', lastError: 'needs_alt' });
      report.failed += 1;
      continue;
    }
    if (result.reason === 'invalid') {
      await db.put({ ...base, status: 'failed', lastError: result.message || 'invalid' });
      report.failed += 1;
      continue;
    }
    await db.put({ ...base, status: 'pending', lastError: result.message || 'server' });
    report.stopped = 'server';
    break;
  }
  return report;
}
