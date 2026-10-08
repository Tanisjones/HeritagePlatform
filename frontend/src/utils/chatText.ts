/**
 * A tiny, SAFE formatter for assistant chat text (no markdown library, no
 * v-html): turns the few constructs models actually use — paragraphs, "- "
 * bullets, "1." lists, "#" headings and **bold** — into plain data the
 * template renders as elements. Anything else stays literal text.
 */
export interface Inline {
  text: string
  strong?: boolean
}

export type ChatBlock =
  | { kind: 'p'; inline: Inline[] }
  | { kind: 'h'; inline: Inline[] }
  | { kind: 'ul' | 'ol'; items: Inline[][] }

export function parseInline(text: string): Inline[] {
  const out: Inline[] = []
  const re = /\*\*([^*]+?)\*\*/g
  let last = 0
  let match: RegExpExecArray | null
  while ((match = re.exec(text))) {
    if (match.index > last) out.push({ text: text.slice(last, match.index) })
    out.push({ text: match[1] ?? '', strong: true })
    last = match.index + match[0].length
  }
  if (last < text.length) out.push({ text: text.slice(last) })
  return out.length ? out : [{ text: '' }]
}

const BULLET = /^\s*[-*•]\s+(.*)$/
const NUMBERED = /^\s*\d+[.)]\s+(.*)$/
const HEADING = /^\s*#{1,6}\s+(.*)$/

export function parseChatText(text: string): ChatBlock[] {
  const blocks: ChatBlock[] = []
  let paragraph: string[] = []
  let list: { kind: 'ul' | 'ol'; items: Inline[][] } | null = null

  const closeParagraph = () => {
    if (paragraph.length) blocks.push({ kind: 'p', inline: parseInline(paragraph.join('\n')) })
    paragraph = []
  }
  const closeList = () => {
    if (list) blocks.push(list)
    list = null
  }

  for (const line of String(text || '').split(/\r?\n/)) {
    if (!line.trim()) {
      closeParagraph()
      closeList()
      continue
    }
    const bullet = BULLET.exec(line)
    const numbered = bullet ? null : NUMBERED.exec(line)
    if (bullet || numbered) {
      const kind = bullet ? 'ul' : 'ol'
      closeParagraph()
      if (list && list.kind !== kind) closeList()
      if (!list) list = { kind, items: [] }
      list.items.push(parseInline((bullet ?? numbered)![1] ?? ''))
      continue
    }
    const heading = HEADING.exec(line)
    if (heading) {
      closeParagraph()
      closeList()
      blocks.push({ kind: 'h', inline: parseInline(heading[1] ?? '') })
      continue
    }
    closeList()
    paragraph.push(line)
  }
  closeParagraph()
  closeList()
  return blocks
}

/** Plain text out of server-sanitized HTML (preview cards show text only). */
export function htmlToText(html: string): string {
  if (!html) return ''
  if (typeof DOMParser !== 'undefined') {
    // DOMParser never runs scripts or loads resources of the parsed document.
    const doc = new DOMParser().parseFromString(html, 'text/html')
    return (doc.body.textContent || '').replace(/\s+\n/g, '\n').trim()
  }
  return html.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim()
}
