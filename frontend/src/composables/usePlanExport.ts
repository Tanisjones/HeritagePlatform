import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { filenameFromDisposition, PLAN_EXPORTS, planExportService, type PlanExportFormat } from '@/services/exports'
import { blobErrorMessage } from '@/services/learning'
import { saveBlob, slugifyFilename } from '@/utils/download'

/**
 * Download one lesson-plan export (V3 Fase 4). Same pattern as the SCORM
 * download: through the axios client (JWT header) as a blob, saved under the
 * server's Content-Disposition filename, with a slug fallback.
 */
export function usePlanExport() {
  const { t } = useI18n()
  /** Format currently downloading (one at a time). */
  const downloading = ref<PlanExportFormat | null>(null)
  const error = ref<string | null>(null)

  async function download(planId: string, format: PlanExportFormat, planTitle?: string): Promise<string | null> {
    if (!planId || downloading.value) return null
    error.value = null
    downloading.value = format
    try {
      const res = await planExportService.download(planId, format)
      const headers = (res.headers ?? {}) as Record<string, string | undefined>
      const name = filenameFromDisposition(headers['content-disposition'])
        || `${slugifyFilename(planTitle || '', 'lesson-plan')}-${PLAN_EXPORTS[format].suffix}`
      saveBlob(res.data as Blob, name)
      return name
    } catch (e) {
      error.value = await blobErrorMessage(e, t('exports.failed'))
      return null
    } finally {
      downloading.value = null
    }
  }

  return { downloading, error, download }
}
