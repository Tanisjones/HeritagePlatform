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
