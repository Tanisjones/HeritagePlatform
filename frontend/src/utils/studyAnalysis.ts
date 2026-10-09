/**
 * Formatting helpers of the study analysis panel (pure, unit-tested). The
 * server suppresses statistics of cells with fewer than `min_cell`
 * participants (`too_few`); those render as "— (n<5)", never as 0.
 */
import type { AnalysisCell, PrePostRow, ProcessMetric } from '@/types/studyAnalysis'

export function formatNumber(value: number | null | undefined, digits = 1, locale = 'es'): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  return value.toLocaleString(locale, { minimumFractionDigits: digits, maximumFractionDigits: digits })
}

/** The suppressed-cell marker, e.g. "— (n<5)". */
export function tooFewLabel(minCell: number): string {
  return `— (n<${minCell})`
}

/** A mean, or the suppressed marker. */
export function formatMean(cell: AnalysisCell, minCell: number, locale = 'es'): string {
  if (cell.too_few || cell.mean === null) return cell.too_few ? tooFewLabel(minCell) : '—'
  return formatNumber(cell.mean, 1, locale)
}

/** "mean ± sd", or the suppressed marker. */
export function formatMeanSd(cell: AnalysisCell, minCell: number, locale = 'es'): string {
  if (cell.too_few || cell.mean === null) return cell.too_few ? tooFewLabel(minCell) : '—'
  const sign = cell.mean > 0 ? '+' : ''
  return `${sign}${formatNumber(cell.mean, 1, locale)} ± ${formatNumber(cell.sd ?? 0, 1, locale)}`
}

export function formatEffect(value: number | null | undefined, locale = 'es'): string {
  return formatNumber(value ?? null, 2, locale)
}

export function formatProcess(metric: ProcessMetric | null, minCell: number, locale = 'es'): string {
  if (!metric) return tooFewLabel(minCell)
  return `${formatNumber(metric.mean, 1, locale)} ± ${formatNumber(metric.sd, 1, locale)} · ${metric.share_any}%`
}

/** Bar width (%) of a 0–100 score; null when the cell is suppressed. */
export function barWidth(cell: AnalysisCell): number | null {
  if (cell.too_few || cell.mean === null) return null
  return Math.max(0, Math.min(100, cell.mean))
}

/** Rows worth a bar comparison: overall first, then each condition. */
export function comparisonRows(overall: PrePostRow, byCondition: PrePostRow[]): PrePostRow[] {
  return byCondition.length > 1 ? [...byCondition, overall] : [overall, ...byCondition]
}

/** Conventional reading of an effect size magnitude (|d| or |g|). */
export function effectMagnitudeKey(value: number | null | undefined): string | null {
  if (value === null || value === undefined || !Number.isFinite(value)) return null
  const v = Math.abs(value)
  if (v < 0.2) return 'studyAnalysis.analysis.magnitude.negligible'
  if (v < 0.5) return 'studyAnalysis.analysis.magnitude.small'
  if (v < 0.8) return 'studyAnalysis.analysis.magnitude.medium'
  return 'studyAnalysis.analysis.magnitude.large'
}
