import { computed, getCurrentScope, onScopeDispose, ref, watch, type Ref } from 'vue'
import { unitDesignerService } from '@/services/aiAssistants'
import { useAuthStore } from '@/stores/auth'
import { DESIGNER_STORAGE_PREFIX, designerStorageKey } from '@/utils/designerStorage'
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
 * The conversation is kept in sessionStorage per signed-in user AND city
 * (the catalogue the model grounds on is the city's), so a reload doesn't
 * lose it and another user of the same tab never sees it. The auth store
 * purges it on logout (utils/designerStorage). An expired session (401) keeps
 * it: the same user gets it back after signing in again.
 *
 * One stream at a time (the server refuses a second one with
 * `ai_stream_busy`); leaving the page aborts the stream in flight and saves
 * that turn as interrupted.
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
  create: (
    unit: DesignerUnit,
    proposalToken: string | null | undefined,
    citySlug?: string | null,
  ) => Promise<DesignerCreateResponse>
  storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'> | null
  /** The signed-in user's id (storage owner); null when signed out. */
  userKey: Ref<string | null>
  /** Why the last session ended (auth store): a logout wipes the chat, an expiry keeps it. */
  signOutReason: Ref<'logout' | 'expired' | null>
}

export type DesignerPhase = 'idle' | 'streaming' | 'creating'

/** What screen readers hear (aria-live): a key, or the finished reply text. */
export interface DesignerAnnouncement {
  key?: string
  text?: string
}

export { DESIGNER_STORAGE_PREFIX }
const MAX_MESSAGES = 20
export const MAX_MESSAGE_CHARS = 6000
const MAX_TOTAL_CHARS = 28000
export const PROPOSAL_MARKER = '[Propuesta mostrada al docente]'

/** i18n key for a tool-use status chip (plain Spanish in the UI). */
export function statusKey(tool: string): string {
  const known = ['search_heritage', 'get_heritage', 'list_routes', 'search_curriculum', 'invalid_proposal', 'max_rounds']
  return known.includes(tool) ? `ai.designer.status.${tool}` : 'ai.designer.status.working'
}

/** How much assistant prose is kept next to a proposal essence. */
const PROSE_RESERVE = 1500
const ESSENCE_INSTRUCTIONS_CHARS = 160
const ESSENCE_PROMPT_CHARS = 200

/**
 * Compact views of a unit, from richest to leanest. The ids always stay (so
 * the model edits the SAME items/routes); what goes first when it doesn't fit
 * is the question prompts, then the instructions snippet, then the rest of
 * the prose fields.
 */
function essenceAt(u: DesignerUnit, tier: number): Record<string, unknown> {
  if (tier >= 4) {
    return {
      title: u.title.slice(0, 200),
      activities: u.activities.map((a) => ({
        title: a.title.slice(0, 80),
        heritage_item_id: a.heritage_item_id,
        route_id: a.route_id,
      })),
    }
  }
  const lean = tier >= 3
  return {
    title: u.title,
    ...(lean ? {} : { summary: (u.summary || '').slice(0, 300) }),
    subject: u.subject,
    grade_level: u.grade_level,
    estimated_total_minutes: u.estimated_total_minutes,
    objectives: lean ? u.objectives.map((o) => o.slice(0, 120)) : u.objectives,
    activities: u.activities.map((a) => {
      const out: Record<string, unknown> = {
        title: lean ? a.title.slice(0, 120) : a.title,
        activity_type: a.activity_type,
        kind: a.kind,
        duration_minutes: a.duration_minutes,
        heritage_item_id: a.heritage_item_id,
        route_id: a.route_id,
      }
      if (!lean) {
        out.heritage_item_title = a.heritage_item_title
        out.route_title = a.route_title
      }
      if (tier < 2) out.instructions = htmlToText(a.instructions).slice(0, ESSENCE_INSTRUCTIONS_CHARS)
      if (tier < 1) out.questions = a.questions.map((q) => String(q.prompt ?? '').slice(0, ESSENCE_PROMPT_CHARS))
      return out
    }),
  }
}

/**
 * The proposal as the model needs to see it again on "Pedir cambios": the
 * unit's structure with ids, short instructions and question prompts — never
 * longer than `budget` and never a JSON cut in half: when it doesn't fit, the
 * prompts go first, then the instructions, then the long prose.
 */
export function proposalEssence(proposal: DesignerProposal, budget = MAX_MESSAGE_CHARS): string {
  for (let tier = 0; tier <= 4; tier++) {
    const text = `${PROPOSAL_MARKER}\n${JSON.stringify(essenceAt(proposal.unit, tier))}`
    if (text.length <= budget) return text
  }
  return `${PROPOSAL_MARKER}\n${JSON.stringify({ title: proposal.unit.title.slice(0, 200) })}`
}

/** An assistant turn on the wire: its prose (trimmed) + the proposal essence (whole). */
function assistantWire(m: DesignerChatMessage): string {
  const prose = m.content.trim()
  if (!m.proposal) return prose.slice(0, MAX_MESSAGE_CHARS)
  const essence = proposalEssence(m.proposal, MAX_MESSAGE_CHARS - 2 - Math.min(prose.length, PROSE_RESERVE))
  const room = Math.max(0, MAX_MESSAGE_CHARS - 2 - essence.length)
  return [prose.slice(0, room), essence].filter(Boolean).join('\n\n')
}

/** The `messages[]` the API takes: bounded, empty turns dropped, proposals summarised. */
export function buildHistory(messages: DesignerChatMessage[]): DesignerWireMessage[] {
  const wire: DesignerWireMessage[] = []
  for (const m of messages) {
    if (m.role === 'user') {
      if (m.content.trim()) wire.push({ role: 'user', content: m.content.slice(0, MAX_MESSAGE_CHARS) })
      continue
    }
    const content = assistantWire(m)
    if (content) wire.push({ role: 'assistant', content })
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

/** The signed-in user + sign-out reason from the auth store (inert without Pinia). */
function authSession(): Pick<DesignerDeps, 'userKey' | 'signOutReason'> {
  try {
    const auth = useAuthStore()
    return {
      userKey: computed(() => (auth.user?.id !== undefined && auth.user?.id !== null ? String(auth.user.id) : null)),
      signOutReason: computed(() => auth.signOutReason),
    }
  } catch {
    return { userKey: ref(null), signOutReason: ref(null) }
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
  const session = deps.userKey ? { userKey: deps.userKey, signOutReason: deps.signOutReason ?? ref(null) } : authSession()
  const { markUnavailable } = useAIAvailability()

  const messages = ref<DesignerChatMessage[]>([])
  const phase = ref<DesignerPhase>('idle')
  const createdPlanId = ref<string | null>(null)
  const announcement = ref<DesignerAnnouncement>({})
  /** The session ended with a 401: keep the chat, send nothing until the user signs in again. */
  const sessionExpired = ref(false)
  /** Whose conversation this is (latched: an expiry doesn't hand it to "nobody"). */
  let owner: string | null = session.userKey.value
  let controller: AbortController | null = null
  let currentTurn: DesignerChatMessage | null = null

  const storageKey = () => (owner ? designerStorageKey(owner, citySlug.value) : null)

  function load() {
    messages.value = []
    createdPlanId.value = null
    const key = storageKey()
    if (!storage || !key) return
    try {
      const raw = storage.getItem(key)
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
    const key = storageKey()
    // Signed out from the start: nothing is written (no owner to give it back to).
    if (!storage || !key) return
    try {
      if (!messages.value.length && !createdPlanId.value) storage.removeItem(key)
      else
        storage.setItem(
          key,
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

  watch(session.userKey, (next) => {
    if (next === owner) {
      if (next) sessionExpired.value = false // the same user signed back in
      return
    }
    stop()
    if (next === null) {
      if (session.signOutReason.value === 'logout') {
        // Explicit sign-out (shared device): forget it here too, not only in storage.
        owner = null
        clearConversation()
      } else {
        // Expired: keep it on screen and in storage for the same user.
        sessionExpired.value = true
      }
      return
    }
    // Someone (else) signed in: their own conversation, if any.
    owner = next
    sessionExpired.value = false
    load()
  })

  // Leaving the page mid-stream: abort it and save the turn as interrupted
  // (the persist watcher dies with this scope, so write it now).
  if (getCurrentScope()) {
    onScopeDispose(() => {
      if (controller && currentTurn) {
        currentTurn.pending = false
        currentTurn.interrupted = true
        persist()
      }
      controller?.abort()
    })
  }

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
    // One stream at a time; nothing goes out unauthenticated after a 401.
    if (!content || phase.value !== 'idle' || sessionExpired.value) return
    messages.value.push({
      id: newId(), role: 'user', content, statuses: [], proposal: null, errorKey: null, pending: false, interrupted: false,
    })
    const history = buildHistory(messages.value)
    messages.value.push({
      id: newId(), role: 'assistant', content: '', statuses: [], proposal: null, errorKey: null, pending: true, interrupted: false,
    })
    // Mutate through the reactive array so every change re-renders.
    const turn = messages.value[messages.value.length - 1]!
    currentTurn = turn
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
              ...(typeof data.proposal_token === 'string' ? { proposal_token: data.proposal_token } : {}),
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
      // A proposal that already arrived is complete and valid: keep it (an
      // "incomplete" error would make "Reintentar" throw it away).
      if (!finished && !turn.errorKey && !turn.proposal) turn.errorKey = 'ai.designer.errors.incomplete'
    } catch (err) {
      const status = (err as { response?: { status?: number } } | null)?.response?.status
      if (isAbortError(err)) turn.interrupted = true
      else if (status === 401) {
        turn.errorKey = 'ai.designer.errors.sessionExpired'
        sessionExpired.value = true
      } else if (!turn.proposal) {
        const { key, unavailable } = resolveAiError(err)
        turn.errorKey = key
        if (unavailable) markUnavailable()
      }
    } finally {
      turn.pending = false
      controller = null
      currentTurn = null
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
    if (phase.value !== 'idle' || sessionExpired.value) return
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
      // The (possibly edited) unit travels with the token of the proposal it came from.
      const res = await create(proposal.unit, proposal.proposal_token ?? null, citySlug.value)
      createdPlanId.value = res.id
      return res
    } catch (err) {
      if ((err as { response?: { status?: number } } | null)?.response?.status === 401) sessionExpired.value = true
      throw err
    } finally {
      phase.value = 'idle'
    }
  }

  function clearConversation() {
    messages.value = []
    createdPlanId.value = null
    announcement.value = {}
  }

  /** "Nueva conversación". */
  function reset() {
    stop()
    clearConversation()
  }

  return {
    messages,
    phase,
    streaming,
    liveStatus,
    latestProposal,
    createdPlanId,
    announcement,
    sessionExpired,
    send,
    stop,
    retry,
    createDraft,
    reset,
  }
}
