import { parseChatText, type ChatBlock, type Inline } from '@/utils/chatText'

/**
 * Markdown from the server (privacy policy sections) rendered WITHOUT v-html:
 * the chat parser's blocks (paragraphs, lists, headings, **bold**) plus
 * [text](url) links, only for http(s) and mailto URLs. Anything else stays
 * literal text, so the worst a hostile string can do is look odd.
 */
export interface MdSegment extends Inline {
  href?: string
}

export type MdBlock =
  | { kind: 'p' | 'h'; inline: MdSegment[] }
  | { kind: 'ul' | 'ol'; items: MdSegment[][] }

const LINK = /\[([^\]\n]+)\]\(([^)\s]+)\)/g

export function safeHref(url: string): string | null {
  const trimmed = url.trim()
  if (/^mailto:[^\s@]+@[^\s@]+$/i.test(trimmed)) return trimmed
  try {
    const parsed = new URL(trimmed)
    return parsed.protocol === 'https:' || parsed.protocol === 'http:' ? parsed.href : null
  } catch {
    return null
  }
}

export function splitLinks(segment: Inline): MdSegment[] {
  const out: MdSegment[] = []
  let last = 0
  let match: RegExpExecArray | null
  LINK.lastIndex = 0
  while ((match = LINK.exec(segment.text))) {
    const href = safeHref(match[2] ?? '')
    if (!href) continue
    if (match.index > last) out.push({ ...segment, text: segment.text.slice(last, match.index) })
    out.push({ ...segment, text: match[1] ?? '', href })
    last = match.index + match[0].length
  }
  if (last < segment.text.length) out.push({ ...segment, text: segment.text.slice(last) })
  return out.length ? out : [segment]
}

const linkify = (inline: Inline[]): MdSegment[] => inline.flatMap(splitLinks)

export function parseSafeMarkdown(text: string): MdBlock[] {
  return parseChatText(text).map((b: ChatBlock): MdBlock => {
    if ('items' in b) return { kind: b.kind, items: b.items.map(linkify) }
    return { kind: b.kind, inline: linkify(b.inline) }
  })
}
