/**
 * Study conditions (comparison arms) and the analysis panel (V3 Fase 3, E2)
 * — the contract of backend/apps/research: StudyConditionSerializer,
 * StudyConditionViewSet (groups/assign actions) and analysis.py analyse().
 */

export interface StudyConditionGroup {
  id: string
  title: string
  /** Enrolled learners. */
  members: number
}

export interface StudyCondition {
  id: string
  study: string
  code: string
  label: string
  description: string
  /** Lesson plan (unit) id, or null. */
  lesson: string | null
  lesson_title: string | null
  groups: StudyConditionGroup[]
  created_at: string
}

export interface StudyConditionWrite {
  study: string
  code: string
  label: string
  description?: string
  lesson?: string | null
}

/** A learning group as the conditions tab needs it (from /learning/groups/). */
export interface StudyLearningGroup {
  id: string
  title: string
  city: string
  study: string | null
  condition: string | null
  condition_label: string | null
  member_count: number
}

/** A published unit the arm can use. */
export interface StudyUnitOption {
  id: string
  title: string
  city: string | null
}

// ── analysis ───────────────────────────────────────────────────────────────

export interface AnalysisCell {
  /** May be null on a suppressed cell (e.g. the Total row under complementary suppression). */
  n: number | null
  mean: number | null
  sd: number | null
  /** Fewer than `min_cell` values: no statistics are reported. */
  too_few: boolean
}

export interface PrePostRow {
  condition: string
  pre: AnalysisCell
  post: AnalysisCell
  gain: AnalysisCell
  /** Paired effect size (Cohen's d_z); null when not computable. */
  effect_size_dz: number | null
}

export interface AnalysisInstrumentRef {
  id: string
  code: string
  title: string
}

export interface PrePostContrast {
  a: string
  b: string
  hedges_g: number
  mean_gain_difference: number
}

export interface PrePostComparison {
  pre: AnalysisInstrumentRef
  post: AnalysisInstrumentRef
  overall: PrePostRow
  by_condition: PrePostRow[]
  contrast?: PrePostContrast
}

export interface ProcessMetric {
  mean: number
  sd: number
  /** % of participants with at least one. */
  share_any: number
}

export const PROCESS_KEYS = ['statements', 'attempted', 'answered', 'completed', 'used-ai', 'arrived', 'submitted'] as const
export type ProcessKey = (typeof PROCESS_KEYS)[number]

export type ProcessRow = {
  condition: string
  participants: number | null
  too_few: boolean
} & { [K in ProcessKey]: ProcessMetric | null }

export interface AnalysisCondition {
  id: string
  code: string
  label: string
  lesson: string | null
  groups: Array<{ id: string; title: string }>
  participants: number
}

export interface StudyAnalysis {
  participants: number
  min_cell: number
  conditions: AnalysisCondition[]
  unassigned_participants: number
  prepost: PrePostComparison[]
  process: ProcessRow[]
  notes: string[]
}
