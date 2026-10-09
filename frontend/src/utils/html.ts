/**
 * Escape text for interpolation into an HTML string. Use it wherever a
 * library turns a string into markup — ECharts function formatters (their
 * return value becomes the tooltip's innerHTML), Leaflet string content —
 * whenever building a DOM node with textContent is not an option.
 */
export function escapeHtml(value: unknown): string {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

/** A plain-text DOM node for Leaflet tooltips/popups (never parsed as HTML). */
export function textElement(text: string, tag: keyof HTMLElementTagNameMap = 'span'): HTMLElement {
  const el = document.createElement(tag)
  el.textContent = text
  return el
}
