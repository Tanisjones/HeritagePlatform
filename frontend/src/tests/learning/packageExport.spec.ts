import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const exportPkg = vi.fn()
const myStudies = vi.fn()
const saveBlob = vi.fn()

vi.mock('@/services/learning', async (importOriginal) => {
  const real = await importOriginal<typeof import('@/services/learning')>()
  return {
    buildPackageExportParams: real.buildPackageExportParams,
    blobErrorMessage: real.blobErrorMessage,
    lessonPackageService: { export: (...a: unknown[]) => exportPkg(...a) },
    learningLookupService: { myStudies: () => myStudies() },
  }
})
vi.mock('@/utils/download', () => ({
  saveBlob: (...a: unknown[]) => saveBlob(...a),
  slugifyFilename: (v: string, fb = 'download') => v.replace(/\s+/g, '-') || fb,
}))

import { blobErrorMessage, buildPackageExportParams } from '@/services/learning'
import PackageExportDialog from '@/components/learning/PackageExportDialog.vue'

describe('buildPackageExportParams', () => {
  it('sends only the variant in the default LMS-only mode', () => {
    expect(buildPackageExportParams({ variant: 'scorm2004' })).toEqual({ variant: 'scorm2004' })
    expect(buildPackageExportParams({ variant: 'scorm12', study: null, masteryPercent: '' })).toEqual({ variant: 'scorm12' })
  })

  it('adds the study and converts the pass mark from % to 0..1', () => {
    expect(buildPackageExportParams({ variant: 'cmi5', study: 's-1', masteryPercent: 80 })).toEqual({
      variant: 'cmi5',
      study: 's-1',
      mastery: 0.8,
    })
    expect(buildPackageExportParams({ variant: 'scorm2004', masteryPercent: '0' }).mastery).toBe(0)
    expect(buildPackageExportParams({ variant: 'scorm2004', masteryPercent: 100 }).mastery).toBe(1)
    expect(buildPackageExportParams({ variant: 'scorm2004', masteryPercent: 66.5 }).mastery).toBe(0.665)
  })

  it('rejects an out-of-range pass mark', () => {
    expect(() => buildPackageExportParams({ variant: 'scorm2004', masteryPercent: 120 })).toThrow(RangeError)
    expect(() => buildPackageExportParams({ variant: 'scorm2004', masteryPercent: -1 })).toThrow(RangeError)
    expect(() => buildPackageExportParams({ variant: 'scorm2004', masteryPercent: 'abc' })).toThrow(RangeError)
  })

  it('reads {error} / {detail} out of a Blob error body', async () => {
    const err = (body: unknown) => ({ response: { data: new Blob([JSON.stringify(body)], { type: 'application/json' }) } })
    expect(await blobErrorMessage(err({ error: 'The study must be active and have a consent form.' }), 'x')).toBe(
      'The study must be active and have a consent form.',
    )
    expect(await blobErrorMessage(err({ detail: 'You need a researcher role in that study.' }), 'x')).toBe(
      'You need a researcher role in that study.',
    )
    expect(await blobErrorMessage({ response: { data: new Blob(['<html>']) } }, 'fallback')).toBe('fallback')
  })
})

describe('PackageExportDialog', () => {
  beforeEach(() => {
    exportPkg.mockReset()
    myStudies.mockReset()
    saveBlob.mockReset()
  })

  const mountDialog = () =>
    mount(PackageExportDialog, { props: { open: true, planId: 'plan-1', planTitle: 'Riobamba colonial' } })

  it('defaults to SCORM 2004 for the LMS only', async () => {
    exportPkg.mockResolvedValue({ data: new Blob(['zip']) })
    const wrapper = mountDialog()
    expect((wrapper.find('input[value="scorm2004"]').element as HTMLInputElement).checked).toBe(true)
    expect((wrapper.find('input[value="lms"]').element as HTMLInputElement).checked).toBe(true)
    await wrapper.findAll('button').find((b) => b.text() === 'Descargar paquete')!.trigger('click')
    await flushPromises()
    expect(exportPkg).toHaveBeenCalledWith('plan-1', { variant: 'scorm2004' })
    expect(saveBlob.mock.calls[0]![1]).toBe('Riobamba-colonial-scorm2004.zip')
    expect(wrapper.emitted('close')).toHaveLength(1)
  })

  it('"LMS + estudio" lists only studies where I hold a data role and sends study + mastery', async () => {
    myStudies.mockResolvedValue([
      { id: 's-lead', title: 'Percepción del patrimonio', status: 'active', join_code: 'AAA', my_role: 'lead' },
      { id: 's-asst', title: 'Solo asistente', status: 'active', join_code: 'BBB', my_role: 'assistant' },
      { id: 's-draft', title: 'Borrador', status: 'draft', join_code: 'CCC', my_role: 'researcher' },
    ])
    exportPkg.mockResolvedValue({ data: new Blob(['zip']) })
    const wrapper = mountDialog()
    await wrapper.find('input[value="cmi5"]').setValue(true)
    await wrapper.find('input[value="study"]').setValue(true)
    await flushPromises()

    expect(wrapper.text()).toContain('pantalla de consentimiento')
    expect(wrapper.text()).toContain('credencial nueva')
    const options = wrapper.findAll('select option').map((o) => o.text())
    expect(options.some((o) => o.includes('Percepción del patrimonio'))).toBe(true)
    expect(options.some((o) => o.includes('Solo asistente'))).toBe(false)
    expect(wrapper.find('option[value="s-draft"]').attributes('disabled')).toBeDefined()
    // The first ACTIVE data study is preselected.
    expect((wrapper.find('select').element as HTMLSelectElement).value).toBe('s-lead')

    await wrapper.find('input[type="number"]').setValue('70')
    await wrapper.findAll('button').find((b) => b.text() === 'Descargar paquete')!.trigger('click')
    await flushPromises()
    expect(exportPkg).toHaveBeenCalledWith('plan-1', { variant: 'cmi5', study: 's-lead', mastery: 0.7 })
    expect(saveBlob.mock.calls[0]![1]).toBe('Riobamba-colonial-cmi5-estudio.zip')
  })

  it('blocks an invalid pass mark and surfaces the server error', async () => {
    const wrapper = mountDialog()
    await wrapper.find('input[type="number"]').setValue('150')
    await wrapper.findAll('button').find((b) => b.text() === 'Descargar paquete')!.trigger('click')
    expect(exportPkg).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('entre 0 y 100')

    await wrapper.find('input[type="number"]').setValue('')
    exportPkg.mockRejectedValue({
      response: { status: 400, data: new Blob([JSON.stringify({ error: 'This lesson plan has no activities to package.' })]) },
    })
    await wrapper.findAll('button').find((b) => b.text() === 'Descargar paquete')!.trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').text()).toContain('This lesson plan has no activities to package.')
    expect(wrapper.emitted('close')).toBeUndefined()
  })
})
