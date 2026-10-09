/**
 * Level / language summaries of a heritage item (V3 Fase 2). Learners only
 * ever see APPROVED summaries (the API filters, and so do we — an education
 * author's list also carries drafts); without one, the item's own
 * description is the fallback. Pure helpers, exported for tests.
 */
import type { ItemSummary, SummaryLevel } from '@/types/ai'

export const SUMMARY_LEVELS: SummaryLevel[] = ['easy', 'general', 'advanced']
export const SUMMARY_LANGUAGES = ['es', 'en'] as const

/** 'es-EC' → 'es'. */
export function baseLanguage(locale: string | null | undefined): string {
  return String(locale || 'es').toLowerCase().split(/[-_]/)[0] || 'es'
}

/** The summary for a level + language, any status (authors' view). */
export function findSummary(list: ItemSummary[], level: SummaryLevel, language: string): ItemSummary | null {
  const lang = baseLanguage(language)
  return list.find((s) => s.level === level && baseLanguage(s.language) === lang) ?? null
}

/** The summary a learner may read: approved only. */
export function approvedSummary(list: ItemSummary[], level: SummaryLevel, language: string): ItemSummary | null {
  const s = findSummary(list, level, language)
  return s && s.status === 'approved' ? s : null
}

export interface SummaryDisplay {
  text: string
  /** Where the text comes from: an approved summary, or the description fallback. */
  source: 'summary' | 'description'
  summary: ItemSummary | null
}

export function summaryForDisplay(
  list: ItemSummary[],
  level: SummaryLevel,
  language: string,
  description: string,
): SummaryDisplay {
  const s = approvedSummary(list, level, language)
  return s ? { text: s.text, source: 'summary', summary: s } : { text: description || '', source: 'description', summary: null }
}

/** Does the public get anything level-specific in this language? */
export function hasApprovedIn(list: ItemSummary[], language: string): boolean {
  const lang = baseLanguage(language)
  return list.some((s) => s.status === 'approved' && baseLanguage(s.language) === lang)
}

/** Approve is offered for a draft, to curators of the ITEM's city only. */
export function canApproveSummary(summary: ItemSummary | null, isCuratorOfItemCity: boolean): boolean {
  return !!summary && summary.status === 'draft' && isCuratorOfItemCity
}

/**
 * Edit / regenerate: a draft (or a missing summary) is any education author's
 * to work on; an APPROVED one only a curator of the item's city may change
 * (the API answers 403 to anyone else).
 */
export function canChangeSummary(summary: ItemSummary | null, isCuratorOfItemCity: boolean): boolean {
  return !summary || summary.status !== 'approved' || isCuratorOfItemCity
}

/** Put the server's copy of a summary in the list (replace by id, or by level+language). */
export function upsertSummary(list: ItemSummary[], summary: ItemSummary): ItemSummary[] {
  const rest = list.filter(
    (s) =>
      s.id !== summary.id &&
      !(s.level === summary.level && baseLanguage(s.language) === baseLanguage(summary.language)),
  )
  return [...rest, summary]
}
