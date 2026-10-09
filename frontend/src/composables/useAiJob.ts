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
 *
 * Polling is bounded: after JOB_MAX_POLL_MS without a terminal status it
 * stops with `stale` ("sigue en cola, vuelve más tarde"); `resume()` checks
 * again. `attach(media)` (on mount) picks up the caller's newest job for that
 * media instead of queueing another one: a queued/running job is followed,
 * else the newest finished result is shown.
 */
export interface AiJobDeps {
  create: (mediaId: string, language?: string) => Promise<AiJob>
  get: (id: string, signal?: AbortSignal) => Promise<AiJob>
  /** The caller's jobs for a media file, newest first. */
  list: (mediaId: string, signal?: AbortSignal) => Promise<AiJob[]>
}

export const JOB_POLL_MS = 3000
/** Stop polling after 20 minutes without a result. */
export const JOB_MAX_POLL_MS = 20 * 60 * 1000
const MAX_POLL_FAILURES = 3

export function useAiJob(deps: Partial<AiJobDeps> = {}, intervalMs = JOB_POLL_MS, maxPollMs = JOB_MAX_POLL_MS) {
  const create = deps.create ?? aiJobService.transcribe
  const get = deps.get ?? aiJobService.get
  const list = deps.list ?? aiJobService.listForMedia

  const job = ref<AiJob | null>(null)
  const starting = ref(false)
  /** The create request failed (axios error — the view maps it). */
  const startError = ref<unknown>(null)
  /** Polling gave up (network). */
  const pollError = ref(false)
  /** Still queued/running after the polling budget: check back later. */
  const stale = ref(false)
  /** Looking for an existing job of this media (on mount). */
  const attaching = ref(false)

  let timer: ReturnType<typeof setTimeout> | null = null
  let controller: AbortController | null = null
  let attachController: AbortController | null = null
  let failures = 0
  let disposed = false
  let polledMs = 0

  const status = computed(() => job.value?.status ?? null)
  const active = computed(() => status.value === 'queued' || status.value === 'running')

  function clear() {
    if (timer) clearTimeout(timer)
    timer = null
    controller?.abort()
    controller = null
    attachController?.abort()
    attachController = null
  }

  function schedule() {
    if (disposed || !active.value) return
    if (polledMs >= maxPollMs) {
      stale.value = true
      return
    }
    polledMs += intervalMs
    timer = setTimeout(poll, intervalMs)
  }

  function beginPolling() {
    polledMs = 0
    stale.value = false
    failures = 0
    pollError.value = false
    schedule()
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
      beginPolling()
    } catch (err) {
      startError.value = err
    } finally {
      starting.value = false
    }
  }

  /**
   * Reattach to this media's newest job (the caller's own): follow a
   * queued/running one, or show the newest finished result. Errors are
   * silent — the "Transcribir" button is still there.
   */
  async function attach(mediaId: string) {
    if (job.value || starting.value || attaching.value) return
    attaching.value = true
    disposed = false
    const own = new AbortController()
    attachController = own
    try {
      const jobs = await list(mediaId, own.signal)
      if (disposed || job.value || starting.value) return
      const running = jobs.find((j) => j.status === 'queued' || j.status === 'running')
      const done = jobs.find((j) => j.status === 'done')
      const pick = running ?? done ?? null
      if (pick) {
        job.value = pick
        if (running) beginPolling()
      }
    } catch {
      /* no history (offline, 403): start fresh */
    } finally {
      if (attachController === own) attachController = null
      attaching.value = false
    }
  }

  /** "Comprobar de nuevo" after `stale` / `pollError`. */
  function resume() {
    if (!job.value || !active.value || timer || controller) return
    disposed = false
    beginPolling()
  }

  /** Stop polling (the job itself keeps running server-side). */
  function stop() {
    disposed = true
    clear()
  }

  if (getCurrentScope()) onScopeDispose(stop)

  return { job, status, active, starting, attaching, startError, pollError, stale, start, attach, resume, stop }
}
