import { describe, it, expect, vi, afterEach, beforeEach } from 'vitest'
import { defineComponent, h } from 'vue'
import { mount, flushPromises } from '@vue/test-utils'
import { useAiJob, JOB_POLL_MS, type AiJobDeps } from '@/composables/useAiJob'
import type { AiJob, AiJobStatus } from '@/types/ai'

const jobOf = (status: AiJobStatus, over: Partial<AiJob> = {}): AiJob => ({
  id: 'job-1', kind: 'transcribe', status, params: {}, result: null, error: '',
  created_at: '', started_at: null, finished_at: null, ...over,
})

/** Mount a tiny host so the composable is owned by a component (unmount = dispose). */
function host(deps: Partial<AiJobDeps>) {
  let api!: ReturnType<typeof useAiJob>
  const Host = defineComponent({
    setup() {
      api = useAiJob(deps)
      return () => h('div')
    },
  })
  const wrapper = mount(Host)
  return { wrapper, api: () => api }
}

describe('useAiJob polling', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('polls every 3 s until done, then stops', async () => {
    const create = vi.fn(async () => jobOf('queued'))
    const get = vi
      .fn()
      .mockResolvedValueOnce(jobOf('running'))
      .mockResolvedValueOnce(jobOf('done', { result: { transcript: 'Había una vez…', summary: { topics: ['leyenda'] } } }))
    const { api } = host({ create, get })
    await api().start('media-1')
    expect(create).toHaveBeenCalledWith('media-1', undefined)
    expect(api().active.value).toBe(true)
    expect(get).not.toHaveBeenCalled()

    await vi.advanceTimersByTimeAsync(JOB_POLL_MS)
    expect(get).toHaveBeenCalledTimes(1)
    expect(api().status.value).toBe('running')

    await vi.advanceTimersByTimeAsync(JOB_POLL_MS)
    expect(get).toHaveBeenCalledTimes(2)
    expect(api().status.value).toBe('done')
    expect(api().job.value?.result?.transcript).toBe('Había una vez…')

    await vi.advanceTimersByTimeAsync(JOB_POLL_MS * 5)
    expect(get).toHaveBeenCalledTimes(2) // terminal: no more polling
  })

  it('stops at failed and keeps the error', async () => {
    const get = vi.fn(async () => jobOf('failed', { error: 'Local transcription is not installed' }))
    const { api } = host({ create: async () => jobOf('queued'), get })
    await api().start('m')
    await vi.advanceTimersByTimeAsync(JOB_POLL_MS)
    expect(api().status.value).toBe('failed')
    expect(api().active.value).toBe(false)
    await vi.advanceTimersByTimeAsync(JOB_POLL_MS * 3)
    expect(get).toHaveBeenCalledTimes(1)
  })

  it('unmounting stops polling and aborts the in-flight request', async () => {
    let signal: AbortSignal | undefined
    const get = vi.fn(
      (_id: string, s?: AbortSignal) =>
        new Promise<AiJob>((_resolve, reject) => {
          signal = s
          s?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')))
        }),
    )
    const { api, wrapper } = host({ create: async () => jobOf('queued'), get })
    await api().start('m')
    await vi.advanceTimersByTimeAsync(JOB_POLL_MS)
    expect(get).toHaveBeenCalledTimes(1)
    wrapper.unmount()
    expect(signal?.aborted).toBe(true)
    await vi.advanceTimersByTimeAsync(JOB_POLL_MS * 3)
    expect(get).toHaveBeenCalledTimes(1)
  })

  it('unmounting between polls cancels the next one', async () => {
    const get = vi.fn(async () => jobOf('running'))
    const { api, wrapper } = host({ create: async () => jobOf('queued'), get })
    await api().start('m')
    wrapper.unmount()
    await vi.advanceTimersByTimeAsync(JOB_POLL_MS * 3)
    expect(get).not.toHaveBeenCalled()
  })

  it('tolerates a transient poll failure, gives up after three in a row; create errors are kept', async () => {
    const get = vi
      .fn()
      .mockRejectedValueOnce({ message: 'Network Error' })
      .mockResolvedValueOnce(jobOf('running'))
      .mockRejectedValue({ message: 'Network Error' })
    const { api } = host({ create: async () => jobOf('queued'), get })
    await api().start('m')
    await vi.advanceTimersByTimeAsync(JOB_POLL_MS * 2)
    expect(api().status.value).toBe('running')
    expect(api().pollError.value).toBe(false)
    await vi.advanceTimersByTimeAsync(JOB_POLL_MS * 3)
    expect(api().pollError.value).toBe(true)
    const calls = get.mock.calls.length
    await vi.advanceTimersByTimeAsync(JOB_POLL_MS * 3)
    expect(get.mock.calls.length).toBe(calls)

    const failing = host({
      create: async () => {
        throw { response: { status: 503, data: { code: 'ai_unavailable' } } }
      },
      get,
    })
    await failing.api().start('m')
    expect(failing.api().startError.value).toMatchObject({ response: { status: 503 } })
    expect(failing.api().job.value).toBeNull()
  })
})

describe('TranscribePanel', () => {
  it('shows the transcript and summary when done, and explains a missing transcriber', async () => {
    vi.useFakeTimers()
    const transcribe = vi.fn(async () => jobOf('queued'))
    const getJob = vi.fn(async () =>
      jobOf('done', {
        result: {
          transcript: 'Mi abuela contaba la leyenda del Chimborazo.',
          summary: { summary: 'Leyenda familiar.', topics: ['leyenda'], people: ['abuela'], places: ['Chimborazo'], dates: [] },
        },
      }),
    )
    vi.doMock('@/services/aiAssistants', () => ({ aiJobService: { transcribe, get: getJob } }))
    vi.doMock('@/services/aiAvailability', async () => {
      const { ref } = await import('vue')
      const isAvailable = ref(true)
      return { useAIAvailability: () => ({ isAvailable, markUnavailable: vi.fn() }) }
    })
    vi.resetModules()
    const { default: Panel } = await import('@/components/ai/TranscribePanel.vue')
    const w = mount(Panel, { props: { mediaId: 'audio-1' } })
    await w.find('[data-action="transcribe"] button').trigger('click')
    await flushPromises()
    expect(transcribe).toHaveBeenCalledWith('audio-1', undefined)
    expect(w.text()).toContain('En cola')
    await vi.advanceTimersByTimeAsync(JOB_POLL_MS)
    await flushPromises()
    expect(w.find('[data-testid="transcript"]').text()).toContain('leyenda del Chimborazo')
    expect(w.text()).toContain('Chimborazo')
    expect(w.text()).toContain('Temas')
    expect(w.find('[data-action="copy-transcript"]').exists()).toBe(true)
    w.unmount()

    getJob.mockImplementation(async () => jobOf('failed', { error: 'Local transcription is not installed (build the image with WITH_TRANSCRIPTION=true).' }))
    const w2 = mount(Panel, { props: { mediaId: 'audio-1' } })
    await w2.find('[data-action="transcribe"] button').trigger('click')
    await flushPromises()
    await vi.advanceTimersByTimeAsync(JOB_POLL_MS)
    await flushPromises()
    expect(w2.text()).toContain('La transcripción no está disponible en este servidor.')
    // …and it can be retried.
    expect(w2.find('[data-action="transcribe"]').exists()).toBe(true)
    w2.unmount()
    vi.useRealTimers()
    vi.doUnmock('@/services/aiAssistants')
    vi.doUnmock('@/services/aiAvailability')
  })
})
