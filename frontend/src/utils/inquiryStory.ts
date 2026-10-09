/**
 * Data-story text blocks are edited as plain text and stored as simple
 * paragraphs (`<p>`, `<br>`); the server sanitizes whatever it receives.
 */

function escapeHtml(text: string): string {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
}

/** Blank line → new paragraph; single newline → <br>. */
export function textToHtml(text: string): string {
  return text
    .replace(/\r\n?/g, '\n')
    .split(/\n\s*\n/)
    .map((p) => p.trim())
    .filter(Boolean)
    .map((p) => `<p>${escapeHtml(p).replace(/\n/g, '<br>')}</p>`)
    .join('')
}

/** The editable text of a stored block (paragraphs → blank lines). */
export function htmlToText(html: string): string {
  const marked = html
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/(p|div|h[1-6]|li|blockquote)>/gi, '\n\n')
  let text: string
  if (typeof DOMParser !== 'undefined') {
    text = new DOMParser().parseFromString(marked, 'text/html').body.textContent ?? ''
  } else {
    text = marked.replace(/<[^>]+>/g, '')
  }
  return text.replace(/\n{3,}/g, '\n\n').trim()
}

/** True when the html is only paragraphs/line breaks (editing it as text is lossless). */
export function isSimpleHtml(html: string): boolean {
  const tags = html.match(/<\/?([a-z0-9]+)[^>]*>/gi) ?? []
  return tags.every((tag) => /^<\/?(p|br)\s*\/?>$/i.test(tag))
}
