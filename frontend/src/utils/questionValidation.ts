import type { ActivityQuestion } from '@/types/learning'

/**
 * Client-side mirror of ActivityQuestionSerializer.validate
 * (backend/apps/education/serializers.py), so the editor flags a question
 * before the PUT 400s the whole list:
 *   - a prompt (the model field is required),
 *   - choice types: ≥2 choices, each with id and text;
 *     single_choice exactly one correct, multiple_choice at least one,
 *   - true_false: correct_response is 'true' or 'false',
 *   - points: a whole number ≥ 0 (PositiveIntegerField); blank sends 1.
 * Returns i18n keys under `learning.questions.errors`, empty when valid.
 */
export type QuestionErrorKey =
  | 'prompt'
  | 'minChoices'
  | 'choiceText'
  | 'singleCorrect'
  | 'multipleCorrect'
  | 'trueFalse'
  | 'points'

export function validateQuestion(q: ActivityQuestion): QuestionErrorKey[] {
  const errors: QuestionErrorKey[] = []
  if (!q.prompt || !q.prompt.trim()) errors.push('prompt')
  const type = q.question_type || 'single_choice'
  if (type === 'single_choice' || type === 'multiple_choice') {
    const choices = q.choices || []
    if (choices.length < 2) errors.push('minChoices')
    else if (!choices.every((c) => c && c.id && c.text && c.text.trim())) errors.push('choiceText')
    const correct = choices.filter((c) => c.correct).length
    if (type === 'single_choice' && correct !== 1) errors.push('singleCorrect')
    if (type === 'multiple_choice' && correct < 1) errors.push('multipleCorrect')
  }
  if (type === 'true_false') {
    const value = (q.correct_response || '').trim().toLowerCase()
    if (value !== 'true' && value !== 'false') errors.push('trueFalse')
  }
  if (q.points !== undefined && q.points !== null && String(q.points) !== '') {
    const points = Number(q.points)
    if (!Number.isInteger(points) || points < 0) errors.push('points')
  }
  return errors
}

/** Per-question errors for a list; `valid` when none has any. */
export function validateQuestions(list: ActivityQuestion[]): {
  valid: boolean
  errors: QuestionErrorKey[][]
} {
  const errors = list.map(validateQuestion)
  return { valid: errors.every((e) => e.length === 0), errors }
}

/**
 * The PUT body: only the fields the serializer accepts, choices normalised
 * (choice types keep {id,text,correct}; others send none), `order` = position.
 */
export function toQuestionPayload(list: ActivityQuestion[]): ActivityQuestion[] {
  return list.map((q, i) => {
    const isChoice = q.question_type === 'single_choice' || q.question_type === 'multiple_choice'
    const keepsResponse = q.question_type === 'true_false' || q.question_type === 'short_answer'
    return {
      ...(q.id ? { id: q.id } : {}),
      order: i,
      question_type: q.question_type,
      prompt: (q.prompt || '').trim(),
      choices: isChoice
        ? (q.choices || []).map((c) => ({ id: c.id, text: (c.text || '').trim(), correct: !!c.correct }))
        : [],
      correct_response: keepsResponse ? (q.correct_response || '').trim() : '',
      feedback: q.feedback || '',
      points: q.points === undefined || q.points === null || String(q.points) === '' ? 1 : Number(q.points),
      // Provenance of a NEW question accepted from the AI generator (the
      // server records it on create only).
      ...(!q.id && (q._aiGenerated || q.ai_generated) ? { ai_generated: true } : {}),
    }
  })
}
