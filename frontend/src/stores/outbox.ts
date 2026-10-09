import { mediaService } from '@/services/aiAssistants';
import { defineStore } from 'pinia';
import { computed, ref, toRaw, watch } from 'vue';
import api from '@/services/api';
import { useAuthStore } from '@/stores/auth';
import { useFileUpload } from '@/composables/useFileUpload';
import { createOutboxDb, type OutboxDb } from '@/utils/outboxDb';
import { imagesMissingAlt, normalizeAltText } from '@/utils/altText';
import { clearApiCache } from '@/utils/swCache';
import {
  claimable,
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
  /** Images still lacking alternative text (status needs_alt). */
  missingAlt: { localId: string; name: string }[];
}

/**
 * Per-user offline data this app keeps OUTSIDE the outbox, wiped when the
 * account is deleted (logout already clears the token, the AI conversations,
 * walk progress and every service-worker cache):
 *   offlineRoutes    — index of routes downloaded for offline use
 *                      (composables/useOfflineRoute.ts)
 *   hp_offline_area  — the area downloaded from Explore (views/ExploreView.vue)
 *   hp_xapi_queue    — queued research statements (useLearningTracker.ts)
 * Device preferences (hp_locale*, hp_city, hp_city_languages) are not
 * personal data and stay.
 */
export const DEVICE_USER_KEYS = ['offlineRoutes', 'hp_offline_area', 'hp_xapi_queue'] as const;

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
  /** Anonymous drafts on this device a signed-in user may claim (asked, never silent). */
  const unclaimed = ref<OutboxSummary[]>([]);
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
  const needsAltCount = computed(() => entries.value.filter((e) => e.status === 'needs_alt').length);
  const failedCount = computed(() => entries.value.filter((e) => e.status === 'failed').length);
  const uploadPercent = computed(() => uploader.progress.value);

  async function refresh() {
    try {
      const all = await getDb().getAll();
      const owner = ownerId();
      entries.value = all.filter((e) => ownedBy(e, owner)).map(summarize);
      unclaimed.value = all.filter((e) => claimable(e, owner)).map(summarize);
    } catch (err) {
      console.error('Outbox unavailable:', err);
      entries.value = [];
      unclaimed.value = [];
    }
  }

  function summarize(e: OutboxEntry): OutboxSummary {
    return {
      id: e.id,
      title: String(e.fields?.title || ''),
      createdAt: e.createdAt,
      status: e.status,
      mediaCount: e.media.length + Object.values(e.mediaIds ?? {}).reduce((n, l) => n + (l?.length ?? 0), 0),
      citySlug: e.citySlug,
      lastError: e.lastError,
      missingAlt: imagesMissingAlt(e.media).map((m) => ({ localId: m.localId, name: m.name })),
    };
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
   * "Son mías": the signed-in person explicitly takes over an anonymous draft
   * found on this device; it then replays under their account.
   */
  async function claim(id: string) {
    const owner = ownerId();
    if (owner === null) return;
    const entry = await getDb().get(id);
    if (!entry || !claimable(entry, owner)) return;
    await getDb().put({ ...entry, ownerId: owner, updatedAt: Date.now() });
    await refresh();
    void replay({ onlyId: id, includeFailed: true });
  }

  /**
   * Write the alt text of the images a needs_alt entry lacks (outbox panel);
   * once none is missing the entry goes back to pending and is sent.
   */
  async function setAltTexts(id: string, alts: Record<string, string>): Promise<boolean> {
    const entry = await getDb().get(id);
    if (!entry || !ownedBy(entry, ownerId())) return false;
    const media = entry.media.map((m) => {
      const alt = alts[m.localId];
      return alt !== undefined && m.kind === 'image' ? { ...m, altText: normalizeAltText(alt) } : m;
    });
    const complete = imagesMissingAlt(media).length === 0;
    await getDb().put({
      ...entry,
      media,
      status: complete && entry.status === 'needs_alt' ? 'pending' : entry.status,
      lastError: complete && entry.status === 'needs_alt' ? undefined : entry.lastError,
      updatedAt: Date.now(),
    });
    await refresh();
    if (complete) void replay({ onlyId: id, includeFailed: true });
    return complete;
  }

  /** Object URL of a queued image, so the person can see what to describe. */
  async function previewUrl(id: string, localId: string): Promise<string | null> {
    try {
      const entry = await getDb().get(id);
      const media = entry?.media.find((m) => m.localId === localId);
      if (!media || typeof URL === 'undefined' || !URL.createObjectURL) return null;
      return URL.createObjectURL(media.blob);
    } catch {
      return null;
    }
  }

  /**
   * Account deleted (privacy "Eliminar mi cuenta"): drop every queued draft of
   * that user from this device — their media blobs included — AND every
   * anonymous (owner-less) draft, which nobody can attribute safely any more,
   * plus the per-user offline caches (DEVICE_USER_KEYS, API response cache).
   * Other accounts' drafts on a shared device stay.
   */
  async function purgeOwner(owner: number | string) {
    try {
      const all = await getDb().getAll();
      for (const e of all) {
        const ownerless = e.ownerId === null || e.ownerId === undefined;
        if (ownerless || String(e.ownerId) === String(owner)) {
          await getDb().delete(e.id);
        }
      }
    } catch (err) {
      console.error('Outbox purge failed:', err);
    }
    for (const key of DEVICE_USER_KEYS) {
      try {
        localStorage.removeItem(key);
      } catch {
        /* storage unavailable */
      }
    }
    await clearApiCache();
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
  // A request that arrives while a replay runs (e.g. "Guardar y enviar" right
  // after the start-up replay) runs once that one ends instead of being lost.
  let rerun: ReplayOptions | null = null;

  async function replay(options: ReplayOptions = {}): Promise<ReplayReport | null> {
    if (replaying.value) {
      rerun = rerun
        ? { includeFailed: !!(rerun.includeFailed || options.includeFailed) }
        : options;
      return null;
    }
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
      if (rerun) {
        const next = rerun;
        rerun = null;
        void replay(next);
      }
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
    unclaimed,
    count,
    needsAuth,
    needsAltCount,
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
    claim,
    setAltTexts,
    previewUrl,
    replay,
  };
});
