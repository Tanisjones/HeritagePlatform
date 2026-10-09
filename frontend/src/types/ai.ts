/**
 * V3 Fase 2 — AI assistants (unit designer, quiz generator, level summaries,
 * contribution from photo, transcription jobs). Mirrors
 * backend/apps/ai_services/{assistant_views,designer,jobs}.py — change both
 * together.
 */
import type { ActivityKind, ActivityQuestion, QuestionType } from './learning'
import type { LessonActivityType } from './heritage'

// --- unit designer (streaming chat) -------------------------------------------

export type DesignerRole = 'user' | 'assistant'

/** One turn as the API takes it (`messages[]`). */
export interface DesignerWireMessage {
  role: DesignerRole
  content: string
}

/** A question inside a proposed activity (ActivityQuestion shape, no id). */
export type DesignerQuestion = Omit<ActivityQuestion, 'id'>

export interface DesignerActivity {
  title: string
  activity_type: LessonActivityType
  kind: ActivityKind
  /** Sanitized HTML (server-side). */
  instructions: string
  duration_minutes: number | null
  heritage_item_id: string | null
  heritage_item_title: string | null
  route_id: string | null
  route_title: string | null
  questions: DesignerQuestion[]
}

export interface DesignerUnit {
  title: string
  summary: string
  subject: string
  grade_level: string
  estimated_total_minutes: number | null
  objectives: string[]
  activities: DesignerActivity[]
}

export interface DesignerProposal {
  unit: DesignerUnit
  warnings: string[]
  /**
   * Server-signed token of this proposal: "Crear borrador" must send it back
   * (with the unit, edited or not). Absent on conversations saved before it
   * existed — the server then answers 400 (shown as is). The server also
   * enforces ≤15 activities, ≤20 questions per activity, ≤100 in total and
   * points 0–100 on create; its 400 message is shown verbatim.
   */
  proposal_token?: string
}


/** Tool names the server reports through `status` events. */
export type DesignerStatus =
  | 'search_heritage'
  | 'get_heritage'
  | 'list_routes'
  | 'search_curriculum'
  | 'invalid_proposal'
  | 'max_rounds'

/** `{detail, code}` — the same typed error the JSON assists return. */
export interface AiErrorPayload {
  detail?: string
  code?: string
}

export interface DesignerUsage {
  input_tokens: number | null
  output_tokens: number | null
}

/** A parsed server-sent event of the designer stream. */
export type DesignerEvent =
  | { event: 'delta'; data: { text: string } }
  | { event: 'status'; data: { text: string } }
  | { event: 'proposal'; data: DesignerProposal }
  | { event: 'error'; data: AiErrorPayload }
  | { event: 'done'; data: DesignerUsage }

export interface DesignerCreateResponse {
  id: string
  warnings: string[]
}

// --- quiz generator -------------------------------------------------------------

export interface QuizGenerateRequest {
  heritage_items: string[]
  count: number
  types?: QuestionType[]
  language: string
}

export interface QuizGenerateResponse {
  questions: DesignerQuestion[]
}

// --- level / language summaries ------------------------------------------------

export type SummaryLevel = 'easy' | 'general' | 'advanced'
export type SummaryStatus = 'draft' | 'approved'

export interface ItemSummary {
  id: string
  heritage_item: string
  level: SummaryLevel
  language: string
  text: string
  status: SummaryStatus
  /** Model that drafted it ('' when written by hand) — drives the AI badge. */
  ai_model: string
  created_at: string
  updated_at: string
}

// --- contribution from photo ---------------------------------------------------

export interface PhotoProposalRequest {
  media: string[]
  notes?: string
  language: string
}

export interface PhotoProposalResponse {
  title: string
  description: string
  historical_period: string | null
  keywords: string[]
}

// --- background jobs (transcription) -------------------------------------------

export type AiJobStatus = 'queued' | 'running' | 'done' | 'failed'

export interface TranscriptSummary {
  summary?: string
  topics?: string[]
  people?: string[]
  places?: string[]
  dates?: string[]
  possible_errors?: string[]
}

export interface TranscribeResult {
  transcript?: string
  summary?: TranscriptSummary
  summary_error?: string
}

export interface AiJob {
  id: string
  kind: 'transcribe'
  status: AiJobStatus
  params: Record<string, unknown>
  result: TranscribeResult | null
  error: string
  created_at: string
  started_at: string | null
  finished_at: string | null
}
