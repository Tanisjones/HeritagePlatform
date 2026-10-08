import { computed, ref, watch, type Ref } from 'vue'
import { unitDesignerService } from '@/services/aiAssistants'
import { isAbortError, type SSEMessage } from '@/services/aiStream'
import { resolveAiError, resolveAiStreamError } from '@/composables/useAiError'
import { useAIAvailability } from '@/services/aiAvailability'
import { htmlToText } from '@/utils/chatText'
import type {
  DesignerCreateResponse,
  DesignerProposal,
  DesignerUnit,
  DesignerWireMessage,
} from '@/types/ai'

/**
 * The unit-designer chat as a small state machine (V3 Fase 2):
 *
 *   idle ──send──▶ streaming ──(done | error | stop)──▶ idle ──create──▶ creating ──▶ idle
 *
 * While streaming, `delta` events append to the assistant turn, `status`
 * events add a tool chip ("Buscando fichas…"), a `proposal` attaches the
 * validated unit to that turn, `error` marks it failed (typed, via
 * useAiError). "Pedir cambios" is just the next `send`: every assistant turn
 * that carried a proposal is sent back with the proposal's essence, so the
 * model edits ITS unit instead of starting over.
 *
 * The conversation is kept in sessionStorage per city (the catalogue the
 * model grounds on is the city's), so a reload doesn't lose it.
 */

export interface DesignerChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  /** Tool names reported by `status` events, in order. */
  statuses: string[]
  proposal: DesignerProposal | null
  /** i18n key of a typed failure (kept as a key so it re-renders on locale change). */
  errorKey: string | null
  /** Still receiving. */
  pending: boolean
  /** Stopped by the user (or by a reload mid-stream). */
  interrupted: boolean
}

export interface DesignerDeps {
  chat: typeof unitDesignerService.chat
  create: (unit: DesignerUnit, citySlug?: string | null) => Promise<DesignerCreateResponse>
  storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'> | null
}

export type DesignerPhase = 'idle' | 'streaming' | 'creating'

/** What screen readers hear (aria-live): a key, or the finished reply text. */
export interface DesignerAnnouncement {
  key?: string
  text?: string
}

export const DESIGNER_STORAGE_PREFIX = 'hp_unit_designer:'
const MAX_MESSAGES = 20
const MAX_MESSAGE_CHARS = 6000
const MAX_TOTAL_CHARS = 28000
export const PROPOSAL_MARKER = '[Propuesta mostrada al docente]'

/** i18n key for a tool-use status chip (plain Spanish in the UI). */
export function statusKey(tool: string): string {
  const known = ['search_heritage', 'get_heritage', 'list_routes', 'search_curriculum', 'invalid_proposal', 'max_rounds']
  return known.includes(tool) ? `ai.designer.status.${tool}` : 'ai.designer.status.working'
}

/**
 * The proposal as the model needs to see it again on "Pedir cambios": the
 * unit with ids (so it keeps the same items/routes), instructions trimmed and
 * questions reduced to their prompts — bounded to fit one message.
 */
export function proposalEssence(proposal: DesignerProposal): string {
  const u = proposal.unit
  const essence = {
    title: u.title,
    summary: u.summary,
    subject: u.subject,
    grade_level: u.grade_level,
    estimated_total_minutes: u.estimated_total_minutes,
    objectives: u.objectives,
    activities: u.activities.map((a) => ({
      title: a.title,
      activity_type: a.activity_type,
      kind: a.kind,
      duration_minutes: a.duration_minutes,
      heritage_item_id: a.heritage_item_id,
      heritage_item_title: a.heritage_item_title,
      route_id: a.route_id,
      route_title: a.route_title,
      instructions: htmlToText(a.instructions).slice(0, 300),
      questions: a.questions.map((q) => q.prompt),
    })),
  }
  return `${PROPOSAL_MARKER}\n${JSON.stringify(essence)}`.slice(0, MAX_MESSAGE_CHARS)
}

/** The `messages[]` the API takes: bounded, empty turns dropped, proposals summarised. */
export function buildHistory(messages: DesignerChatMessage[]): DesignerWireMessage[] {
  const wire: DesignerWireMessage[] = []
  for (const m of messages) {
    if (m.role === 'user') {
      if (m.content.trim()) wire.push({ role: 'user', content: m.content.slice(0, MAX_MESSAGE_CHARS) })
      continue
    }
    const parts = [m.content.trim()]
    if (m.proposal) parts.push(proposalEssence(m.proposal))
    const content = parts.filter(Boolean).join('\n\n')
    if (content) wire.push({ role: 'assistant', content: content.slice(0, MAX_MESSAGE_CHARS) })
  }
  let bounded = wire.slice(-MAX_MESSAGES)
  const total = (list: DesignerWireMessage[]) => list.reduce((n, m) => n + m.content.length, 0)
  while (bounded.length > 1 && total(bounded) > MAX_TOTAL_CHARS) bounded = bounded.slice(1)
  // The server wants the conversation to start sensibly; a leading assistant
  // turn (left over after trimming) is harmless but pointless.
  while (bounded.length > 1 && bounded[0]?.role === 'assistant') bounded = bounded.slice(1)
  return bounded
}

let seq = 0
const newId = () => `m${Date.now().toString(36)}${(seq++).toString(36)}`

function defaultStorage(): DesignerDeps['storage'] {
  try {
    return typeof sessionStorage !== 'undefined' ? sessionStorage : null
  } catch {
    return null
  }
}

interface Persisted {
  v: 1
  messages: DesignerChatMessage[]
  createdPlanId: string | null
}

export function useUnitDesigner(
  citySlug: Ref<string | null>,
  language: Ref<string>,
  deps: Partial<DesignerDeps> = {},
) {
  const chat = deps.chat ?? unitDesignerService.chat
  const create = deps.create ?? unitDesignerService.create
  const storage = deps.storage === undefined ? defaultStorage() : deps.storage
  const { markUnavailable } = useAIAvailability()

  const messages = ref<DesignerChatMessage[]>([])
  const phase = ref<DesignerPhase>('idle')
  const createdPlanId = ref<string | null>(null)
  const announcement = ref<DesignerAnnouncement>({})
  let controller: AbortController | null = null

  const storageKey = () => `${DESIGNER_STORAGE_PREFIX}${citySlug.value || 'default'}`

  function load() {
    messages.value = []
    createdPlanId.value = null
    if (!storage) return
    try {
      const raw = storage.getItem(storageKey())
      if (!raw) return
      const data = JSON.parse(raw) as Persisted
      if (data?.v !== 1 || !Array.isArray(data.messages)) return
      // A turn that was mid-stream when the page went away won't resume.
      messages.value = data.messages.map((m) => (m.pending ? { ...m, pending: false, interrupted: true } : m))
      createdPlanId.value = data.createdPlanId ?? null
    } catch {
      /* corrupt or blocked storage: start fresh */
    }
  }

  function persist() {
    if (!storage) return
    try {
      if (!messages.value.length && !createdPlanId.value) storage.removeItem(storageKey())
      else
        storage.setItem(
          storageKey(),
          JSON.stringify({ v: 1, messages: messages.value, createdPlanId: createdPlanId.value } satisfies Persisted),
        )
    } catch {
      /* quota / private mode: the chat still works, it just won't survive a reload */
    }
  }

  load()
  watch(citySlug, () => {
    stop()
    load()
  })
  watch([messages, createdPlanId], persist, { deep: true })

  const lastAssistant = computed(() => [...messages.value].reverse().find((m) => m.role === 'assistant') ?? null)
  const latestProposal = computed<DesignerProposal | null>(
    () => [...messages.value].reverse().find((m) => m.proposal)?.proposal ?? null,
  )
  const streaming = computed(() => phase.value === 'streaming')
  /** The tool the model is using right now (chip next to the typing indicator). */
  const liveStatus = computed(() => {
    const m = lastAssistant.value
    return m?.pending && m.statuses.length ? m.statuses[m.statuses.length - 1]! : null
  })

  async function send(text: string): Promise<void> {
    const content = text.trim()
    if (!content || phase.value !== 'idle') return
    messages.value.push({
      id: newId(), role: 'user', content, statuses: [], proposal: null, errorKey: null, pending: false, interrupted: false,
    })
    const history = buildHistory(messages.value)
    messages.value.push({
      id: newId(), role: 'assistant', content: '', statuses: [], proposal: null, errorKey: null, pending: true, interrupted: false,
    })
    // Mutate through the reactive array so every change re-renders.
    const turn = messages.value[messages.value.length - 1]!
    phase.value = 'streaming'
    announcement.value = { key: 'ai.designer.thinking' }
    controller = new AbortController()
    let finished = false

    const onEvent = (message: SSEMessage) => {
      const data = (message.data ?? {}) as Record<string, unknown>
      switch (message.event) {
        case 'delta':
          turn.content += typeof data.text === 'string' ? data.text : ''
          break
        case 'status': {
          const tool = typeof data.text === 'string' ? data.text : ''
          turn.statuses.push(tool)
          announcement.value = { key: statusKey(tool) }
          break
        }
        case 'proposal':
          if (data.unit && typeof data.unit === 'object') {
            turn.proposal = {
              unit: data.unit as DesignerUnit,
              warnings: Array.isArray(data.warnings) ? (data.warnings as string[]) : [],
            }
            createdPlanId.value = null
          }
          break
        case 'error': {
          const { key, unavailable } = resolveAiStreamError(data)
          turn.errorKey = key
          if (unavailable) markUnavailable()
          finished = true
          break
        }
        case 'done':
          finished = true
          break
      }
    }

    try {
      await chat({ messages: history, language: language.value || 'es' }, {
        citySlug: citySlug.value,
        signal: controller.signal,
        onEvent,
      })
      // The stream closed without `done`/`error` (proxy cut, server restart).
      if (!finished && !turn.errorKey) turn.errorKey = 'ai.designer.errors.incomplete'
    } catch (err) {
      if (isAbortError(err)) turn.interrupted = true
      else {
        const { key, unavailable } = resolveAiError(err)
        turn.errorKey = key
        if (unavailable) markUnavailable()
      }
    } finally {
      turn.pending = false
      controller = null
      phase.value = 'idle'
      announcement.value = turn.errorKey
        ? { key: turn.errorKey }
        : turn.interrupted
          ? { key: 'ai.designer.stopped' }
          : turn.proposal
            ? { text: turn.content ? `${turn.content}\n` : '', key: 'ai.designer.proposalReady' }
            : { text: turn.content }
    }
  }

  /** "Detener": abort the stream; the partial text stays, marked as stopped. */
  function stop() {
    controller?.abort()
  }

  /** Retry the last user message after a failure / stop (drops that failed turn). */
  async function retry(): Promise<void> {
    if (phase.value !== 'idle') return
    const last = messages.value[messages.value.length - 1]
    if (!last || last.role !== 'assistant' || (!last.errorKey && !last.interrupted)) return
    messages.value.pop()
    const user = messages.value.pop()
    if (user?.role === 'user') await send(user.content)
  }

  /**
   * "Crear borrador": the server re-validates the unit and saves a DRAFT plan
   * (ai_assisted). Resolves the response; rethrows API errors for the view.
   */
  async function createDraft(): Promise<DesignerCreateResponse | null> {
    const proposal = latestProposal.value
    if (!proposal || phase.value !== 'idle') return null
    phase.value = 'creating'
    try {
      const res = await create(proposal.unit, citySlug.value)
      createdPlanId.value = res.id
      return res
    } finally {
      phase.value = 'idle'
    }
  }

  /** "Nueva conversación". */
  function reset() {
    stop()
    messages.value = []
    createdPlanId.value = null
    announcement.value = {}
  }

  return {
    messages,
    phase,
    streaming,
    liveStatus,
    latestProposal,
    createdPlanId,
    announcement,
    send,
    stop,
    retry,
    createDraft,
    reset,
  }
}
