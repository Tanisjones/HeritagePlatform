/**
 * Alternative text for uploaded images (WCAG 1.1.1). Every image a person
 * contributes is published, so it needs a text equivalent written by someone
 * who has seen it; the upload forms require it (MediaFile.alt_text, max 500).
 */
export const ALT_TEXT_MIN = 3
export const ALT_TEXT_MAX = 500

export function normalizeAltText(value: string | null | undefined): string {
  return (value ?? '').replace(/\s+/g, ' ').trim().slice(0, ALT_TEXT_MAX)
}

export function isAltTextValid(value: string | null | undefined): boolean {
  return normalizeAltText(value).length >= ALT_TEXT_MIN
}

/** Images in a draft whose alt text is still missing (or too short). */
export function imagesMissingAlt<T extends { kind: string; altText?: string | null }>(media: readonly T[]): T[] {
  return media.filter((m) => m.kind === 'image' && !isAltTextValid(m.altText))
}

/**
 * The server's alt-text rejection, if `data` is one: `POST /media/` with an
 * image and no alt_text, or an item/contribution whose attached image has a
 * blank alt → 400 `{alt_text: [...]}` (possibly keyed by the image field,
 * e.g. `{main_image: {alt_text: [...]}}` / `{images: [...]}`). Returns the
 * server's first message ('' when it gave none), or null if not an alt error.
 */
export function altTextServerError(data: unknown): string | null {
  const first = (value: unknown): string => {
    if (typeof value === 'string') return value
    if (Array.isArray(value)) {
      for (const v of value) {
        const msg = first(v)
        if (msg) return msg
      }
    }
    return ''
  }
  const visit = (value: unknown, depth: number): string | null => {
    if (!value || typeof value !== 'object' || depth > 3) return null
    if (Array.isArray(value)) {
      for (const v of value) {
        const found = visit(v, depth + 1)
        if (found !== null) return found
      }
      return null
    }
    const record = value as Record<string, unknown>
    if ('alt_text' in record) return first(record.alt_text)
    for (const key of ['main_image', 'images', 'media']) {
      if (key in record) {
        const nested = record[key]
        const found = visit(nested, depth + 1)
        if (found !== null) return found
        // `{images: ["…alt…"]}` — a plain message keyed by the image field.
        const msg = first(nested)
        if (msg && /alt/i.test(msg)) return msg
      }
    }
    return null
  }
  return visit(data, 0)
}
