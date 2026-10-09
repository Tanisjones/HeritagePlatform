import { describe, expect, it, vi, beforeEach } from 'vitest'
import { flushPromises, shallowMount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

// F4 review #4 — "Guardar borrador" uploaded a staged image WITHOUT its alt
// text (ensureResourceUploaded(false) skipped the alt check). Drafts may skip
// the resource, never the alt of a staged image.
const backing = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (k: string) => backing.get(k) ?? null,
  setItem: (k: string, v: string) => void backing.set(k, String(v)),
  removeItem: (k: string) => void backing.delete(k),
  clear: () => backing.clear(),
})

const uploadFile = vi.fn(async () => 'media-1')
vi.mock('@/composables/useFileUpload', async () => {
  const { ref } = await import('vue')
  return { useFileUpload: () => ({ uploading: ref(false), progress: ref(0), uploadFile, abort: vi.fn() }) }
})
const apiPost = vi.fn(async () => ({ data: {} }))
vi.mock('@/services/api', () => ({
  default: { get: vi.fn(async () => ({ data: [] })), post: (...a: unknown[]) => apiPost(...(a as [])) },
  aiService: {},
  ALL_CITIES: '__all__',
  CITY_STORAGE_KEY: 'hp_city',
  setRequestCity: vi.fn(),
  cityService: { list: vi.fn(async () => ({ data: [] })) },
}))
vi.mock('@/services/aiAvailability', async () => {
  const { ref } = await import('vue')
  return { useAIAvailability: () => ({ available: ref(false), refresh: vi.fn(), markUnavailable: vi.fn() }) }
})
vi.mock('@/services/aiAssistants', () => ({ mediaService: { update: vi.fn() } }))
vi.mock('vue-router', () => ({ useRoute: () => ({ query: {}, params: {} }), useRouter: () => ({ push: vi.fn() }) }))
vi.mock('@vueup/vue-quill', () => ({ QuillEditor: { template: '<div />' } }))
vi.mock('@vueup/vue-quill/dist/vue-quill.snow.css', () => ({}))
vi.mock('@/components/map/LocationPickerMap.vue', () => ({ default: { template: '<div />' } }))

import ContributionForm from '@/components/contribution/ContributionForm.vue'

type FormVm = {
  files: { images: File[] }
  resourceType: string
  imageAltText: string
  step1Error: string
  saveDraft: () => Promise<void>
}

describe('ContributionForm — drafts never upload an image without alt text', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    uploadFile.mockClear()
    apiPost.mockClear()
    localStorage.setItem('hp_contrib_compact', '1')
  })

  it('blocks "Guardar borrador" until the staged image has alt text, then sends it with the upload', async () => {
    const wrapper = shallowMount(ContributionForm)
    await flushPromises()
    const vm = wrapper.vm as unknown as FormVm
    vm.resourceType = 'image'
    vm.files.images = [new File(['x'], 'a.jpg', { type: 'image/jpeg' })]
    await vm.saveDraft()
    expect(uploadFile).not.toHaveBeenCalled()
    expect(apiPost).not.toHaveBeenCalled()
    expect(vm.step1Error).toBe('Cada imagen necesita su texto alternativo antes de continuar.')

    vm.imageAltText = 'Fachada de piedra con dos torres'
    await vm.saveDraft()
    expect(uploadFile).toHaveBeenCalledWith(expect.any(File), 'image', { altText: 'Fachada de piedra con dos torres' })
  })
})
