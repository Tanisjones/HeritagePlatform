import { describe, expect, it } from 'vitest'
import {
  cleanAnswers,
  cleanObservations,
  fillDailySeries,
  normaliseInstrumentItems,
  normaliseObservationForm,
  slugifyCode,
  validateAnswers,
  validateInstrumentItems,
  validateObservationForm,
  validateObservations,
} from '@/utils/researchForms'
import type { InstrumentItem, ObservationField } from '@/types/research'

const item = (over: Partial<InstrumentItem>): InstrumentItem => ({
  code: 'q', item_type: 'text', prompt: '¿?', options: [], scale: {}, required: true, ...over,
})

const OPTIONS = [{ value: 'xvi', label: 'XVI' }, { value: 'xix', label: 'XIX' }]

describe('questionnaire answers', () => {
  const items = [
    item({ code: 'q1', item_type: 'likert', scale: { min: 1, max: 5 } }),
    item({ code: 'q2', item_type: 'single_choice', options: OPTIONS }),
    item({ code: 'q3', item_type: 'multiple_choice', options: OPTIONS, required: false }),
    item({ code: 'q4', item_type: 'number' }),
    item({ code: 'q5', item_type: 'text', required: false }),
  ]

  it('flags every missing required answer', () => {
    expect(validateAnswers(items, {})).toEqual({ q1: 'required', q2: 'required', q4: 'required' })
  })

  it('accepts a valid set and enforces types/ranges', () => {
    expect(validateAnswers(items, { q1: 3, q2: 'xvi', q3: ['xix'], q4: 12, q5: 'hola' })).toEqual({})
    expect(validateAnswers(items, { q1: 9, q2: 'otro', q3: ['zzz'], q4: Number.NaN })).toEqual({
      q1: 'integerRange', q2: 'notAnOption', q3: 'notAnOption', q4: 'number',
    })
    expect(validateAnswers([item({ code: 't', item_type: 'text' })], { t: 'x'.repeat(5001) })).toEqual({ t: 'tooLong' })
  })

  it('treats an empty multiple choice as unanswered', () => {
    expect(validateAnswers([item({ code: 'm', item_type: 'multiple_choice', options: OPTIONS })], { m: [] })).toEqual({ m: 'required' })
  })

  it('cleans the payload: trims text, drops empty and unknown answers', () => {
    expect(cleanAnswers(items, { q1: 4, q2: 'xvi', q3: [], q5: '  hola  ', extra: 'x' } as never)).toEqual({ q1: 4, q2: 'xvi', q5: 'hola' })
  })
})

describe('observation values', () => {
  const fields: ObservationField[] = [
    { code: 'oficio', label: 'Oficio', type: 'single_choice', required: true, options: [{ value: 'telar', label: 'Telar' }] },
    { code: 'activo', label: '¿Activo?', type: 'boolean', required: true },
    { code: 'n', label: 'Personas', type: 'number' },
  ]

  it('requires required fields, but a boolean false is an answer', () => {
    expect(validateObservations(fields, {})).toEqual({ oficio: 'required', activo: 'required' })
    expect(validateObservations(fields, { oficio: 'telar', activo: false })).toEqual({})
  })

  it('rejects values outside the definition', () => {
    expect(validateObservations(fields, { oficio: 'otro', activo: 'si', n: '3' })).toEqual({
      oficio: 'notAnOption', activo: 'boolean', n: 'number',
    })
  })

  it('cleans: keeps false, drops empties', () => {
    expect(cleanObservations(fields, { oficio: 'telar', activo: false, n: null })).toEqual({ oficio: 'telar', activo: false })
  })
})

describe('observation-form builder validation', () => {
  it('accepts a well-formed definition', () => {
    expect(validateObservationForm([
      { code: 'oficio', label: 'Oficio', type: 'single_choice', options: [{ value: 'telar', label: 'Telar' }] },
      { code: 'nota_extra', label: 'Extra', type: 'text' },
    ])).toEqual({})
  })

  it('reports codes, labels and options per row', () => {
    const errors = validateObservationForm([
      { code: '', label: '', type: 'text' },
      { code: 'a b', label: 'X', type: 'text' },
      { code: 'dup', label: 'X', type: 'text' },
      { code: 'dup', label: 'Y', type: 'multiple_choice', options: [] },
      { code: 'c', label: 'Z', type: 'single_choice', options: [{ value: 'v', label: '' }] },
      { code: 'd', label: 'W', type: 'single_choice', options: [{ value: 'v', label: 'A' }, { value: 'v', label: 'B' }] },
    ])
    expect(errors).toEqual({
      '0.code': 'codeRequired',
      '0.label': 'labelRequired',
      '1.code': 'codeFormat',
      '3.code': 'codeDuplicate',
      '3.options': 'optionsRequired',
      '4.options': 'optionIncomplete',
      '5.options': 'optionDuplicate',
    })
  })

  it('normalises: trims and strips options from non-choice fields', () => {
    expect(normaliseObservationForm([
      { code: ' a ', label: ' A ', type: 'text', options: [{ value: 'x', label: 'y' }] },
      { code: 'b', label: 'B', type: 'single_choice', required: true, options: [{ value: ' v ', label: ' L ' }] },
    ])).toEqual([
      { code: 'a', label: 'A', type: 'text', required: false },
      { code: 'b', label: 'B', type: 'single_choice', required: true, options: [{ value: 'v', label: 'L' }] },
    ])
  })

  it('derives column-safe codes from labels', () => {
    expect(slugifyCode('¿Oficio artesanal?')).toBe('oficio_artesanal')
    expect(slugifyCode('???')).toBe('campo')
  })
})

describe('instrument items', () => {
  it('validates likert scales, prompts and choice options', () => {
    expect(validateInstrumentItems([
      item({ code: 'q1', item_type: 'likert', scale: { min: 5, max: 1 } }),
      item({ code: 'q2', item_type: 'likert', scale: { min: 1, max: 12 } }),
      item({ code: 'q3', prompt: '  ' }),
      item({ code: 'q4', item_type: 'single_choice', options: [] }),
    ])).toEqual({ '1.scale': 'scaleInvalid', '0.scale': 'scaleInvalid', '2.prompt': 'promptRequired', '3.options': 'optionsRequired' })
  })

  it('normalises order, scale labels and correct answers by type', () => {
    const [likert, single, multi, text] = normaliseInstrumentItems([
      item({ code: 'a', item_type: 'likert', scale: { min: 1, max: 5, labels: { '1': 'Nada', '5': '' } }, correct: '4' }),
      item({ code: 'b', item_type: 'single_choice', options: OPTIONS, correct: 'xvi' }),
      item({ code: 'c', item_type: 'multiple_choice', options: OPTIONS, correct: 'xix' }),
      item({ code: 'd', item_type: 'text', correct: 'ignored' }),
    ])
    expect(likert).toMatchObject({ order: 0, scale: { min: 1, max: 5, labels: { '1': 'Nada' } }, correct: 4, options: [] })
    expect(single).toMatchObject({ order: 1, correct: 'xvi', scale: {} })
    expect(multi!.correct).toEqual(['xix'])
    expect(text!.correct).toBeNull()
  })
})

describe('dashboard series', () => {
  it('fills the missing days with zeros, oldest first', () => {
    const series = fillDailySeries([{ day: '2026-10-07', n: 3 }, { day: '2026-10-08', n: 1 }], 5, new Date('2026-10-08T15:00:00Z'))
    expect(series).toEqual([
      { day: '2026-10-04', n: 0 },
      { day: '2026-10-05', n: 0 },
      { day: '2026-10-06', n: 0 },
      { day: '2026-10-07', n: 3 },
      { day: '2026-10-08', n: 1 },
    ])
  })
})
