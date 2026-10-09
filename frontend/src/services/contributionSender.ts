import { altTextServerError, imagesMissingAlt, isAltTextValid as isAltValid, normalizeAltText } from '@/utils/altText';
import type { CaptureKind, CapturedMedia, MediaIdLists, OutboxEntry } from '@/types/contribution';

/**
 * The one send pipeline for a contribution draft (Fase 1), used both by the
 * live "Enviar" and by the offline outbox replay:
 *
 *   1. upload every captured file that has no server id yet (`POST /media/`),
 *      recording each id on the entry as it lands — so a retry after a
 *      mid-way failure only uploads what's missing;
 *   2. `POST /contributions/?city=<entry city>` with all the media ids.
 *
 * The city travels as `?city=` (which the API ranks above `X-City`) so a
 * replay that happens while the user browses another city still files the
 * contribution where it was composed.
 *
 * I/O is injected; this module has no axios/XHR/Vue imports.
 */

export type SendFailure = 'network' | 'auth' | 'invalid' | 'server' | 'needs_alt';

export type SendResult =
  | { ok: true; data: unknown }
  | { ok: false; reason: SendFailure; message?: string; error: unknown };

export interface SendProgress {
  phase: 'upload' | 'post';
  /** 1-based index of the file being uploaded. */
  index: number;
  total: number;
}

export interface UploadMeta {
  /** Alternative text of an image (MediaFile.alt_text). */
  altText?: string;
  /**
   * `provisional=true`: the ONLY image upload allowed without alt text — the
   * photo AI assist uploads before the contributor writes it. The alt is
   * PATCHed before the contribution is sent (the server checks it then).
   */
  provisional?: boolean;
}

export interface SenderDeps {
  upload: (file: File, kind: CaptureKind, meta?: UploadMeta) => Promise<string>;
  /**
   * Set an already uploaded image's alt text (PATCH /media/<id>/) — for images
   * uploaded before the contributor wrote it (the photo AI assist uploads early).
   */
  setAlt?: (mediaId: string, altText: string) => Promise<unknown>;
  post: (payload: Record<string, unknown>, citySlug: string | null) => Promise<{ data: unknown }>;
  /** Persist partial progress (uploaded media ids) — the outbox passes its db.put. */
  persist?: (entry: OutboxEntry) => Promise<void>;
  onProgress?: (progress: SendProgress) => void;
}

/**
 * Map a failure to what the caller should do with the draft:
 *   network   → keep it, retry when back online
 *   auth      → keep it, retry after the user signs in again (expired JWT)
 *   needs_alt → an image lacks its alternative text (client check, or the
 *               API's 400 `{alt_text: [...]}`): needs the user to write it
 *   invalid   → the API rejected the data (400/413/422): needs the user
 *   server    → transient (5xx/429/408): keep it, retry later
 */
export function classifySendError(err: unknown): SendFailure {
  const e = err as { response?: { status?: number; data?: unknown }; code?: string } | null;
  const status = e?.response?.status;
  if (!status) return 'network'; // no response at all: offline, DNS, timeout, aborted
  if (status === 401) return 'auth';
  if (status === 400 && altTextServerError(e?.response?.data) !== null) return 'needs_alt';
  if (status === 400 || status === 413 || status === 422 || status === 403) return 'invalid';
  return 'server';
}

/**
 * What the full-mode wizard does when its live POST fails:
 *   offline → park the draft in the outbox, "se sincronizará automáticamente"
 *   session → park it as needs_auth and show the session-expired state (a
 *             401 is NOT a connection problem — saying so would be false)
 *   other   → keep the form, show the error
 * A cancelled request (ERR_CANCELED) is not "offline".
 */
export function classifyLiveSubmitError(err: unknown): 'offline' | 'session' | 'other' {
  const e = err as { response?: { status?: number }; code?: string } | null;
  if (e?.response?.status === 401) return 'session';
  if (!e?.response && e?.code !== 'ERR_CANCELED') return 'offline';
  return 'other';
}

/** First human-readable message out of a DRF error body, if any. */
export function extractSendMessage(err: unknown): string | undefined {
  const data = (err as { response?: { data?: unknown } })?.response?.data;
  if (!data) return undefined;
  if (typeof data === 'string') return data.slice(0, 300);
  if (typeof data === 'object') {
    const rec = data as Record<string, unknown>;
    if (typeof rec.detail === 'string') return rec.detail;
    for (const [field, value] of Object.entries(rec)) {
      const first = Array.isArray(value) ? value[0] : value;
      if (typeof first === 'string') return `${field}: ${first}`;
    }
  }
  return undefined;
}

const KIND_TO_LIST: Record<CaptureKind, keyof MediaIdLists> = {
  image: 'images',
  audio: 'audio',
  video: 'video',
};

/** The `POST /contributions/` body for an entry (fields + every media id). */
export function buildContributionPayload(entry: OutboxEntry): Record<string, unknown> {
  const payload: Record<string, unknown> = { ...entry.fields };
  const lists: MediaIdLists = {
    images: [...(entry.mediaIds?.images ?? [])],
    audio: [...(entry.mediaIds?.audio ?? [])],
    video: [...(entry.mediaIds?.video ?? [])],
    documents: [...(entry.mediaIds?.documents ?? [])],
  };
  for (const m of entry.media) {
    if (m.mediaId) lists[KIND_TO_LIST[m.kind]].push(m.mediaId);
  }
  Object.assign(payload, lists);
  if (entry.clientUuid) payload.client_uuid = entry.clientUuid;
  if (Array.isArray(payload.tags) && !payload.tags.length) delete payload.tags;
  // Provenance travels only when the contributor accepted AI-written text.
  if (payload.ai_assisted !== true) delete payload.ai_assisted;
  if (typeof payload.suggested_category === 'string' && !payload.suggested_category.trim()) {
    delete payload.suggested_category;
  }
  return payload;
}

/** A fresh idempotency key for `client_uuid`. */
export function newClientUuid(): string {
  const c = (globalThis as { crypto?: Crypto }).crypto;
  if (c?.randomUUID) return c.randomUUID();
  // RFC 4122 v4 shape from Math.random (non-secure contexts only).
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (ch) => {
    const r = (Math.random() * 16) | 0;
    return (ch === 'x' ? r : (r & 0x3) | 0x8).toString(16);
  });
}

/**
 * Upload what's missing, then POST. The API answers 201 for a new
 * contribution and 200 when it already has one with this `client_uuid` from
 * the same user (a retry after a lost response) — both are success.
 */
export async function sendContributionEntry(entry: OutboxEntry, deps: SenderDeps): Promise<SendResult> {
  // Never upload (or attach) an image without its alternative text — e.g. an
  // outbox entry queued by an older version, before alt text was required.
  if (imagesMissingAlt(entry.media).length) {
    return { ok: false, reason: 'needs_alt', message: 'needs_alt', error: null };
  }
  const pending = entry.media.filter((m) => !m.mediaId);
  let index = 0;
  try {
    if (!entry.clientUuid) {
      // Entry queued by an older version: pin a key now, before the first
      // POST. It's set on the entry object itself, which the outbox persists
      // after every attempt (and after each upload), so retries reuse it.
      entry.clientUuid = newClientUuid();
    }
    for (const media of pending) {
      index += 1;
      deps.onProgress?.({ phase: 'upload', index, total: pending.length });
      const file = media.blob instanceof File
        ? media.blob
        : new File([media.blob], media.name, { type: media.mimeType || media.blob.type });
      const altText = media.kind === 'image' ? normalizeAltText(media.altText) : '';
      media.mediaId = await deps.upload(file, media.kind, altText ? { altText } : undefined);
      if (altText) media.altSynced = altText;
      entry.updatedAt = Date.now();
      await deps.persist?.(entry);
    }
    // Images uploaded earlier (AI assist) get the alt text written since.
    if (deps.setAlt) {
      for (const media of entry.media) {
        const altText = media.kind === 'image' ? normalizeAltText(media.altText) : '';
        if (!media.mediaId || !altText || media.altSynced === altText) continue;
        await deps.setAlt(media.mediaId, altText);
        media.altSynced = altText;
        entry.updatedAt = Date.now();
        await deps.persist?.(entry);
      }
    }
    deps.onProgress?.({ phase: 'post', index: pending.length, total: pending.length });
    const res = await deps.post(buildContributionPayload(entry), entry.citySlug);
    return { ok: true, data: res.data };
  } catch (error) {
    return { ok: false, reason: classifySendError(error), message: extractSendMessage(error), error };
  }
}

/**
 * Client-side JWT expiry check (no signature verification — it only decides
 * whether a replay is worth attempting). Undecodable tokens count as usable:
 * the server is the authority, a 401 then flags the entry `needs_auth`.
 */
export function isTokenUsable(token: string | null | undefined, nowMs = Date.now(), skewSeconds = 30): boolean {
  if (!token) return false;
  const part = token.split('.')[1];
  if (!part) return true;
  try {
    const json = atob(part.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(part.length / 4) * 4, '='));
    const exp = JSON.parse(json)?.exp;
    if (typeof exp !== 'number') return true;
    return exp * 1000 > nowMs + skewSeconds * 1000;
  } catch {
    return true;
  }
}

/** The photo assist accepts at most this many images. */
export const MAX_AI_IMAGES = 4;

/**
 * Upload the draft's photos early (V3 Fase 2 "Rellenar con IA a partir de la
 * foto" needs server ids before the contribution exists). Each id is written
 * onto the SAME media object the draft holds, so the later send — live or an
 * outbox replay — sees `mediaId` and skips it: nothing is uploaded twice.
 * `onUploaded` reports every new upload (the flow tracks them so it can
 * delete the ones the draft later drops). Resolves the ids of the first
 * MAX_AI_IMAGES photos.
 */
export async function uploadDraftImages(
  media: CapturedMedia[],
  upload: SenderDeps['upload'],
  max = MAX_AI_IMAGES,
  onUploaded?: (media: CapturedMedia, id: string) => void,
): Promise<string[]> {
  const images = media.filter((m) => m.kind === 'image').slice(0, max);
  for (const m of images) {
    if (m.mediaId) continue;
    const file = m.blob instanceof File ? m.blob : new File([m.blob], m.name, { type: m.mimeType || m.blob.type });
    // The ONE provisional upload: the photo assist runs before the alt is
    // written (it is PATCHed before the send). Send it when already there.
    const altText = normalizeAltText(m.altText);
    const id = await upload(file, 'image', isAltValid(altText) ? { altText } : { provisional: true });
    m.mediaId = id;
    onUploaded?.(m, id);
  }
  return images.map((m) => m.mediaId).filter((id): id is string => !!id);
}

/**
 * Copy the server ids a send recorded on its snapshot back onto the draft's
 * own media (matched by localId), so a retry after a failed POST never
 * uploads a file again. Returns the media that just got an id.
 */
export function syncMediaIds(from: CapturedMedia[], to: CapturedMedia[]): CapturedMedia[] {
  const byLocal = new Map(from.filter((m) => m.mediaId).map((m) => [m.localId, m.mediaId!]));
  const synced: CapturedMedia[] = [];
  for (const m of to) {
    const id = byLocal.get(m.localId);
    if (id && m.mediaId !== id) {
      m.mediaId = id;
      synced.push(m);
    }
  }
  return synced;
}

/**
 * Server media uploaded for a draft but not attached to any contribution yet
 * (mediaId → localId). The quick flow deletes an entry's file when the draft
 * drops that capture (removed, draft reset or discarded) and forgets the
 * entry once a send or the outbox takes the file over.
 */
export class UnsentUploads {
  private readonly ids = new Map<string, string>();

  add(mediaId: string, localId: string): void {
    this.ids.set(mediaId, localId);
  }

  get size(): number {
    return this.ids.size;
  }

  /** The files whose capture is no longer in the draft (and forget them). */
  takeOrphans(draft: CapturedMedia[]): string[] {
    const present = new Set(draft.map((m) => m.localId));
    const out: string[] = [];
    for (const [mediaId, localId] of this.ids) {
      if (!present.has(localId)) {
        out.push(mediaId);
        this.ids.delete(mediaId);
      }
    }
    return out;
  }

  /** A send / the outbox now owns these files: never delete them. */
  release(mediaIds: Iterable<string>): void {
    for (const id of mediaIds) this.ids.delete(id);
  }

  /** Everything still unsent (and forget it) — the draft is being discarded. */
  takeAll(): string[] {
    const out = [...this.ids.keys()];
    this.ids.clear();
    return out;
  }
}
