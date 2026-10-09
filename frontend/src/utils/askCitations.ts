/**
 * Citation markers of "Pregúntale al patrimonio". The model writes
 * `[[item:<uuid>]]` inline; the server sends the ids it VERIFIED (published
 * items of the city) as a final `citations` event. Rendering rules:
 *
 *   - a marker becomes a link only when its id is in that verified list;
 *   - any other marker (unknown id, draft item, malformed) is dropped;
 *   - before the list arrives (still streaming) every marker is hidden, and
 *     so is a marker still being typed at the end of the text ("[[ite…").
 *
 * Pure functions (no Vue) so the rules are unit-tested.
 */
import type { AskCitation } from '@/types/askHeritage'

/** Anything shaped like a marker (ids are validated against the list, not here). */
const MARKER_RE = /\[\[item:([^\]\s]{0,64})\]\]/gi
const FULL_PREFIX = '[[item:'
const ID_CHARS = /^[0-9a-fA-F-]*$/

export type AnswerSegment =
  | { kind: 'text'; text: string }
  | { kind: 'cite'; id: string; title: string; n: number }

/**
 * Drop an incomplete marker at the very end of a text that is still
 * streaming: "…del siglo XVIII [[item:3fa8" → "…del siglo XVIII ".
 */
export function hidePartialMarker(text: string): string {
  const start = text.lastIndexOf('[')
  if (start === -1) return text
  // "[[" begins a marker: look from the first bracket of a trailing pair.
  const from = start > 0 && text[start - 1] === '[' ? start - 1 : start
  const tail = text.slice(from)
  if (tail.includes(']]')) return text // complete (or not a marker at all)
  // A prefix of "[[item:" …
  if (FULL_PREFIX.startsWith(tail.toLowerCase())) return text.slice(0, from)
  // … or "[[item:" + id characters + at most one closing bracket.
  if (tail.toLowerCase().startsWith(FULL_PREFIX)) {
    const rest = tail.slice(FULL_PREFIX.length).replace(/\]$/, '')
    if (ID_CHARS.test(rest) && rest.length <= 36) return text.slice(0, from)
  }
  return text
}

/** id (lower-case) → {title, n} for the verified citations, in their order. */
function indexCitations(citations: AskCitation[] | null | undefined) {
  const map = new Map<string, { title: string; n: number }>()
  for (const c of citations ?? []) {
    const id = String(c.id).toLowerCase()
    if (!map.has(id)) map.set(id, { title: c.title, n: map.size + 1 })
  }
  return map
}

const PUNCT_START = /^[.,;:!?)\]»”]/

/**
 * Split a (fragment of) answer text into text and citation segments.
 * `citations` null → every marker is dropped (not verified yet).
 */
export function splitCitations(text: string, citations: AskCitation[] | null | undefined): AnswerSegment[] {
  const known = indexCitations(citations)
  const out: AnswerSegment[] = []
  const pushText = (value: string) => {
    if (!value) return
    const last = out[out.length - 1]
    if (last && last.kind === 'text') last.text += value
    else out.push({ kind: 'text', text: value })
  }
  let last = 0
  MARKER_RE.lastIndex = 0
  let match: RegExpExecArray | null
  while ((match = MARKER_RE.exec(text))) {
    pushText(text.slice(last, match.index))
    last = match.index + match[0].length
    const hit = known.get((match[1] ?? '').toLowerCase())
    if (hit) {
      out.push({ kind: 'cite', id: (match[1] ?? '').toLowerCase(), title: hit.title, n: hit.n })
    } else {
      // Dropped marker: don't leave "texto ." behind.
      const prev = out[out.length - 1]
      if (prev?.kind === 'text' && PUNCT_START.test(text.slice(last))) prev.text = prev.text.replace(/[ \t]+$/, '')
    }
  }
  pushText(text.slice(last))
  return out
}

/** What may be shown of a turn right now. */
export function visibleAnswer(text: string, streaming: boolean): string {
  return streaming ? hidePartialMarker(text) : text
}

/** Plain text of an answer (markers → cited titles, or dropped) for screen readers / copy. */
export function answerPlainText(text: string, citations: AskCitation[] | null | undefined): string {
  return splitCitations(text, citations)
    .map((s) => (s.kind === 'text' ? s.text : s.title))
    .join('')
    .replace(/\*\*([^*]+?)\*\*/g, '$1')
    .trim()
}

/** The verified citations that the text actually references, in citation order. */
export function citedItems(citations: AskCitation[] | null | undefined): AskCitation[] {
  const seen = new Set<string>()
  const out: AskCitation[] = []
  for (const c of citations ?? []) {
    const id = String(c.id).toLowerCase()
    if (seen.has(id)) continue
    seen.add(id)
    out.push({ id, title: c.title })
  }
  return out
}
