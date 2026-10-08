/**
 * Research & data collection (V3 Fase 1A) — the API contract of
 * backend/apps/research (serializers.py + views.py). Keep in sync with the
 * serializers: new fields there are new fields here.
 */
import type { CityRef } from './city'

// ── Team side ──────────────────────────────────────────────────────────────

export type StudyStatus = 'draft' | 'active' | 'closed'
export type StudyRole = 'lead' | 'researcher' | 'assistant'

export interface Study {
  id: string
  title: string
  research_question: string
  description: string
  /** City slugs. */
  cities: string[]
  cities_detail: CityRef[]
  status: StudyStatus
  ethics_reference: string
  starts_at: string | null
  ends_at: string | null
  join_code: string
  /** The caller's role in this study ('lead' for staff); null if none. */
  my_role: StudyRole | null
  created_at: string
  updated_at: string
}

export interface StudyWrite {
  title: string
  research_question: string
  description?: string
  cities: string[]
  status?: StudyStatus
  ethics_reference?: string
  starts_at?: string | null
  ends_at?: string | null
}

export interface StudyMember {
  id: number
  /**
   * NOTE: the backend serializer declares `user_id` write-only, so it is not
   * present on reads today — but DELETE members/?user_id= needs it. Typed as
   * optional so the UI can degrade (remove disabled) until the API exposes it.
   */
  user_id?: number
  email: string
  role: StudyRole
  created_at: string
}

export interface ConsentForm {
  id: number
  study: string
  version: number
  title: string
  body: string
  data_uses: string[]
  allows_ai_processing: boolean
  /** True once anyone accepted this version (then it is immutable). */
  is_locked: boolean
  created_at: string
}

export interface ConsentFormWrite {
  study: string
  title: string
  body: string
  data_uses: string[]
  allows_ai_processing: boolean
}

export type InstrumentKind = 'survey' | 'pretest' | 'posttest'
export type InstrumentItemType = 'likert' | 'single_choice' | 'multiple_choice' | 'text' | 'number'

export interface ChoiceOption {
  value: string
  label: string
}

export interface LikertScale {
  min?: number
  max?: number
  /** Optional anchor labels keyed by the (stringified) scale value. */
  labels?: Record<string, string>
}

export interface InstrumentItem {
  id?: number
  order?: number
  code: string
  item_type: InstrumentItemType
  prompt: string
  options: ChoiceOption[]
  scale: LikertScale
  required: boolean
  /** Knowledge tests only. Never sent to participants. */
  correct?: unknown
}

export interface Instrument {
  id: string
  study: string
  code: string
  title: string
  instructions: string
  kind: InstrumentKind
  is_open: boolean
  items: InstrumentItem[]
  is_locked: boolean
  response_count: number
  created_at: string
  updated_at: string
}

export interface InstrumentWrite {
  study: string
  code: string
  title: string
  instructions?: string
  kind: InstrumentKind
  is_open: boolean
  /** Replace-all; omit to leave items untouched (required once locked). */
  items?: InstrumentItem[]
}

export type CampaignStatus = 'draft' | 'open' | 'closed'
export type ObservationFieldType = 'text' | 'number' | 'single_choice' | 'multiple_choice' | 'boolean'

export interface ObservationField {
  code: string
  label: string
  type: ObservationFieldType
  options?: ChoiceOption[]
  required?: boolean
}

export interface Campaign {
  id: string
  study: string
  /** City slug. */
  city: string
  title: string
  question: string
  instructions: string
  parishes: number[]
  observation_form: ObservationField[]
  status: CampaignStatus
  starts_at: string | null
  ends_at: string | null
  evidence_count: number
  created_at: string
}

export interface CampaignWrite {
  study: string
  city: string
  title: string
  question: string
  instructions?: string
  observation_form: ObservationField[]
  status: CampaignStatus
  starts_at?: string | null
  ends_at?: string | null
}

export type ReviewStatus = 'pending' | 'accepted' | 'rejected'

export interface LatLng {
  lat: number
  lng: number
}

/** An evidence photo with its signed, expiring URL (re-read the list when it expires). */
export interface EvidenceMediaFile {
  id: string
  url: string | null
  file_type: string
}

/** Team shape: identified only by pseudonym. */
export interface FieldEvidence {
  id: string
  campaign: string
  pseudonym: string
  location: LatLng | null
  location_accuracy_m: number | null
  note: string
  observations: Record<string, unknown>
  /** MediaFile ids. */
  media: string[]
  /** The same media, embedded with a signed, short-lived (~15 min) absolute
   *  URL usable directly as <img src>. Never resolved through /media/{id}/
   *  (it 404s for evidence media). */
  media_files: EvidenceMediaFile[]
  review_status: ReviewStatus
  created_at: string
}

/** Participant shape (?mine=1 and the POST response). */
export interface MyFieldEvidence {
  id: string
  campaign: string
  location: LatLng | null
  location_accuracy_m: number | null
  note: string
  observations: Record<string, unknown>
  media: string[]
  /** Same signed, short-lived URLs as the team shape. */
  media_files?: EvidenceMediaFile[]
  review_status: ReviewStatus
  created_at: string
}

export interface FieldEvidenceSubmit {
  campaign: string
  location?: LatLng | null
  location_accuracy_m?: number | null
  note?: string
  observations: Record<string, unknown>
  media: string[]
}

export interface LRSCredential {
  id: string
  study: string
  label: string
  key: string
  expires_at: string | null
  revoked_at: string | null
  last_used_at: string | null
  created_at: string
}

/** POST response only: the secret is returned exactly once. */
export interface LRSCredentialCreated extends LRSCredential {
  secret: string
}

export interface StudyDashboard {
  participants: {
    active: number
    revoked: number
    by_source: Array<{ source: 'platform' | 'package'; n: number }>
  }
  instruments: Array<{
    id: string
    code: string
    title: string
    kind: InstrumentKind
    is_open: boolean
    responses: number
  }>
  campaigns: Array<{
    id: string
    title: string
    status: CampaignStatus
    evidence: number
    pending_review: number
  }>
  statements: {
    total: number
    last: string | null
    /** Last 30 days, days without statements omitted. `day` is YYYY-MM-DD. */
    per_day: Array<{ day: string; n: number }>
  }
}

// ── Participant side ───────────────────────────────────────────────────────

export interface PublicConsentForm {
  version: number
  title: string
  body: string
  data_uses: string[]
  allows_ai_processing: boolean
}

export interface PublicCampaign {
  id: string
  study: string
  city: string
  title: string
  question: string
  instructions: string
  observation_form: ObservationField[]
  starts_at: string | null
  ends_at: string | null
  accepting: boolean
}

/** GET /research/open-campaigns/ rows carry the study's title and join code. */
export interface OpenCampaign extends PublicCampaign {
  study_title: string
  join_code: string
}

export interface PublicStudy {
  id: string
  title: string
  research_question: string
  description: string
  status: StudyStatus
  /** City slugs. */
  cities: string[]
  ethics_reference: string
  consent_form: PublicConsentForm | null
  my_consent: { version: number; accepted_at: string } | null
  needs_reconsent: boolean
  /** Open instruments (only once consented). */
  instruments: Array<{ id: string; title: string; kind: InstrumentKind; answered: boolean }>
  /** Open campaigns (only once consented). */
  campaigns: PublicCampaign[]
}

export interface ConsentPayload {
  version: number
  adult_confirmed: true
}

export interface RevokeResult {
  revoked: boolean
  deleted: { statements?: number; responses?: number; evidence?: number }
}

/** Participant view of an instrument: no correct answers. */
export interface PublicInstrument {
  id: string
  code: string
  title: string
  instructions: string
  kind: InstrumentKind
  is_open: boolean
  items: Array<Omit<InstrumentItem, 'id' | 'correct'>>
}

export type AnswerValue = string | number | boolean | string[] | null

// ── xAPI ───────────────────────────────────────────────────────────────────

export interface XAPIStatement {
  id: string
  actor: Record<string, unknown>
  verb: { id: string; display?: Record<string, string> }
  object: {
    objectType?: 'Activity'
    id: string
    definition?: { type?: string; name?: Record<string, string> }
  }
  result?: Record<string, unknown>
  context?: {
    platform?: string
    language?: string
    contextActivities?: { parent?: Array<{ id: string; objectType?: 'Activity' }> }
    extensions?: Record<string, unknown>
  }
  timestamp: string
}

export interface Paginated<T> {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}
