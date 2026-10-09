import { ref } from 'vue'
import api from '@/services/api'
import { sanitizeDownloadFilename } from '@/utils/download'

/**
 * Data rights (RGPD + LOPDP Ecuador): the privacy policy, "Descargar mis
 * datos" (export) and "Eliminar mi cuenta". Contract:
 *   GET  /legal/privacy/       → PrivacyPolicy (Spanish text from the server)
 *   GET  /users/me/export/     → ZIP attachment `mis-datos-<date>.zip`
 *                                (application/zip: data.json + files/), name
 *                                from Content-Disposition (sanitized)
 *   POST /users/me/delete/     {password, confirm: 'ELIMINAR'} → 204
 *        400 {password: [...]} | {confirm: [...]}
 *            | {detail, code: 'sole_study_lead' | 'owns_groups'}
 *        429 when throttled (5/hour)
 */
export interface PrivacySection {
  id: string
  title: string
  body_markdown: string
}

export interface PrivacyPolicy {
  version: string
  updated_at: string
  controller: { name: string; contact_email: string }
  sections: PrivacySection[]
}

/**
 * `updated_at` as a Date. A bare `YYYY-MM-DD` is a calendar date: parse it in
 * LOCAL time (`new Date('2026-10-01')` is UTC midnight, which shows as
 * 30 September west of Greenwich). Anything else goes through Date.
 */
export function parsePolicyDate(raw: string | null | undefined): Date | null {
  if (!raw) return null
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(raw.trim())
  const d = m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : new Date(raw)
  return isNaN(d.getTime()) ? null : d
}

/**
 * The word the user must type to confirm the deletion (server-checked). It is
 * "ELIMINAR" in every UI language (the hint says so); input is compared and
 * sent trimmed and upper-cased — the field only LOOKS upper-case (CSS).
 */
export const DELETE_CONFIRM_WORD = 'ELIMINAR'

export function normalizeConfirmWord(value: string): string {
  return value.trim().toUpperCase()
}

export const privacyService = {
  policy: () => api.get<PrivacyPolicy>('/legal/privacy/'),
  exportMyData: () => api.get<Blob>('/users/me/export/', { responseType: 'blob', skipAnonymousRetry: true }),
  deleteAccount: (payload: { password: string; confirm: string }) =>
    api.post('/users/me/delete/', payload, { skipAnonymousRetry: true }),
}

/** `attachment; filename="mis-datos-2026-10-09.json"` → the file name. */
export function filenameFromContentDisposition(header: string | null | undefined, fallback: string): string {
  if (!header) return fallback
  const star = /filename\*\s*=\s*(?:UTF-8'')?([^;]+)/i.exec(header)
  if (star?.[1]) {
    try {
      return sanitizeFilename(decodeURIComponent(star[1].trim().replace(/^"|"$/g, '')), fallback)
    } catch {
      /* fall through to the plain parameter */
    }
  }
  const plain = /filename\s*=\s*("([^"]*)"|[^;]+)/i.exec(header)
  const value = plain?.[2] ?? plain?.[1]
  return value ? sanitizeFilename(value.trim(), fallback) : fallback
}

function sanitizeFilename(value: string, fallback: string): string {
  // Never let a header pick a path: last segment, no control chars, no dots
  // in front (utils/download.ts).
  return sanitizeDownloadFilename(value) || fallback
}

/** "mis-datos-<yyyy-mm-dd>.zip" — used when the server sends no filename. */
export function defaultExportFilename(now = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  // Local date: the person's "today", not UTC's.
  return `mis-datos-${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}.zip`
}

/** Server codes that block a deletion (the session stays). */
export type DeleteBlockCode = 'sole_study_lead' | 'owns_groups'

export type DeleteAccountError =
  | { kind: 'password'; message: string }
  | { kind: 'confirm'; message: string }
  | { kind: 'blocked'; message: string; code?: DeleteBlockCode | string } // keep the session
  | { kind: 'throttled' }
  | { kind: 'generic'; message?: string }

const firstMessage = (value: unknown): string => {
  if (Array.isArray(value)) return value.map(String).filter(Boolean).join(' ')
  return typeof value === 'string' ? value : ''
}

/** Map a failed POST /users/me/delete/ to what the dialog shows. */
export function classifyDeleteError(err: unknown): DeleteAccountError {
  const e = err as { response?: { status?: number; data?: Record<string, unknown> } } | null
  const status = e?.response?.status
  const data = (e?.response?.data ?? {}) as Record<string, unknown>
  if (status === 429) return { kind: 'throttled' }
  if (status === 400) {
    if (data.password) return { kind: 'password', message: firstMessage(data.password) }
    if (data.confirm) return { kind: 'confirm', message: firstMessage(data.confirm) }
    if (typeof data.detail === 'string' && data.detail) {
      const code = typeof data.code === 'string' ? data.code : undefined
      return { kind: 'blocked', message: data.detail, code }
    }
  }
  const detail = typeof data.detail === 'string' ? data.detail : undefined
  return { kind: 'generic', message: detail }
}

/**
 * Local traces of a user on this device, besides the session itself (the auth
 * store's logout clears token/user, AI conversations, walk progress and the SW
 * caches): the queued research statements and the user's offline drafts.
 */
// 'hp_xapi_queue' = QUEUE_STORAGE_KEY in composables/useLearningTracker.ts.
export const USER_LOCAL_KEYS = ['hp_xapi_queue'] as const

export function wipeLocalUserData(storage: Pick<Storage, 'removeItem'> | null = safeLocalStorage()): void {
  if (!storage) return
  for (const key of USER_LOCAL_KEYS) {
    try {
      storage.removeItem(key)
    } catch {
      /* ignore */
    }
  }
}

function safeLocalStorage(): Storage | null {
  try {
    return typeof localStorage !== 'undefined' ? localStorage : null
  } catch {
    return null
  }
}

// One shared fetch of the policy (footer contact link + /privacidad page).
const policy = ref<PrivacyPolicy | null>(null)
const policyError = ref(false)
const policyLoading = ref(false)
let inflight: Promise<void> | null = null

export function usePrivacyPolicy() {
  async function load(force = false): Promise<void> {
    if (policy.value && !force) return
    if (inflight) return inflight
    policyLoading.value = true
    policyError.value = false
    inflight = privacyService
      .policy()
      .then((res) => {
        policy.value = res.data
      })
      .catch(() => {
        policyError.value = true
      })
      .finally(() => {
        policyLoading.value = false
        inflight = null
      })
    return inflight
  }
  return { policy, error: policyError, loading: policyLoading, load }
}

/** Test hook: forget the cached policy. */
export function resetPrivacyPolicyCache(): void {
  policy.value = null
  policyError.value = false
  policyLoading.value = false
  inflight = null
}
