/**
 * V3 Fase 4 — lesson-plan export formats beyond the hp-player packages
 * (SCORM/cmi5 stay in `lessonPackageService`, services/learning.ts).
 *
 * Every endpoint is a JWT-protected blob download:
 *   GET /lesson-plans/{id}/export-cc/            .imscc (IMS Common Cartridge 1.3)
 *   GET /lesson-plans/{id}/export-moodle-xml/    Moodle XML quiz
 *   GET /lesson-plans/{id}/export-gift/          GIFT (text)
 *   GET /lesson-plans/{id}/export-qti3/          IMS QTI 3.0 package (zip)
 *   GET /lesson-plans/{id}/export-pdf/?audience=teacher|participant
 * All but the participant PDF carry the answer key (education authors and
 * the plan's editors only — the server enforces it).
 */
import { sanitizeDownloadFilename } from '@/utils/download'
import api from './api'

export type PlanExportFormat = 'cc' | 'moodleXml' | 'gift' | 'qti3' | 'pdfTeacher' | 'pdfParticipant'

export interface PlanExportSpec {
  /** Action path segment under /lesson-plans/{id}/. */
  path: string
  params?: Record<string, string>
  /** Fallback filename suffix (the server's Content-Disposition wins). */
  suffix: string
  /** The download contains correct answers. */
  answerKey: boolean
  /** Only meaningful when the plan has questions (the server answers 400 otherwise). */
  needsQuestions: boolean
}

export const PLAN_EXPORTS: Record<PlanExportFormat, PlanExportSpec> = {
  cc: { path: 'export-cc', suffix: 'cc13.imscc', answerKey: true, needsQuestions: false },
  moodleXml: { path: 'export-moodle-xml', suffix: 'moodle.xml', answerKey: true, needsQuestions: true },
  gift: { path: 'export-gift', suffix: 'gift.txt', answerKey: true, needsQuestions: true },
  qti3: { path: 'export-qti3', suffix: 'qti30.zip', answerKey: true, needsQuestions: true },
  pdfTeacher: {
    path: 'export-pdf', params: { audience: 'teacher' }, suffix: 'guia-docente.pdf', answerKey: true, needsQuestions: false,
  },
  pdfParticipant: {
    path: 'export-pdf', params: { audience: 'participant' }, suffix: 'hoja-participante.pdf', answerKey: false,
    needsQuestions: false,
  },
}

export const planExportService = {
  download: (planId: string, format: PlanExportFormat) => {
    const spec = PLAN_EXPORTS[format]
    return api.get<Blob>(`/lesson-plans/${planId}/${spec.path}/`, { params: spec.params, responseType: 'blob' })
  },
}

/** Filename out of a Content-Disposition header (RFC 6266 `filename*` first). */
export function filenameFromDisposition(disposition?: string | null): string | null {
  if (!disposition) return null
  const star = /filename\*\s*=\s*(?:UTF-8'[^']*')?([^;]+)/i.exec(disposition)
  if (star?.[1]) {
    try {
      const decoded = sanitizeDownloadFilename(decodeURIComponent(star[1].trim().replace(/^"|"$/g, '')))
      if (decoded) return decoded
    } catch {
      /* fall through to the plain parameter */
    }
  }
  const plain = /filename\s*=\s*"?([^";]+)"?/i.exec(disposition)
  // Never let a header pick a path or smuggle control characters.
  return sanitizeDownloadFilename(plain?.[1]) || null
}
