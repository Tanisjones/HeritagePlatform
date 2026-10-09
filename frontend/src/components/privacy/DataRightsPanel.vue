<script setup lang="ts">
import { nextTick, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useAuthStore } from '@/stores/auth'
import { useOutboxStore } from '@/stores/outbox'
import { useToast } from '@/composables/useDialogs'
import { saveBlob } from '@/utils/download'
import {
  defaultExportFilename,
  filenameFromContentDisposition,
  privacyService,
  wipeLocalUserData,
} from '@/services/privacy'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import DeleteAccountDialog from './DeleteAccountDialog.vue'

/**
 * "Tus datos" — the account holder's data rights (access/portability and
 * erasure) in the profile tab of the account hub.
 */
const { t } = useI18n()
const router = useRouter()
const auth = useAuthStore()
const outbox = useOutboxStore()
const toast = useToast()

const exporting = ref(false)
const exportError = ref('')
const exportDone = ref('')
const dialogOpen = ref(false)
const deleteButton = ref<HTMLButtonElement | null>(null)

async function downloadMyData() {
  if (exporting.value) return
  exporting.value = true
  exportError.value = ''
  exportDone.value = ''
  try {
    const res = await privacyService.exportMyData()
    const header = (res.headers?.['content-disposition'] ?? res.headers?.['Content-Disposition']) as string | undefined
    const filename = filenameFromContentDisposition(header, defaultExportFilename())
    const blob = res.data instanceof Blob ? res.data : new Blob([JSON.stringify(res.data)], { type: 'application/json' })
    saveBlob(blob, filename)
    exportDone.value = t('privacy.export.done', { file: filename })
  } catch (err) {
    const status = (err as { response?: { status?: number } })?.response?.status
    exportError.value = status === 429 ? t('privacy.delete.errors.throttled') : t('privacy.export.error')
  } finally {
    exporting.value = false
  }
}

function closeDialog() {
  dialogOpen.value = false
  void nextTick(() => deleteButton.value?.focus())
}

async function onDeleted() {
  const userId = auth.user?.id
  dialogOpen.value = false
  // Local traces of this person on the device: queued drafts, the research
  // statement queue, then the session itself (logout also clears the AI
  // conversations, walk progress and the service-worker caches).
  if (userId !== undefined && userId !== null) await outbox.purgeOwner(userId)
  wipeLocalUserData()
  auth.logout()
  toast.success(t('privacy.delete.done'), 12000)
  await router.push({ path: '/', query: { cuenta: 'eliminada' } })
}
</script>

<template>
  <section class="mt-8 bg-white rounded-2xl border border-gray-200 p-5 sm:p-6" aria-labelledby="data-rights-title" data-testid="data-rights">
    <h2 id="data-rights-title" class="text-xl font-display font-bold text-gray-900">{{ t('privacy.panel.title') }}</h2>
    <p class="mt-1 text-sm text-gray-600">
      {{ t('privacy.panel.intro') }}
      <RouterLink to="/privacidad" class="inline-block py-1 font-medium text-primary-700 underline">{{ t('privacy.policyLink') }}</RouterLink>
    </p>

    <div class="mt-5 grid gap-5 md:grid-cols-2">
      <div>
        <h3 class="text-base font-semibold font-sans text-gray-900">{{ t('privacy.export.title') }}</h3>
        <p class="mt-1 text-sm text-gray-600">{{ t('privacy.export.description') }}</p>
        <button
          type="button"
          class="mt-3 inline-flex items-center gap-2 min-h-11 px-4 rounded-lg border border-primary-200 bg-primary-50 font-medium text-primary-800 hover:bg-primary-100 disabled:opacity-60"
          :disabled="exporting"
          :aria-busy="exporting ? 'true' : 'false'"
          data-testid="export-my-data"
          @click="downloadMyData"
        >
          <BaseSpinner v-if="exporting" class="h-4 w-4" />
          {{ exporting ? t('privacy.export.downloading') : t('privacy.export.button') }}
        </button>
        <p v-if="exportDone" class="mt-2 text-sm text-green-800" role="status">{{ exportDone }}</p>
        <p v-if="exportError" class="mt-2 text-sm text-red-700" role="alert">{{ exportError }}</p>
      </div>

      <div>
        <h3 class="text-base font-semibold font-sans text-gray-900">{{ t('privacy.delete.sectionTitle') }}</h3>
        <p class="mt-1 text-sm text-gray-600">{{ t('privacy.delete.sectionDescription') }}</p>
        <button
          ref="deleteButton"
          type="button"
          class="mt-3 inline-flex items-center min-h-11 px-4 rounded-lg border border-red-300 bg-white font-medium text-red-800 hover:bg-red-50"
          aria-haspopup="dialog"
          data-testid="open-delete-account"
          @click="dialogOpen = true"
        >
          {{ t('privacy.delete.open') }}
        </button>
      </div>
    </div>

    <DeleteAccountDialog v-if="dialogOpen" @close="closeDialog" @deleted="onDeleted" />
  </section>
</template>
