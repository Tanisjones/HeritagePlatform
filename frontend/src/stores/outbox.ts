import { mediaService } from '@/services/aiAssistants';
import { defineStore } from 'pinia';
import { computed, ref, toRaw, watch } from 'vue';
import api from '@/services/api';
import { useAuthStore } from '@/stores/auth';
import { useFileUpload } from '@/composables/useFileUpload';
import { createOutboxDb, type OutboxDb } from '@/utils/outboxDb';
import {
  newOutboxId,
  ownedBy,
  replayOutbox,
  type ReplayOptions,
  type ReplayReport,
} from '@/services/contributionOutbox';
import { isTokenUsable, newClientUuid, sendContributionEntry, type SendProgress } from '@/services/contributionSender';
import type { CapturedMedia, MediaIdLists, OutboxEntry, OutboxStatus } from '@/types/contribution';

/** What the UI lists — no Blobs kept in reactive state. */
export interface OutboxSummary {
  id: string;
  title: string;
  createdAt: number;
  status: OutboxStatus;
  mediaCount: number;
  citySlug: string | null;
  lastError?: string;
}

export interface EnqueueInput {
  fields: OutboxEntry['fields'];
  media?: CapturedMedia[];
  mediaIds?: Partial<MediaIdLists>;
  citySlug: string | null;
  status?: OutboxStatus;
  lastError?: string;
  /** Idempotency key already used for a live attempt (reuse it!). */
  clientUuid?: string;
  /**
   * Who composed it, captured BEFORE the send: a 401 resets the auth store
   * before the caller's catch runs, and an ownerless entry would be
   * replayable by whoever signs in next on this device.
   */
  ownerId?: number | string | null;
}

const LOCK_NAME = 'hp-contribution-outbox';

/** POST used by both the live flow and the replay: explicit city, and no
 * anonymous retry on 401 (an expired token must not post as "nobody"). */
export function postContribution(payload: Record<string, unknown>, citySlug: string | null) {
  return api.post('/contributions/', payload, {
    params: citySlug ? { city: citySlug } : undefined,
    skipAnonymousRetry: true,
  });
}

export const useOutboxStore = defineStore('outbox', () => {
  const entries = ref<OutboxSummary[]>([]);
  const replaying = ref(false);
  const progress = ref<SendProgress | null>(null);
  const lastReport = ref<ReplayReport | null>(null);
  const persistent = ref(true);
  let db: OutboxDb | null = null;
  let installed = false;

  const auth = useAuthStore();
  const uploader = useFileUpload();

  const ownerId = (): number | string | null => auth.user?.id ?? null;
  const getDb = () => {
    if (!db) {
      db = createOutboxDb();
      persistent.value = db.persistent;
    }
    return db;
  };

  /** Mine only — another account's queued drafts on a shared device stay hidden. */
  const count = computed(() => entries.value.length);
  const needsAuth = computed(() => entries.value.some((e) => e.status === 'needs_auth'));
  const failedCount = computed(() => entries.value.filter((e) => e.status === 'failed').length);
  const uploadPercent = computed(() => uploader.progress.value);

  async function refresh() {
    try {
      const all = await getDb().getAll();
      const owner = ownerId();
      entries.value = all
        .filter((e) => ownedBy(e, owner))
        .map((e) => ({
          id: e.id,
          title: String(e.fields?.title || ''),
          createdAt: e.createdAt,
          status: e.status,
          mediaCount: e.media.length + Object.values(e.mediaIds ?? {}).reduce((n, l) => n + (l?.length ?? 0), 0),
          citySlug: e.citySlug,
          lastError: e.lastError,
        }));
    } catch (err) {
      console.error('Outbox unavailable:', err);
      entries.value = [];
    }
  }

  async function enqueue(input: EnqueueInput): Promise<OutboxEntry> {
    const now = Date.now();
    const entry: OutboxEntry = {
      id: newOutboxId(),
      createdAt: now,
      updatedAt: now,
      ownerId: input.ownerId !== undefined && input.ownerId !== null ? input.ownerId : ownerId(),
      citySlug: input.citySlug,
      clientUuid: input.clientUuid || newClientUuid(),
      // Plain copies: IndexedDB can't structured-clone Vue reactive proxies.
      // Fields are JSON by contract; media keep their Blob (never proxied).
      fields: JSON.parse(JSON.stringify(toRaw(input.fields))),
      media: (input.media ?? []).map((m) => ({ ...toRaw(m) })),
      mediaIds: {
        images: [...(input.mediaIds?.images ?? [])],
        audio: [...(input.mediaIds?.audio ?? [])],
        video: [...(input.mediaIds?.video ?? [])],
        documents: [...(input.mediaIds?.documents ?? [])],
      },
      status: input.status ?? 'pending',
      attempts: 0,
      lastError: input.lastError,
    };
    await getDb().put(entry);
    await refresh();
    return entry;
  }

  async function remove(id: string) {
    await getDb().delete(id);
    await refresh();
  }

  /**
   * Account deleted (privacy "Eliminar mi cuenta"): drop every queued draft of
   * that user from this device — their media blobs included. Other accounts'
   * drafts on a shared device stay.
   */
  async function purgeOwner(owner: number | string) {
    try {
      const all = await getDb().getAll();
      for (const e of all) {
        if (e.ownerId !== null && e.ownerId !== undefined && String(e.ownerId) === String(owner)) {
          await getDb().delete(e.id);
        }
      }
    } catch (err) {
      console.error('Outbox purge failed:', err);
    }
    await refresh();
  }

  async function runReplay(options: ReplayOptions): Promise<ReplayReport> {
    return replayOutbox(
      getDb(),
      {
        isOnline: () => typeof navigator === 'undefined' || navigator.onLine !== false,
        currentOwnerId: ownerId,
        tokenUsable: () => isTokenUsable(localStorage.getItem('token')),
        send: (entry) =>
          sendContributionEntry(entry, {
            upload: (file, kind, meta) => uploader.uploadFile(file, kind, meta),
            setAlt: (id, altText) => mediaService.update(id, { alt_text: altText }),
            post: postContribution,
            persist: (e) => getDb().put(e),
            onProgress: (p) => (progress.value = p),
          }),
      },
      options,
    );
  }

  /**
   * Send everything that's waiting. Serialised per tab (`replaying`) and across
   * tabs (Web Locks, where available) so two tabs coming back online don't
   * both post the same draft.
   */
  async function replay(options: ReplayOptions = {}): Promise<ReplayReport | null> {
    if (replaying.value) return null;
    replaying.value = true;
    try {
      const locks = typeof navigator !== 'undefined' ? navigator.locks : undefined;
      let report: ReplayReport | null;
      if (locks?.request) {
        report = await locks.request(LOCK_NAME, { ifAvailable: true }, async (lock) =>
          lock ? runReplay(options) : null,
        );
      } else {
        report = await runReplay(options);
      }
      if (report) lastReport.value = report;
      return report;
    } catch (err) {
      console.error('Outbox replay failed:', err);
      return null;
    } finally {
      replaying.value = false;
      progress.value = null;
      await refresh();
    }
  }

  /** Install the triggers once per app: start-up, `online`, tab refocus, sign-in. */
  function init() {
    if (installed || typeof window === 'undefined') return;
    installed = true;
    void refresh().then(() => {
      if (entries.value.length) void replay();
    });
    window.addEventListener('online', () => void replay());
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'visible' && entries.value.length) void replay();
    });
    // Signing (back) in — e.g. after the 15-minute access token expired — sends
    // what was parked as `needs_auth`; switching user re-filters the list.
    watch(
      () => [auth.token, auth.user?.id],
      ([token]) => {
        void refresh().then(() => {
          if (token && entries.value.length) void replay();
        });
      },
    );
  }

  return {
    entries,
    count,
    needsAuth,
    failedCount,
    replaying,
    progress,
    uploadPercent,
    lastReport,
    persistent,
    init,
    refresh,
    enqueue,
    remove,
    purgeOwner,
    replay,
  };
});
