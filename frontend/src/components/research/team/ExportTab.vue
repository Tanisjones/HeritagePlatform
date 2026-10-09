<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { studyService } from '@/services/research'
import { canWriteData } from '@/composables/useResearchRole'
import { readBlobError, saveBlob, slugifyFilename } from '@/utils/download'
import AppButton from '@/components/common/AppButton.vue'
import type { Study } from '@/types/research'

const props = defineProps<{ study: Study }>()
const { t } = useI18n()

const downloading = ref(false)
const error = ref<string | null>(null)
const canExport = computed(() => canWriteData(props.study.my_role))

const FILES = ['participants', 'instruments', 'evidence', 'statements', 'codebook', 'readme'] as const

function filenameFrom(disposition: string | undefined): string | null {
  if (!disposition) return null
  const star = /filename\*=(?:UTF-8'')?([^;]+)/i.exec(disposition)
  if (star?.[1]) {
    try {
      return decodeURIComponent(star[1].trim().replace(/^"|"$/g, ''))
    } catch {
      /* fall through */
    }
  }
  const plain = /filename="?([^";]+)"?/i.exec(disposition)
  return plain?.[1] ?? null
}

async function download() {
  error.value = null
  downloading.value = true
  try {
    const res = await studyService.exportZip(props.study.id)
    const name = filenameFrom(res.headers?.['content-disposition'] as string | undefined)
      || `${slugifyFilename(props.study.title, 'study')}-export.zip`
    saveBlob(res.data as Blob, name)
  } catch (e) {
    error.value = await readBlobError(e, t('research.team.export.error'))
    // DRF answers JSON ({"detail": ...}) even for blob requests.
    try {
      const parsed = JSON.parse(error.value)
      if (parsed && typeof parsed.detail === 'string') error.value = parsed.detail
    } catch {
      /* not JSON */
    }
  } finally {
    downloading.value = false
  }
}
</script>

<template>
  <div class="space-y-4">
    <section class="rounded-lg bg-white p-5 shadow-sm space-y-3" aria-labelledby="export-title">
      <h3 id="export-title" class="font-semibold text-gray-900">{{ t('research.team.export.title') }}</h3>
      <p class="text-sm text-gray-700">{{ t('research.team.export.intro') }}</p>
      <ul class="list-disc space-y-1 pl-6 text-sm text-gray-700">
        <li v-for="f in FILES" :key="f"><span class="font-mono text-xs">{{ t(`research.team.export.files.${f}.name`) }}</span> — {{ t(`research.team.export.files.${f}.help`) }}</li>
      </ul>
      <p class="rounded-lg bg-primary-50 p-3 text-sm text-primary-900">{{ t('research.team.export.consentOnly') }}</p>
      <p class="text-xs text-gray-500">{{ t('research.team.export.logged') }}</p>
      <AppButton v-if="canExport" class="min-h-11" :loading="downloading" @click="download">{{ t('research.team.export.download') }}</AppButton>
      <p v-else class="text-sm text-gray-500">{{ t('research.team.export.assistantNote') }}</p>
      <p v-if="error" role="alert" class="text-sm text-red-700">{{ error }}</p>
    </section>
  </div>
</template>
