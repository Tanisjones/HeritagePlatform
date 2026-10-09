/**
 * Alternative text to DISPLAY for a heritage image (WCAG 1.1.1): the
 * uploader's alt_text (MediaFile.alt_text), else its caption, else a generic
 * "Imagen de {title}" supplied by the caller (already translated).
 */
export interface AltSource {
  alt_text?: string | null
  caption?: string | null
}

export function mediaAlt(media: AltSource | Record<string, unknown> | null | undefined, fallback: string): string {
  const source = media as AltSource | null | undefined
  const alt = typeof source?.alt_text === 'string' ? source.alt_text.trim() : ''
  if (alt) return alt
  const caption = typeof source?.caption === 'string' ? source.caption.trim() : ''
  if (caption) return caption
  return fallback
}

/**
 * Alt for an item's `primary_image` — the API picks main_image, else the
 * first of `images` (HeritageItemSerializer.get_primary_image), so mirror that.
 */
export function primaryImageAlt(
  item: { main_image?: AltSource | null; images?: readonly AltSource[] | null } | null | undefined,
  fallback: string
): string {
  return mediaAlt(item?.main_image ?? item?.images?.[0] ?? null, fallback)
}
