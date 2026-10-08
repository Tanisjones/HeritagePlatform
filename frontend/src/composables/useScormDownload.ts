import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { teacherService } from '@/services/api'
import { saveBlob, slugifyFilename } from '@/utils/download'

/**
 * Download a heritage item's SCORM package. The endpoint requires JWT, so it
 * must go through the axios client (Authorization header) as a blob — a plain
 * <a href> navigation carries no token and 401s. Shared by /learn cards and
 * the heritage detail sidebar; callers should only offer it to signed-in users.
 */
export function useScormDownload(errorKey = 'heritage.detail.downloadScormError') {
  const { t } = useI18n()
  /** Heritage item id currently downloading (one at a time). */
  const downloadingId = ref<string | null>(null)
  const error = ref<string | null>(null)

  async function downloadScorm(heritageItemId: string, title?: string): Promise<boolean> {
    if (!heritageItemId || downloadingId.value) return false
    error.value = null
    downloadingId.value = heritageItemId
    try {
      const res = await teacherService.downloadScormPackage(heritageItemId, 'scorm12')
      saveBlob(res.data as Blob, `${slugifyFilename(title || '', 'heritage')}-scorm12.zip`)
      return true
    } catch {
      error.value = t(errorKey)
      return false
    } finally {
      downloadingId.value = null
    }
  }

  return { downloadingId, error, downloadScorm }
}
