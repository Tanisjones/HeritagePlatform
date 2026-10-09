/**
 * Small pure helpers shared by the learning views (V3 Fase 1B).
 */

/** Group join codes: what the backend generates (6 chars, no 0/O/1/I) fits
 * in [A-Z0-9]{4,12} (the field is max_length 12). Spaces/dashes a teacher
 * may have dictated are dropped; case does not matter (the server uppercases). */
export function normalizeJoinCode(raw: string | null | undefined): string {
  return String(raw ?? '')
    .toUpperCase()
    .replace(/[\s-]+/g, '')
}

export type JoinErrors = { code?: 'required' | 'format'; adult?: 'required' }

/** Mirrors POST /learning/groups/join/: a code, and `adult_confirmed: true`
 * (decision D-4 — adults only for now). */
export function validateJoin(code: string, adultConfirmed: boolean): JoinErrors {
  const errors: JoinErrors = {}
  const normalized = normalizeJoinCode(code)
  if (!normalized) errors.code = 'required'
  else if (!/^[A-Z0-9]{4,12}$/.test(normalized)) errors.code = 'format'
  if (adultConfirmed !== true) errors.adult = 'required'
  return errors
}

/** Localised date + time, '' for empty values. */
export function formatDateTime(iso: string | null | undefined, locale: string): string {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString(locale, { dateStyle: 'medium', timeStyle: 'short' })
}

/** ISO → value for <input type="datetime-local"> (local time, minutes). */
export function toDatetimeLocal(iso: string | Date | null | undefined): string {
  if (!iso) return ''
  const date = iso instanceof Date ? iso : new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/** <input type="datetime-local"> value → ISO string (null when empty). */
export function fromDatetimeLocal(value: string | null | undefined): string | null {
  if (!value) return null
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : date.toISOString()
}

/** "7 / 10" style score text, '' when there is nothing to score. */
export function scoreText(score: number | null | undefined, max: number | null | undefined): string {
  if (score == null || !max) return ''
  const fmt = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1))
  return `${fmt(score)} / ${fmt(max)}`
}

/** 0..100 integer, null when not computable. */
export function percent(part: number | null | undefined, whole: number | null | undefined): number | null {
  if (part == null || !whole) return null
  return Math.round((part / whole) * 100)
}
