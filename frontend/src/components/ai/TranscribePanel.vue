<script setup lang="ts">
/**
 * TranscribePanel — "Transcribir" for one audio/video MediaFile. Only
 * education authors (teachers, curators of any city, staff) may queue a job
 * (403 otherwise), so the button is hidden for everyone else. Queues a
 * background job (local transcription on the server — the audio never goes to
 * the AI provider; the text sent for the summary has ID numbers, phones and
 * emails replaced by "[dato oculto]"), polls it every 3 s (bounded: after 20
 * min it says "sigue en cola, vuelve más tarde") and shows the transcript plus
 * the summary with copy buttons. On mount it reattaches to the caller's newest
 * job for this media instead of queueing another one. The transcript lives
 * only in the job result (never on the public media record). The server may
 * not have transcription installed: that failure is explained, not shown as
 * a crash.
 */
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { useAiJob } from '@/composables/useAiJob'
import { useAIAvailability } from '@/services/aiAvailability'
import { useAiError } from '@/composables/useAiError'
import { useToast } from '@/composables/useDialogs'
import { useAuthStore } from '@/stores/auth'
import { extractApiError } from '@/utils/apiError'
import { copyText } from '@/utils/clipboard'
import type { TranscriptSummary } from '@/types/ai'
import AiPanel from './AiPanel.vue'
import AiActionButton from '@/components/common/AiActionButton.vue'

const props = defineProps<{
  mediaId: string
  /** A legacy transcript stored on the media (`text_content`) before jobs kept it. */
  existingText?: string | null
}>()

const { t } = useI18n()
const toast = useToast()
const { isAvailable: aiAvailable } = useAIAvailability()
const { aiErrorMessage } = useAiError()
const auth = useAuthStore()
const { job, status, active, starting, attaching, startError, pollError, stale, start, attach, resume } = useAiJob()

/** Same rule as the API's education author. */
const canTranscribe = computed(() => !!auth.isEducationAuthor)
onMounted(() => {
  if (canTranscribe.value) void attach(props.mediaId)
})

const started = computed(() => starting.value || !!job.value || !!startError.value)

const statusText = computed(() => {
  if (starting.value) return t('ai.transcribe.status.starting')
  if (stale.value) return ''
  if (status.value === 'queued') return t('ai.transcribe.status.queued')
  if (status.value === 'running') return t('ai.transcribe.status.running')
  return ''
})

const errorText = computed(() => {
  const err = startError.value as { response?: { status?: number; data?: unknown } } | null
  if (err) {
    const code = err.response?.status
    if (code === 403) return t('ai.transcribe.errors.forbidden')
    if (code === 400) return extractApiError(err, t('ai.transcribe.errors.failed'))
    return aiErrorMessage(err)
  }
  if (pollError.value) return t('ai.transcribe.errors.poll')
  if (status.value === 'failed') {
    return /not installed|WITH_TRANSCRIPTION/i.test(job.value?.error || '')
      ? t('ai.transcribe.errors.notInstalled')
      : t('ai.transcribe.errors.failed')
  }
  return ''
})

const transcript = computed(() => job.value?.result?.transcript ?? '')
const summary = computed<TranscriptSummary | null>(() => job.value?.result?.summary ?? null)
const summaryLists = computed(() => {
  const s = summary.value
  if (!s) return []
  return (['topics', 'people', 'places', 'dates', 'possible_errors'] as const)
    .map((key) => ({ key, values: (s[key] ?? []).filter((v) => String(v).trim()) }))
    .filter((l) => l.values.length)
})

function summaryAsText(): string {
  const s = summary.value
  if (!s) return ''
  const lines = s.summary ? [s.summary, ''] : []
  for (const l of summaryLists.value) lines.push(`${t(`ai.transcribe.fields.${l.key}`)}: ${l.values.join(', ')}`)
  return lines.join('\n').trim()
}

async function copy(text: string) {
  if (!text) return
  if (await copyText(text)) toast.success(t('ai.transcribe.copied'))
  else toast.error(t('ai.transcribe.copyFailed'))
}

function run() {
  void start(props.mediaId)
}
</script>

<template>
  <div class="space-y-2" data-testid="transcribe-panel">
    <details v-if="existingText && !transcript" class="rounded-lg border border-gray-200 bg-white p-3 text-sm">
      <summary class="cursor-pointer min-h-11 flex items-center font-medium text-gray-800">{{ t('ai.transcribe.saved') }}</summary>
      <p class="mt-2 whitespace-pre-wrap text-gray-700 max-h-64 overflow-y-auto">{{ existingText }}</p>
      <button type="button" class="mt-2 min-h-11 px-3 rounded-lg border border-gray-300 text-sm font-medium hover:bg-gray-50" @click="copy(existingText)">
        {{ t('ai.transcribe.copyTranscript') }}
      </button>
    </details>

    <AiActionButton
      v-if="canTranscribe && aiAvailable && !attaching && (!started || (!active && !starting && status !== 'done'))"
      :label="existingText ? t('ai.transcribe.again') : t('ai.transcribe.button')"
      :loading-label="t('ai.transcribe.status.starting')"
      :loading="starting"
      :available="aiAvailable"
      data-action="transcribe"
      @click="run"
    />

    <AiPanel
      v-if="started"
      :title="t('ai.transcribe.title')"
      :loading="starting || (active && !stale && !pollError)"
      :loading-text="statusText"
      :error="errorText"
      :note="stale ? t('ai.transcribe.status.stale') : null"
    >
      <button
        v-if="(stale || pollError) && active"
        type="button"
        class="min-h-11 px-3 rounded-lg border border-gray-300 text-sm font-medium hover:bg-gray-50"
        data-action="check-again"
        @click="resume"
      >
        {{ t('ai.transcribe.checkAgain') }}
      </button>
      <template v-if="status === 'done'">
        <p v-if="!transcript" class="text-sm text-gray-700">{{ t('ai.transcribe.empty') }}</p>
        <section v-else class="rounded-lg bg-white border border-violet-200 p-3 space-y-2">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h4 class="text-sm font-semibold text-gray-900">{{ t('ai.transcribe.transcript') }}</h4>
            <button type="button" class="min-h-11 px-3 rounded-lg border border-gray-300 text-sm font-medium hover:bg-gray-50" data-action="copy-transcript" @click="copy(transcript)">
              {{ t('ai.transcribe.copyTranscript') }}
            </button>
          </div>
          <p class="text-sm text-gray-800 whitespace-pre-wrap max-h-72 overflow-y-auto" data-testid="transcript">{{ transcript }}</p>
          <p class="text-xs text-gray-500">{{ t('ai.transcribe.reviewNote') }}</p>
        </section>

        <section v-if="summary" class="rounded-lg bg-white border border-violet-200 p-3 space-y-2 text-sm">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h4 class="font-semibold text-gray-900">{{ t('ai.transcribe.summary') }}</h4>
            <button type="button" class="min-h-11 px-3 rounded-lg border border-gray-300 text-sm font-medium hover:bg-gray-50" data-action="copy-summary" @click="copy(summaryAsText())">
              {{ t('ai.transcribe.copySummary') }}
            </button>
          </div>
          <p v-if="summary.summary" class="text-gray-800">{{ summary.summary }}</p>
          <dl class="grid gap-2 sm:grid-cols-2">
            <div v-for="l in summaryLists" :key="l.key">
              <dt class="text-xs font-semibold uppercase tracking-wide text-gray-500">{{ t(`ai.transcribe.fields.${l.key}`) }}</dt>
              <dd class="mt-0.5 flex flex-wrap gap-1">
                <span v-for="(v, i) in l.values" :key="i" class="px-2 py-0.5 rounded-full bg-gray-100 text-gray-800 text-xs">{{ v }}</span>
              </dd>
            </div>
          </dl>
        </section>
        <p v-else-if="job?.result?.summary_error && transcript" class="text-xs text-gray-600">{{ t('ai.transcribe.summaryFailed') }}</p>
      </template>
      <details v-if="status === 'failed' && job?.error" class="text-xs text-gray-600">
        <summary class="cursor-pointer min-h-11 flex items-center">{{ t('ai.transcribe.details') }}</summary>
        <p class="mt-1 whitespace-pre-wrap">{{ job.error }}</p>
      </details>
    </AiPanel>
  </div>
</template>
