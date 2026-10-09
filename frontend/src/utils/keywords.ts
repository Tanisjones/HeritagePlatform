/**
 * Normalize LOM keywords into a clean list. The API sends them as one
 * comma-separated string (LOMGeneral.keywords is a TextField); arrays are
 * accepted too so callers never crash on either shape.
 */
export function splitKeywords(value: unknown): string[] {
  const parts = Array.isArray(value) ? value : typeof value === 'string' ? value.split(',') : []
  return parts
    .filter((part): part is string => typeof part === 'string')
    .map((part) => part.trim())
    .filter(Boolean)
}
