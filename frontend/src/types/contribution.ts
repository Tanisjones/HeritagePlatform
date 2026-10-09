import type { Point } from './heritage';

/**
 * Mobile contribution flow (Fase 1) — the in-progress draft and its offline
 * outbox representation. The wire contract is unchanged: these drafts end up
 * as the same `POST /contributions/` payload as `HeritageItemContribution`,
 * with the media ids gathered by uploading each captured blob to `/media/`.
 */

/** What a captured file becomes server-side (`MediaFile.file_type`). */
export type CaptureKind = 'image' | 'audio' | 'video';

/** How the file got into the draft (drives the label only). */
export type CaptureSource = 'camera' | 'gallery' | 'recording' | 'video';

export interface CapturedMedia {
  /** Local id (stable across the outbox round-trip). */
  localId: string;
  kind: CaptureKind;
  source: CaptureSource;
  /** The bytes to upload (already downscaled for images). */
  blob: Blob;
  name: string;
  mimeType: string;
  size: number;
  /** Recording length, for audio captured in the browser. */
  durationMs?: number;
  /** Server MediaFile id once uploaded — set during send so a retry skips it. */
  mediaId?: string;
  /** Images: the contributor's alternative text (required, WCAG 1.1.1). */
  altText?: string;
  /** The alt text the server already has (sent with the upload or patched). */
  altSynced?: string;
}

/** The contribution fields the quick flow collects (no media ids). */
export interface QuickContributionFields {
  title: string;
  description: string;
  heritage_type: number | null;
  heritage_category: number | null;
  parish: number | null;
  address: string;
  location: Point;
  historical_period: string;
  external_registry_url: string;
  tags: string[];
  suggested_category: string;
  /**
   * V3 Fase 2 provenance (HeritageItem.ai_assisted): set once the contributor
   * accepts any AI-proposed value. Sent only when true.
   */
  ai_assisted?: boolean;
}

/** Already-uploaded media ids (the full wizard uploads before submitting). */
export interface MediaIdLists {
  images: string[];
  audio: string[];
  video: string[];
  documents: string[];
}

/**
 * needs_alt: an image has no alternative text (entries queued before it was
 * required) — never uploaded until the person writes it in the outbox panel.
 */
export type OutboxStatus = 'pending' | 'sending' | 'needs_auth' | 'needs_alt' | 'failed';

/**
 * One contribution waiting on this device to be sent. Persisted whole in
 * IndexedDB (Blobs included), replayed when the device is back online.
 */
export interface OutboxEntry {
  id: string;
  createdAt: number;
  updatedAt: number;
  /**
   * User who composed it — never replayed under another account. `null` =
   * composed signed out (or by an older version): an anonymous draft, listed
   * only while nobody is signed in, or claimed explicitly by the person.
   */
  ownerId: number | string | null;
  /** City the contribution belongs to, sent as `?city=` on replay. */
  citySlug: string | null;
  /**
   * Idempotency key sent as `client_uuid` in the POST body. Generated once
   * when the draft is created/queued and kept across every retry, so a replay
   * after a lost response (the server created it, the client never heard)
   * returns the existing contribution (200) instead of filing a duplicate.
   * Optional only for entries queued by older app versions (filled lazily).
   */
  clientUuid?: string;
  fields: Partial<QuickContributionFields> & Record<string, unknown>;
  /** Files still to upload (or uploaded: `mediaId` set). */
  media: CapturedMedia[];
  /** Media the client had already uploaded before queueing. */
  mediaIds: MediaIdLists;
  status: OutboxStatus;
  attempts: number;
  /** Short machine-ish reason of the last failure (`network`, `auth`, or the API message). */
  lastError?: string;
}

/** "¿Dónde?" step bookkeeping, owned by the flow so it survives step changes. */
export interface WhereState {
  status: 'idle' | 'locating' | 'located' | 'failed' | 'unsupported';
  /** GPS accuracy radius (m) of the current point; null once moved by hand. */
  accuracy: number | null;
  /** The automatic GPS fix runs once per draft, not on every visit to the step. */
  autoTried: boolean;
  /** The user picked a parish by hand — stop auto-selecting. */
  parishTouched: boolean;
  /** The current parish came from the point (shown as a hint). */
  parishGuessed: boolean;
}
