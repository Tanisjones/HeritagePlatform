import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, flushPromises, type VueWrapper } from '@vue/test-utils'

const apiGet = vi.fn()
const saveBlob = vi.fn()
const toastSuccess = vi.fn()
const toastError = vi.fn()
const toastInfo = vi.fn()

vi.mock('@/services/api', () => ({ default: { get: (...a: unknown[]) => apiGet(...a) } }))
vi.mock('@/utils/download', async (orig) => ({
  ...(await orig<typeof import('@/utils/download')>()),
  saveBlob: (...a: unknown[]) => saveBlob(...a),
  slugifyFilename: (v: string, fb = 'download') => v.replace(/\s+/g, '-') || fb,
}))
vi.mock('@/composables/useDialogs', () => ({
  useToast: () => ({
    success: (...a: unknown[]) => toastSuccess(...a),
    error: (...a: unknown[]) => toastError(...a),
    info: (...a: unknown[]) => toastInfo(...a),
  }),
}))

import PlanExportMenu from '@/components/learning/PlanExportMenu.vue'
import { filenameFromDisposition } from '@/services/exports'

describe('filenameFromDisposition', () => {
  it('prefers the RFC 6266 filename* and falls back to filename', () => {
    expect(filenameFromDisposition("attachment; filename*=utf-8''riobamba-sus-iglesias-moodle.xml")).toBe(
      'riobamba-sus-iglesias-moodle.xml',
    )
    expect(filenameFromDisposition("attachment; filename*=UTF-8''gu%C3%ADa.pdf")).toBe('guía.pdf')
    expect(filenameFromDisposition('attachment; filename="unidad-cc13.imscc"')).toBe('unidad-cc13.imscc')
    expect(filenameFromDisposition(undefined)).toBeNull()
  })

  it('never returns a path, control characters or a hidden name (F4 review #10)', () => {
    expect(filenameFromDisposition('attachment; filename="../../etc/plan.pdf"')).toBe('plan.pdf')
    expect(filenameFromDisposition("attachment; filename*=UTF-8''..%5C..%5Cplan%0A.pdf")).toBe('plan.pdf')
    expect(filenameFromDisposition('attachment; filename=".."')).toBeNull()
  })
})

describe('PlanExportMenu', () => {
  let wrapper: VueWrapper | null = null

  beforeEach(() => {
    apiGet.mockReset()
    saveBlob.mockReset()
    toastSuccess.mockReset()
    toastError.mockReset()
  })
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  const mountMenu = (props: Record<string, unknown> = {}) => {
    wrapper = mount(PlanExportMenu, {
      props: { planId: 'plan-1', planTitle: 'Riobamba colonial', canExportKey: true, ...props },
      attachTo: document.body,
    })
    return wrapper
  }
  const trigger = (w: VueWrapper) => w.find('button[aria-haspopup="menu"]')
  const formats = (w: VueWrapper) => w.findAll('[role="menuitem"]').map((i) => i.attributes('data-format'))
  const item = (w: VueWrapper, format: string) => w.find(`[role="menuitem"][data-format="${format}"]`)

  it('is a labelled menu button that opens on click and focuses the first item', async () => {
    const w = mountMenu()
    const button = trigger(w)
    expect(button.text()).toContain('Exportar')
    expect(button.attributes('aria-expanded')).toBe('false')
    expect(w.find('[role="menu"]').isVisible()).toBe(false)
    await button.trigger('click')
    await flushPromises()
    expect(button.attributes('aria-expanded')).toBe('true')
    expect(w.find('[role="menu"]').isVisible()).toBe(true)
    expect(document.activeElement).toBe(item(w, 'scorm').element)
    const groups = w.findAll('[role="group"]').map((g) => g.attributes('aria-label'))
    expect(groups).toEqual(['Paquetes para LMS', 'Cuestionarios', 'Documentos'])
  })

  it('offers every format to authors, only the participant PDF otherwise', () => {
    expect(formats(mountMenu())).toEqual(['scorm', 'cc', 'moodleXml', 'gift', 'qti3', 'pdfTeacher', 'pdfParticipant'])
    wrapper!.unmount()
    expect(formats(mountMenu({ canExportKey: false }))).toEqual(['pdfParticipant'])
  })

  it('supports arrow keys, Home/End and Escape', async () => {
    const w = mountMenu()
    await trigger(w).trigger('keydown', { key: 'ArrowDown' })
    await flushPromises()
    expect(document.activeElement).toBe(item(w, 'scorm').element)
    const menu = w.find('[role="menu"]')
    await menu.trigger('keydown', { key: 'ArrowDown' })
    expect(document.activeElement).toBe(item(w, 'cc').element)
    await menu.trigger('keydown', { key: 'End' })
    expect(document.activeElement).toBe(item(w, 'pdfParticipant').element)
    await menu.trigger('keydown', { key: 'ArrowDown' }) // wraps around
    expect(document.activeElement).toBe(item(w, 'scorm').element)
    await menu.trigger('keydown', { key: 'ArrowUp' })
    expect(document.activeElement).toBe(item(w, 'pdfParticipant').element)
    await menu.trigger('keydown', { key: 'Home' })
    expect(document.activeElement).toBe(item(w, 'scorm').element)
    await menu.trigger('keydown', { key: 'Escape' })
    expect(trigger(w).attributes('aria-expanded')).toBe('false')
    expect(document.activeElement).toBe(trigger(w).element)

    await trigger(w).trigger('keydown', { key: 'ArrowUp' })
    await flushPromises()
    expect(document.activeElement).toBe(item(w, 'pdfParticipant').element)
  })

  it('downloads a format as a blob under the server filename', async () => {
    apiGet.mockResolvedValue({
      data: new Blob(['gift']),
      headers: { 'content-disposition': "attachment; filename*=utf-8''riobamba-colonial-gift.txt" },
    })
    const w = mountMenu()
    await trigger(w).trigger('click')
    await item(w, 'gift').trigger('click')
    await flushPromises()
    expect(apiGet).toHaveBeenCalledWith('/lesson-plans/plan-1/export-gift/', { params: undefined, responseType: 'blob' })
    expect(saveBlob.mock.calls[0]![1]).toBe('riobamba-colonial-gift.txt')
    expect(toastSuccess).toHaveBeenCalledWith(expect.stringContaining('riobamba-colonial-gift.txt'))
    expect(trigger(w).attributes('aria-expanded')).toBe('false')
  })

  it('sends the PDF audience and falls back to a slug filename', async () => {
    apiGet.mockResolvedValue({ data: new Blob(['%PDF']), headers: {} })
    const w = mountMenu({ canExportKey: false })
    await trigger(w).trigger('click')
    await item(w, 'pdfParticipant').trigger('click')
    await flushPromises()
    expect(apiGet).toHaveBeenCalledWith('/lesson-plans/plan-1/export-pdf/', {
      params: { audience: 'participant' },
      responseType: 'blob',
    })
    expect(saveBlob.mock.calls[0]![1]).toBe('Riobamba-colonial-hoja-participante.pdf')
  })

  it('hands SCORM to the package dialog instead of downloading', async () => {
    const w = mountMenu()
    await trigger(w).trigger('click')
    await item(w, 'scorm').trigger('click')
    expect(w.emitted('scorm')).toHaveLength(1)
    expect(apiGet).not.toHaveBeenCalled()
  })

  it('disables the quiz formats when the plan has no questions', async () => {
    const w = mountMenu({ hasQuestions: false })
    for (const f of ['moodleXml', 'gift', 'qti3']) {
      expect(item(w, f).attributes('aria-disabled')).toBe('true')
      expect(item(w, f).text()).toContain('todavía no tiene preguntas')
    }
    await trigger(w).trigger('click')
    await flushPromises()
    await item(w, 'qti3').trigger('click')
    expect(apiGet).not.toHaveBeenCalled()
    // Keyboard navigation skips disabled items: cc → pdfTeacher.
    const menu = w.find('[role="menu"]')
    await menu.trigger('keydown', { key: 'ArrowDown' })
    await menu.trigger('keydown', { key: 'ArrowDown' })
    expect(document.activeElement).toBe(item(w, 'pdfTeacher').element)
  })

  it('a second download while one runs says so instead of closing silently (F4 review #10)', async () => {
    let finish!: (v: unknown) => void
    apiGet.mockReturnValueOnce(new Promise((r) => { finish = r }))
    const w = mountMenu()
    await trigger(w).trigger('click')
    await item(w, 'gift').trigger('click')
    await trigger(w).trigger('click')
    await item(w, 'cc').trigger('click')
    await flushPromises()
    expect(toastInfo).toHaveBeenCalledWith('Ya hay una descarga en curso')
    expect(apiGet).toHaveBeenCalledTimes(1)
    finish({ data: new Blob(['x']), headers: {} })
    await flushPromises()
  })

  it('surfaces the server error', async () => {
    apiGet.mockRejectedValue({
      response: { status: 403, data: new Blob([JSON.stringify({ detail: 'Exports include the answer key.' })]) },
    })
    const w = mountMenu()
    await trigger(w).trigger('click')
    await item(w, 'cc').trigger('click')
    await flushPromises()
    expect(toastError).toHaveBeenCalledWith('Exports include the answer key.')
    expect(saveBlob).not.toHaveBeenCalled()
  })
})
