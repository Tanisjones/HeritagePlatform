/**
 * Quiz generator proposals (V3 Fase 2). Pure helpers: which heritage items to
 * generate from by default, and how an accepted AI question becomes a draft
 * question of the activity's own quiz (saved later through the normal
 * PUT /lesson-activities/{id}/questions/ flow).
 */
import type { LessonActivity } from '@/types/heritage'
import type { ActivityQuestion, QuestionType } from '@/types/learning'
import type { DesignerQuestion } from '@/types/ai'

export const QUIZ_MAX_ITEMS = 10
export const QUIZ_MAX_COUNT = 15
export const QUIZ_DEFAULT_TYPES: QuestionType[] = ['single_choice', 'true_false', 'short_answer']

export interface QuizItemOption {
  id: string
  title: string
}

/** The heritage items bound in the plan, the activity's own first, de-duplicated. */
export function planQuizItems(activity: LessonActivity, activities: LessonActivity[]): QuizItemOption[] {
  const out: QuizItemOption[] = []
  const seen = new Set<string>()
  for (const a of [activity, ...activities]) {
    const id = a.heritage_item
    if (!id || seen.has(id)) continue
    seen.add(id)
    out.push({ id, title: a.heritage_item_title || id })
  }
  return out
}

/** Default selection: the activity's item; otherwise every item of the plan (≤10). */
export function defaultQuizSelection(activity: LessonActivity, activities: LessonActivity[]): string[] {
  if (activity.heritage_item) return [activity.heritage_item]
  return planQuizItems(activity, activities).slice(0, QUIZ_MAX_ITEMS).map((i) => i.id)
}

export function clampCount(value: unknown): number {
  const n = Math.round(Number(value))
  if (!Number.isFinite(n)) return 5
  return Math.min(QUIZ_MAX_COUNT, Math.max(1, n))
}

/**
 * An accepted AI question → an editor draft question: a deep copy (the
 * proposal list is never mutated), fresh choice ids from the editor (so they
 * can't collide with persisted ones), no server id, and the client-only
 * `_aiGenerated` mark for the badge.
 */
export function toDraftQuestion(q: DesignerQuestion, newChoiceId: () => string): ActivityQuestion {
  const isChoice = q.question_type === 'single_choice' || q.question_type === 'multiple_choice'
  return {
    question_type: q.question_type,
    prompt: q.prompt || '',
    choices: isChoice ? (q.choices || []).map((c) => ({ id: newChoiceId(), text: c.text || '', correct: !!c.correct })) : [],
    correct_response: q.correct_response || '',
    feedback: q.feedback || '',
    points: q.points ?? 1,
    _aiGenerated: true,
  }
}
