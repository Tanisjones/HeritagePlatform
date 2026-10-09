/**
 * Trigger a browser download from a Blob response (e.g. an axios blob).
 * Shared by the SCORM/route package exports and the GPX/KML route exports.
 */
export function saveBlob(data: Blob, filename: string): void {
  const url = window.URL.createObjectURL(data)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  window.URL.revokeObjectURL(url)
}

/**
 * Extract a human-readable error message from a failed blob request. When the
 * server returns an error as a Blob (responseType: 'blob'), the body must be
 * read as text; otherwise fall back to the provided default.
 */
export async function readBlobError(e: any, fallback: string): Promise<string> {
  try {
    if (e?.response?.data instanceof Blob) {
      const text = await (e.response.data as Blob).text()
      return text || fallback
    }
  } catch {
    /* keep fallback */
  }
  return fallback
}

/**
 * A server-suggested download name (Content-Disposition) made safe to hand to
 * the browser: only the last path segment, no control characters, none of
 * the characters filesystems reject (<>:"|?*), no leading dots (hidden files /
 * "..") and at most 150 characters. Null when nothing usable is left.
 */
export function sanitizeDownloadFilename(value: string | null | undefined): string | null {
  const last = (value ?? '').split(/[\\/]/).pop() ?? ''
  const clean = last
    // eslint-disable-next-line no-control-regex
    .replace(/[\u0000-\u001f\u007f-\u009f]/g, '')
    .replace(/[<>:"|?*]/g, '_')
    .trim()
    .replace(/^\.+/, '')
    .trim()
  if (!clean) return null
  if (clean.length <= 150) return clean
  const dot = clean.lastIndexOf('.')
  const ext = dot > 0 && clean.length - dot <= 10 ? clean.slice(dot) : ''
  return clean.slice(0, 150 - ext.length) + ext
}

/** Filesystem-safe slug for a download filename. */
export function slugifyFilename(value: string, fallback = 'download'): string {
  const slug = (value || '')
    .replace(/[^a-zA-Z0-9._-]+/g, '-')
    .replace(/-+/g, '-')
    .replace(/^[-.]+|[-.]+$/g, '')
  return slug || fallback
}
