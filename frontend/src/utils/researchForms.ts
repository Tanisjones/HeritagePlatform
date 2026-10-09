/**
 * Pure helpers for the research forms: client-side mirrors of
 * backend/apps/research/validation.py (participant answers, observation
 * values, observation-form definitions) plus the instrument-item checks of
 * serializers.py. The server stays authoritative; these give instant,
 * translated feedback. Error values are i18n keys under research.validation.
 */
import type {
  AnswerValue,
  ChoiceOption,
  InstrumentItem,
  InstrumentItemType,
  ObservationField,
  ObservationFieldType,
} from '@/types/research'

export type ValidationKey =
  | 'required'
  | 'integerRange'
  | 'notAnOption'
  | 'number'
  | 'tooLong'
  | 'codeRequired'
  | 'codeFormat'
  | 'codeDuplicate'
  | 'labelRequired'
  | 'promptRequired'
  | 'optionsRequired'
  | 'optionIncomplete'
  | 'optionDuplicate'
  | 'scaleInvalid'
  | 'boolean'

export type FieldErrors = Record<string, ValidationKey>

export function isEmptyValue(value: unknown): boolean {
  return value === null || value === undefined || value === '' || (Array.isArray(value) && value.length === 0)
}

function optionValues(options: ChoiceOption[] | undefined): Set<string> {
  return new Set((options || []).filter((o) => o && o.value !== undefined && o.value !== '').map((o) => String(o.value)))
}

/** Slug-like codes, as Django's SlugField accepts them (export column names). */
export const CODE_PATTERN = /^[-a-zA-Z0-9_]+$/

/** Derive a column-safe code from a human label ("¿Oficio?" → "oficio"). */
export function slugifyCode(label: string, fallback = 'campo'): string {
  const slug = (label || '')
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .slice(0, 60)
  return slug || fallback
}

// ── Participant answers (questionnaires) ───────────────────────────────────

type AnswerItem = Pick<InstrumentItem, 'code' | 'item_type' | 'options' | 'scale' | 'required'>

export function likertRange(scale: InstrumentItem['scale'] | undefined): { min: number; max: number } {
  const min = Number.isInteger(scale?.min) ? (scale!.min as number) : 1
  const max = Number.isInteger(scale?.max) ? (scale!.max as number) : 5
  return { min, max }
}

export function validateAnswer(item: AnswerItem, value: AnswerValue | undefined): ValidationKey | null {
  if (isEmptyValue(value)) return item.required ? 'required' : null
  switch (item.item_type) {
    case 'likert': {
      const { min, max } = likertRange(item.scale)
      return typeof value === 'number' && Number.isInteger(value) && value >= min && value <= max ? null : 'integerRange'
    }
    case 'single_choice':
      return optionValues(item.options).has(String(value)) ? null : 'notAnOption'
    case 'multiple_choice': {
      const allowed = optionValues(item.options)
      return Array.isArray(value) && value.every((v) => allowed.has(String(v))) ? null : 'notAnOption'
    }
    case 'number':
      return typeof value === 'number' && Number.isFinite(value) ? null : 'number'
    default:
      if (typeof value !== 'string') return 'required'
      return value.length > 5000 ? 'tooLong' : null
  }
}

export function validateAnswers(items: AnswerItem[], answers: Record<string, AnswerValue>): FieldErrors {
  const errors: FieldErrors = {}
  for (const item of items) {
    const error = validateAnswer(item, answers[item.code])
    if (error) errors[item.code] = error
  }
  return errors
}

/** The payload the API expects: known codes only, empty answers omitted. */
export function cleanAnswers(items: AnswerItem[], answers: Record<string, AnswerValue>): Record<string, AnswerValue> {
  const out: Record<string, AnswerValue> = {}
  for (const item of items) {
    const value = answers[item.code]
    if (isEmptyValue(value)) continue
    out[item.code] = typeof value === 'string' ? value.trim() : value!
    if (out[item.code] === '') delete out[item.code]
  }
  return out
}

// ── Observation values (field evidence) ────────────────────────────────────

export function validateObservation(field: ObservationField, value: unknown): ValidationKey | null {
  // A boolean `false` is a real answer; only null/undefined counts as empty.
  if (field.type === 'boolean') {
    if (value === null || value === undefined || value === '') return field.required ? 'required' : null
    return typeof value === 'boolean' ? null : 'boolean'
  }
  if (isEmptyValue(value)) return field.required ? 'required' : null
  switch (field.type) {
    case 'number':
      return typeof value === 'number' && Number.isFinite(value) ? null : 'number'
    case 'single_choice':
      return optionValues(field.options).has(String(value)) ? null : 'notAnOption'
    case 'multiple_choice': {
      const allowed = optionValues(field.options)
      return Array.isArray(value) && value.every((v) => allowed.has(String(v))) ? null : 'notAnOption'
    }
    default:
      if (typeof value !== 'string') return 'required'
      return value.length > 2000 ? 'tooLong' : null
  }
}

export function validateObservations(fields: ObservationField[], values: Record<string, unknown>): FieldErrors {
  const errors: FieldErrors = {}
  for (const field of fields || []) {
    const error = validateObservation(field, values[field.code])
    if (error) errors[field.code] = error
  }
  return errors
}

export function cleanObservations(fields: ObservationField[], values: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  for (const field of fields || []) {
    const value = values[field.code]
    if (value === null || value === undefined || value === '') continue
    if (Array.isArray(value) && !value.length) continue
    out[field.code] = typeof value === 'string' ? value.trim() : value
    if (out[field.code] === '') delete out[field.code]
  }
  return out
}

// ── Definitions (team editors) ─────────────────────────────────────────────

export const OBSERVATION_FIELD_TYPES: ObservationFieldType[] = ['text', 'number', 'single_choice', 'multiple_choice', 'boolean']
export const INSTRUMENT_ITEM_TYPES: InstrumentItemType[] = ['likert', 'single_choice', 'multiple_choice', 'text', 'number']

export function isChoiceType(type: string): boolean {
  return type === 'single_choice' || type === 'multiple_choice'
}

function optionErrors(options: ChoiceOption[] | undefined): ValidationKey | null {
  const list = options || []
  if (!list.length) return 'optionsRequired'
  if (list.some((o) => !String(o.value ?? '').trim() || !String(o.label ?? '').trim())) return 'optionIncomplete'
  const values = list.map((o) => String(o.value).trim())
  if (new Set(values).size !== values.length) return 'optionDuplicate'
  return null
}

/** Per-row errors, keyed `${index}.${property}`. Empty object = valid. */
export function validateObservationForm(fields: ObservationField[]): Record<string, ValidationKey> {
  const errors: Record<string, ValidationKey> = {}
  const seen = new Set<string>()
  fields.forEach((field, i) => {
    const code = (field.code || '').trim()
    if (!code) errors[`${i}.code`] = 'codeRequired'
    else if (!CODE_PATTERN.test(code)) errors[`${i}.code`] = 'codeFormat'
    else if (seen.has(code)) errors[`${i}.code`] = 'codeDuplicate'
    seen.add(code)
    if (!(field.label || '').trim()) errors[`${i}.label`] = 'labelRequired'
    if (isChoiceType(field.type)) {
      const err = optionErrors(field.options)
      if (err) errors[`${i}.options`] = err
    }
  })
  return errors
}

/** Normalise a builder's rows into the stored definition (no stray options). */
export function normaliseObservationForm(fields: ObservationField[]): ObservationField[] {
  return fields.map((f) => {
    const out: ObservationField = {
      code: f.code.trim(),
      label: f.label.trim(),
      type: f.type,
      required: !!f.required,
    }
    if (isChoiceType(f.type)) {
      out.options = (f.options || []).map((o) => ({ value: String(o.value).trim(), label: String(o.label).trim() }))
    }
    return out
  })
}

export function validateInstrumentItems(items: InstrumentItem[]): Record<string, ValidationKey> {
  const errors: Record<string, ValidationKey> = {}
  const seen = new Set<string>()
  items.forEach((item, i) => {
    const code = (item.code || '').trim()
    if (!code) errors[`${i}.code`] = 'codeRequired'
    else if (!CODE_PATTERN.test(code)) errors[`${i}.code`] = 'codeFormat'
    else if (seen.has(code)) errors[`${i}.code`] = 'codeDuplicate'
    seen.add(code)
    if (!(item.prompt || '').trim()) errors[`${i}.prompt`] = 'promptRequired'
    if (isChoiceType(item.item_type)) {
      const err = optionErrors(item.options)
      if (err) errors[`${i}.options`] = err
    }
    if (item.item_type === 'likert') {
      const min = item.scale?.min ?? 1
      const max = item.scale?.max ?? 5
      if (!Number.isInteger(min) || !Number.isInteger(max) || !(min < max) || max > 11) errors[`${i}.scale`] = 'scaleInvalid'
    }
  })
  return errors
}

/** Clean instrument items for the replace-all write. */
export function normaliseInstrumentItems(items: InstrumentItem[]): InstrumentItem[] {
  return items.map((item, order) => {
    const out: InstrumentItem = {
      order,
      code: item.code.trim(),
      item_type: item.item_type,
      prompt: item.prompt.trim(),
      options: isChoiceType(item.item_type)
        ? (item.options || []).map((o) => ({ value: String(o.value).trim(), label: String(o.label).trim() }))
        : [],
      scale: {},
      required: !!item.required,
      correct: null,
    }
    if (item.item_type === 'likert') {
      const labels = Object.fromEntries(
        Object.entries(item.scale?.labels || {}).filter(([, v]) => typeof v === 'string' && v.trim()),
      )
      out.scale = { min: item.scale?.min ?? 1, max: item.scale?.max ?? 5, ...(Object.keys(labels).length ? { labels } : {}) }
    }
    const correct = item.correct
    if (!isEmptyValue(correct)) {
      if (item.item_type === 'multiple_choice') out.correct = Array.isArray(correct) ? correct.map(String) : [String(correct)]
      else if (item.item_type === 'number' || item.item_type === 'likert') {
        const n = Number(correct)
        out.correct = Number.isFinite(n) ? n : null
      } else if (item.item_type === 'single_choice') out.correct = String(correct)
      // Open text has no scoring.
    }
    return out
  })
}

// ── Dashboard ──────────────────────────────────────────────────────────────

/**
 * The dashboard omits days without statements; fill the last `days` days
 * (oldest first, ending today in UTC) so the chart has an honest time axis.
 */
export function fillDailySeries(perDay: Array<{ day: string; n: number }>, days = 30, today = new Date()): Array<{ day: string; n: number }> {
  const counts = new Map(perDay.map((row) => [String(row.day).slice(0, 10), row.n]))
  const out: Array<{ day: string; n: number }> = []
  const end = Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate())
  for (let i = days - 1; i >= 0; i--) {
    const day = new Date(end - i * 86_400_000).toISOString().slice(0, 10)
    out.push({ day, n: counts.get(day) ?? 0 })
  }
  return out
}
