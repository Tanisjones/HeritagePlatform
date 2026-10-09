import i18n from '@/i18n'

/**
 * extractApiError — turn an axios/DRF error into a human-readable string.
 *
 * DRF returns validation errors in a few shapes; this collapses them to the
 * first useful message, matching the ad-hoc logic that used to live inline in
 * Login/Register:
 *   - `{ "non_field_errors": ["msg"] }`  → "msg"
 *   - `{ "field": ["msg"] }`             → "msg"
 *   - `{ "detail": "msg" }`              → "msg"
 *   - `{ "field": "msg" }`               → "msg"
 * When nothing matches (e.g. a network/timeout error whose only `.message` is a
 * technical English string), returns `fallback` — defaulting to the localized
 * `common.errorGeneric` so a Spanish user never sees an English fallback.
 */
export function extractApiError(err: unknown, fallback?: string): string {
  const resolvedFallback = fallback ?? i18n.global.t('common.errorGeneric')
  const anyErr = err as { response?: { data?: unknown }; message?: string }
  const data = anyErr?.response?.data

  if (data && typeof data === 'object') {
    const record = data as Record<string, unknown>
    if (typeof record.detail === 'string') return record.detail

    // First field error, preferring non_field_errors.
    const keys = Object.keys(record)
    const ordered = keys.includes('non_field_errors')
      ? ['non_field_errors', ...keys.filter((k) => k !== 'non_field_errors')]
      : keys
    for (const key of ordered) {
      const value = record[key]
      if (Array.isArray(value) && value.length && typeof value[0] === 'string') {
        return value[0]
      }
      if (typeof value === 'string' && value) {
        return value
      }
    }
  } else if (typeof data === 'string' && data) {
    return data
  }

  // Note: we deliberately do NOT surface the raw axios `.message` ("Network
  // Error", "timeout of…") — those are untranslated technical strings.
  return resolvedFallback
}

/**
 * The first human-readable string anywhere in a DRF error body, nested
 * serializer errors included (`{ unit: { activities: ["Máximo 15…"] } }`).
 * Undefined when there is none — the caller picks its own fallback.
 */
export function firstApiMessage(err: unknown): string | undefined {
  const data = (err as { response?: { data?: unknown } } | null)?.response?.data
  const walk = (value: unknown, depth: number): string | undefined => {
    if (depth > 6 || value === null || value === undefined) return undefined
    if (typeof value === 'string') return value.trim() ? value : undefined
    if (Array.isArray(value)) {
      for (const v of value) {
        const found = walk(v, depth + 1)
        if (found) return found
      }
      return undefined
    }
    if (typeof value === 'object') {
      const record = value as Record<string, unknown>
      if (typeof record.detail === 'string' && record.detail.trim()) return record.detail
      const keys = Object.keys(record).filter((k) => k !== 'code')
      const ordered = keys.includes('non_field_errors')
        ? ['non_field_errors', ...keys.filter((k) => k !== 'non_field_errors')]
        : keys
      for (const key of ordered) {
        const found = walk(record[key], depth + 1)
        if (found) return found
      }
    }
    return undefined
  }
  // A proxy's HTML error page is not a message.
  if (typeof data === 'string' && /^\s*</.test(data)) return undefined
  return walk(data, 0)
}
