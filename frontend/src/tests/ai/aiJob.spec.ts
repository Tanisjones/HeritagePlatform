import { describe, it, expect, vi, afterEach, beforeEach } from 'vitest'
import { defineComponent, h } from 'vue'
import { mount, flushPromises } from '@vue/test-utils'
import { useAiJob, JOB_POLL_MS, JOB_MAX_POLL_MS, type AiJobDeps } from '@/composables/useAiJob'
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
    const listForMedia = vi.fn(async () => [] as AiJob[])
    vi.doMock('@/services/aiAssistants', () => ({ aiJobService: { transcribe, get: getJob, listForMedia } }))
    vi.doMock('@/stores/auth', () => ({ useAuthStore: () => ({ isEducationAuthor: true }) }))
    vi.doMock('@/services/aiAvailability', async () => {
      const { ref } = await import('vue')
      const isAvailable = ref(true)
      return { useAIAvailability: () => ({ isAvailable, markUnavailable: vi.fn() }) }
    })
    vi.resetModules()
    const { default: Panel } = await import('@/components/ai/TranscribePanel.vue')
    const w = mount(Panel, { props: { mediaId: 'audio-1' } })
    await flushPromises()
    expect(listForMedia).toHaveBeenCalledWith('audio-1', expect.anything())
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
    await flushPromises()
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
    vi.doUnmock('@/stores/auth')
  })

  async function panelWith(opts: { author: boolean; jobs?: AiJob[]; get?: () => Promise<AiJob> }) {
    const transcribe = vi.fn(async () => jobOf('queued'))
    const listForMedia = vi.fn(async () => opts.jobs ?? [])
    const getJob = vi.fn(opts.get ?? (async () => jobOf('running')))
    vi.doMock('@/services/aiAssistants', () => ({ aiJobService: { transcribe, get: getJob, listForMedia } }))
    vi.doMock('@/stores/auth', () => ({ useAuthStore: () => ({ isEducationAuthor: opts.author }) }))
    vi.doMock('@/services/aiAvailability', async () => {
      const { ref } = await import('vue')
      const isAvailable = ref(true)
      return { useAIAvailability: () => ({ isAvailable, markUnavailable: vi.fn() }) }
    })
    vi.resetModules()
    const { default: Panel } = await import('@/components/ai/TranscribePanel.vue')
    const w = mount(Panel, { props: { mediaId: 'audio-1' } })
    await flushPromises()
    return { w, transcribe, listForMedia, getJob }
  }
  const unmockAll = () => {
    vi.doUnmock('@/services/aiAssistants')
    vi.doUnmock('@/services/aiAvailability')
    vi.doUnmock('@/stores/auth')
  }

  it('is hidden for non education authors (the API answers 403)', async () => {
    const { w, listForMedia } = await panelWith({ author: false })
    expect(w.find('[data-action="transcribe"]').exists()).toBe(false)
    expect(listForMedia).not.toHaveBeenCalled()
    w.unmount()
    unmockAll()
  })

  it('on mount shows the newest finished result instead of queueing a new job', async () => {
    const { w, transcribe } = await panelWith({
      author: true,
      jobs: [
        jobOf('failed', { id: 'j3' }),
        jobOf('done', { id: 'j2', result: { transcript: 'Mi abuelo, con DNI [dato oculto], contaba…' } }),
      ],
    })
    expect(w.find('[data-testid="transcript"]').text()).toContain('[dato oculto]')
    expect(w.find('[data-action="transcribe"]').exists()).toBe(false)
    expect(transcribe).not.toHaveBeenCalled()
    w.unmount()
    unmockAll()
  })

  it('reattaches to a queued job, and stops polling after the bound with "vuelve más tarde"', async () => {
    vi.useFakeTimers()
    const { w, transcribe, getJob } = await panelWith({ author: true, jobs: [jobOf('queued', { id: 'j9' })] })
    expect(transcribe).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(JOB_POLL_MS)
    expect(getJob).toHaveBeenCalledWith('j9', expect.anything())
    await vi.advanceTimersByTimeAsync(JOB_MAX_POLL_MS + JOB_POLL_MS * 2)
    await flushPromises()
    const calls = getJob.mock.calls.length
    expect(calls).toBeLessThanOrEqual(JOB_MAX_POLL_MS / JOB_POLL_MS + 1)
    expect(w.text()).toContain('sigue en cola')
    await vi.advanceTimersByTimeAsync(JOB_POLL_MS * 10)
    expect(getJob.mock.calls.length).toBe(calls)
    // "Comprobar de nuevo" resumes.
    await w.find('[data-action="check-again"]').trigger('click')
    await vi.advanceTimersByTimeAsync(JOB_POLL_MS)
    expect(getJob.mock.calls.length).toBe(calls + 1)
    w.unmount()
    vi.useRealTimers()
    unmockAll()
  })
})

describe('useAiJob bounds', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('polling stops at the time budget with `stale`', async () => {
    const get = vi.fn(async () => jobOf('queued'))
    let api!: ReturnType<typeof useAiJob>
    const Host = defineComponent({
      setup() {
        api = useAiJob({ create: async () => jobOf('queued'), get, list: async () => [] }, 1000, 5000)
        return () => h('div')
      },
    })
    const w = mount(Host)
    await api.start('m')
    await vi.advanceTimersByTimeAsync(20000)
    expect(get).toHaveBeenCalledTimes(5)
    expect(api.stale.value).toBe(true)
    expect(api.active.value).toBe(true)
    w.unmount()
  })

  it('attach ignores a late answer when the user already started a job', async () => {
    let resolveList!: (jobs: AiJob[]) => void
    const list = vi.fn(() => new Promise<AiJob[]>((r) => (resolveList = r)))
    let api!: ReturnType<typeof useAiJob>
    const Host = defineComponent({
      setup() {
        api = useAiJob({ create: async () => jobOf('queued', { id: 'new' }), get: async () => jobOf('running', { id: 'new' }), list })
        return () => h('div')
      },
    })
    const w = mount(Host)
    const attaching = api.attach('m')
    await api.start('m')
    resolveList([jobOf('done', { id: 'old' })])
    await attaching
    expect(api.job.value?.id).toBe('new')
    w.unmount()
  })
})
