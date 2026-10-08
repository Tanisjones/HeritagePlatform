import { computed, getCurrentScope, onScopeDispose, ref } from 'vue'
import { aiJobService } from '@/services/aiAssistants'
import { isAbortError } from '@/services/aiStream'
import type { AiJob } from '@/types/ai'

/**
 * A background AI job (V3 Fase 2: transcription) — create it, then poll
 * GET /ai/jobs/{id}/ every few seconds until it is `done` or `failed`.
 * Polling stops on its own at a terminal status, on `stop()`, and when the
 * owning component unmounts (the in-flight request is aborted too). A few
 * transient poll failures in a row are tolerated (flaky mobile network)
 * before giving up with `pollError`.
 */
export interface AiJobDeps {
  create: (mediaId: string, language?: string) => Promise<AiJob>
  get: (id: string, signal?: AbortSignal) => Promise<AiJob>
}

export const JOB_POLL_MS = 3000
const MAX_POLL_FAILURES = 3

export function useAiJob(deps: Partial<AiJobDeps> = {}, intervalMs = JOB_POLL_MS) {
  const create = deps.create ?? aiJobService.transcribe
  const get = deps.get ?? aiJobService.get

  const job = ref<AiJob | null>(null)
  const starting = ref(false)
  /** The create request failed (axios error — the view maps it). */
  const startError = ref<unknown>(null)
  /** Polling gave up (network). */
  const pollError = ref(false)

  let timer: ReturnType<typeof setTimeout> | null = null
  let controller: AbortController | null = null
  let failures = 0
  let disposed = false

  const status = computed(() => job.value?.status ?? null)
  const active = computed(() => status.value === 'queued' || status.value === 'running')

  function clear() {
    if (timer) clearTimeout(timer)
    timer = null
    controller?.abort()
    controller = null
  }

  function schedule() {
    if (disposed || !active.value) return
    timer = setTimeout(poll, intervalMs)
  }

  async function poll() {
    timer = null
    const id = job.value?.id
    if (!id || disposed) return
    controller = new AbortController()
    try {
      job.value = await get(id, controller.signal)
      failures = 0
    } catch (err) {
      if (isAbortError(err) || disposed) return
      failures += 1
      if (failures >= MAX_POLL_FAILURES) {
        pollError.value = true
        return
      }
    } finally {
      controller = null
    }
    schedule()
  }

  async function start(mediaId: string, language?: string) {
    if (starting.value || active.value) return
    clear()
    disposed = false
    starting.value = true
    startError.value = null
    pollError.value = false
    failures = 0
    job.value = null
    try {
      job.value = await create(mediaId, language)
      schedule()
    } catch (err) {
      startError.value = err
    } finally {
      starting.value = false
    }
  }

  /** Stop polling (the job itself keeps running server-side). */
  function stop() {
    disposed = true
    clear()
  }

  if (getCurrentScope()) onScopeDispose(stop)

  return { job, status, active, starting, startError, pollError, start, stop }
}
