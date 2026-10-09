import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

// F4 review #4 — ResourceEditView kept the OLD image's alt text when a new
// image was picked (and uploaded it right away, before any new alt existed).
const uploadFile = vi.fn(async () => 'new-media')
vi.mock('@/composables/useFileUpload', async () => {
  const { ref } = await import('vue')
  return { useFileUpload: () => ({ uploading: ref(false), progress: ref(0), uploadFile, abort: vi.fn() }) }
})
const update = vi.fn(async () => ({ data: {} }))
vi.mock('@/services/api', () => ({
  default: { get: vi.fn(async () => ({ data: [] })) },
  resourceService: {
    get: vi.fn(async () => ({
      data: {
        id: 'r1', title: 'Iglesia', description: 'd', heritage_type: 1, heritage_category: 2, parish: 3,
        main_image: { id: 'old-media', file: 'https://x.test/old.jpg', alt_text: 'Torre de la iglesia vieja' },
      },
    })),
    update: (...a: unknown[]) => update(...(a as [])),
  },
}))
const mediaUpdate = vi.fn(async () => ({}))
vi.mock('@/services/aiAssistants', () => ({ mediaService: { update: (...a: unknown[]) => mediaUpdate(...(a as [])) } }))
vi.mock('@/stores/city', () => ({ useCityStore: () => ({ activeCity: null }) }))
vi.mock('vue-router', () => ({ useRoute: () => ({ params: { id: 'r1' } }), useRouter: () => ({ push: vi.fn() }) }))
const toast = { error: vi.fn(), success: vi.fn(), info: vi.fn() }
vi.mock('@/composables/useDialogs', () => ({ useToast: () => toast }))
vi.mock('@/components/map/LocationPickerMap.vue', () => ({ default: { template: '<div />' } }))

import ResourceEditView from '@/views/moderation/ResourceEditView.vue'

class FakeReader {
  onload: ((e: { target: { result: string } }) => void) | null = null
  readAsDataURL() {
    this.onload?.({ target: { result: 'data:image/png;base64,AAA' } })
  }
}

describe('ResourceEditView main image alt text', () => {
  beforeEach(() => {
    uploadFile.mockClear()
    update.mockClear()
    toast.error.mockClear()
    vi.stubGlobal('FileReader', FakeReader)
  })

  it('clears the alt when the image changes and uploads the new image with its own alt on save', async () => {
    const wrapper = mount(ResourceEditView)
    await flushPromises()
    const alt = () => wrapper.get('[data-testid="alt-text-field"] textarea').element as HTMLTextAreaElement
    expect(alt().value).toBe('Torre de la iglesia vieja')

    const input = wrapper.get('input[type="file"]')
    Object.defineProperty(input.element, 'files', { value: [new File(['x'], 'new.jpg', { type: 'image/jpeg' })] })
    await input.trigger('change')
    await flushPromises()
    expect(alt().value).toBe('')
    expect(uploadFile).not.toHaveBeenCalled() // not before the new alt exists

    // Saving without describing the new picture is refused.
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(uploadFile).not.toHaveBeenCalled()
    expect(update).not.toHaveBeenCalled()
    expect(toast.error).toHaveBeenCalled()

    await wrapper.get('[data-testid="alt-text-field"] textarea').setValue('Retablo dorado del altar mayor')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(uploadFile).toHaveBeenCalledWith(expect.any(File), 'image', { altText: 'Retablo dorado del altar mayor' })
    expect(update).toHaveBeenCalledWith('r1', expect.objectContaining({ main_image: 'new-media' }))
  })
})
