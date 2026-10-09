/**
 * V3 Fase 1B — learners on the platform: owned activity quizzes, adult
 * learning groups, assignments, server-graded attempts, and the lesson
 * package export. Mirrors backend/apps/learning/serializers.py and the
 * ActivityQuestion serializers in backend/apps/education/serializers.py —
 * change both together.
 */
import type { LessonActivity, LessonPlan } from './heritage'

/** What the learner DOES in an activity (LessonActivity.kind). */
export type ActivityKind = 'content' | 'quiz' | 'field_task' | 'discussion'

export type QuestionType = 'single_choice' | 'multiple_choice' | 'true_false' | 'short_answer'

export interface ActivityQuestionChoice {
  id: string
  text: string
  /** Present only in the editor (answer-key) shape. */
  correct?: boolean
}

/**
 * An activity's own question. Editors (plan author, city curator, staff) get
 * the answer key (`choices[].correct`, `correct_response`, `feedback`);
 * everyone else gets the learner shape (id, order, type, prompt, choices
 * without `correct`, points).
 */
export interface ActivityQuestion {
  id?: string
  order?: number
  question_type: QuestionType
  prompt: string
  choices: ActivityQuestionChoice[]
  correct_response?: string
  feedback?: string
  points?: number
  /** Bank question this was copied from (read-only). */
  source_question?: string | null
  /** V3 Fase 2 provenance (read-only): written by the AI unit designer. */
  ai_generated?: boolean
  /**
   * Client-only: accepted from the quiz generator in this editing session
   * (badged until saved; never sent — toQuestionPayload whitelists fields).
   */
  _aiGenerated?: boolean
}

/**
 * Editor-only transient state carried ON the activity object (never sent):
 * the question draft, whether it differs from the server, and whether to
 * show its validation errors.
 */
export type QuestionDraftActivity = LessonActivity & {
  _questions?: ActivityQuestion[]
  _questionsDirty?: boolean
  /** Stable client-side identity (v-for key, focus after a reorder). */
  _clientKey?: string
  _questionsShowErrors?: boolean
}

// --- groups -----------------------------------------------------------------

export type LearningGroupKind = 'course' | 'teacher_training' | 'workshop' | 'visitors'

export interface LearningGroup {
  id: string
  title: string
  kind: LearningGroupKind
  /** City slug. */
  city: string
  /** Owner views only (stripped from join/mine responses). */
  join_code?: string
  is_open: boolean
  expires_at: string | null
  /** Study id (UUID) the group runs inside, if any. */
  study: string | null
  /** The study's public join code → /estudios/<code>. */
  study_join_code: string | null
  member_count: number
  created_at: string
}

export interface LearningGroupWrite {
  title: string
  kind: LearningGroupKind
  city: string
  study?: string | null
  is_open?: boolean
  expires_at?: string | null
}

export interface GroupMember {
  user_id: number
  email: string
  name: string
  joined_at: string
}

// --- assignments / attempts -------------------------------------------------

export interface Assignment {
  id: string
  group: string
  group_title: string
  lesson: string
  lesson_title: string
  /** City slug of the lesson — where its player lives. */
  lesson_city: string
  opens_at: string
  due_at: string | null
  /** 0 = unlimited. */
  max_attempts: number
  is_open: boolean
  created_at: string
}

export interface AssignmentWrite {
  group: string
  lesson: string
  opens_at?: string
  due_at?: string | null
  max_attempts?: number
}

export type AttemptStatus = 'in_progress' | 'completed'

export interface Attempt {
  id: string
  lesson: string
  lesson_title: string
  assignment: string | null
  status: AttemptStatus
  /** Activity ids (strings) the learner has gone through. */
  completed_activities: string[]
  score: number | null
  max_score: number | null
  pending_review: number
  started_at: string
  completed_at: string | null
}

/** What the learner gets back after answering (never the answer key). */
export interface AnswerResult {
  question: string
  response: unknown
  /** null = waiting for the teacher (open short answer). */
  is_correct: boolean | null
  points_awarded: number | null
  feedback: string
  teacher_feedback: string
  answered_at: string
}

/** GET /learning/play/{id}/ — the lesson as a learner takes it. */
export interface PlayLesson extends LessonPlan {
  my_attempts?: Attempt[]
  my_assignments?: Assignment[]
}

// --- teacher results / grading ----------------------------------------------

export type MemberStatus = AttemptStatus | 'not_started'

export interface MemberResult {
  user_id: number
  name: string
  attempts: number
  status: MemberStatus
  /** 0..1 over the lesson's activities (last attempt). */
  progress: number
  best_score: number | null
  max_score: number | null
  pending_review: number
  last_attempt: string | null
}

export interface QuestionStat {
  question: string
  prompt: string
  answered: number
  correct: number
  pending: number
}

export interface AssignmentResults {
  assignment: Assignment
  members: MemberResult[]
  questions: QuestionStat[]
}

export interface TeacherAnswer {
  id: number
  attempt: string
  question: string
  prompt: string
  question_type: QuestionType
  response: unknown
  /** Choice answers as the option text the learner saw. */
  response_display: string
  is_correct: boolean | null
  points_awarded: number | null
  max_points: number
  teacher_feedback: string
  answered_at: string
}

export interface GradePayload {
  is_correct: boolean
  points?: number
  feedback?: string
}

// --- read-only lookups from the research app --------------------------------

export type StudyRole = 'lead' | 'researcher' | 'assistant'

/** The fields of /research/studies/ this UI needs. */
export interface StudySummary {
  id: string
  title: string
  status: 'draft' | 'active' | 'closed'
  join_code: string
  my_role: StudyRole | null
}

/** /research/open-campaigns/ row. */
export interface OpenCampaign {
  id: string
  study: string
  city: string
  title: string
  question: string
  accepting: boolean
  study_title?: string
  join_code?: string
}

// --- lesson package export --------------------------------------------------

export type PackageVariant = 'scorm2004' | 'scorm12' | 'cmi5'

export interface PackageExportOptions {
  variant: PackageVariant
  /** "LMS + estudio": the study id; omitted/null = LMS only. */
  study?: string | null
  /** Pass mark as a percentage 0..100 (sent as 0..1); null/'' = completion only. */
  masteryPercent?: number | string | null
}

export interface PackageExportParams {
  variant: PackageVariant
  study?: string
  mastery?: number
}
