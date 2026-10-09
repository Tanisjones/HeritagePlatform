import { describe, it, expect, vi, beforeEach } from 'vitest'
import { shallowMount, flushPromises } from '@vue/test-utils'

// The detail view's map is the shared LocationPickerMap (raw Leaflet). Stub it so
// the test doesn't pull in Leaflet + its image assets.
vi.mock('@/components/map/LocationPickerMap.vue', () => ({
  default: { name: 'LocationPickerMap', template: '<div />' },
}))

// Mock useI18n to keep rendering simple/stable; keep the real createI18n for
// modules that build the app i18n instance (e.g. utils/apiError).
vi.mock('vue-i18n', async (importOriginal) => ({
  ...(await importOriginal<typeof import('vue-i18n')>()),
  useI18n: () => ({
    t: (key: string) => key,
    te: () => false,
  }),
}))

// Mock route param used by the detail view.
vi.mock('vue-router', () => ({
  useRoute: () => ({
    params: { id: 'test-id' },
    query: {},
  }),
}))

const apiGetMock = vi.fn()
vi.mock('@/services/api', () => ({
  default: {
    get: (...args: any[]) => apiGetMock(...args),
  },
  // educationService is imported by the LOM editor (stubbed below) but keep it defined.
  educationService: {},
  aiService: {},
  // SCORM download goes through the shared useScormDownload composable.
  teacherService: {},
}))

// The detail view now reads the auth store to gate LOM editing; stub a
// non-privileged, unauthenticated user so the media-viewer test stays focused.
const authState = vi.hoisted(() => ({
  isCurator: false,
  isTeacher: false,
  user: null as null | { is_staff?: boolean },
  // The view gates on the education-author rule (teacher / city curator / staff).
  get isEducationAuthor() {
    return this.isCurator || this.isTeacher || !!this.user?.is_staff
  },
}))
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => authState,
}))

// The detail view seeds its initial map center from the city store.
vi.mock('@/stores/city', () => ({
  useCityStore: () => ({
    mapCenter: null,
    mapZoom: 13,
    activeCity: null,
  }),
}))

import HeritageDetailView from '@/views/heritage/HeritageDetailView.vue'

describe('HeritageDetailView media viewers', () => {
  beforeEach(() => {
    apiGetMock.mockReset()
    authState.isCurator = false
    authState.isTeacher = false
  })

  it('renders correct viewer for video/audio/image/pdf/text', async () => {
    apiGetMock.mockResolvedValue({
      data: {
        id: 'item-1',
        title: 'Item',
        description: 'Desc',
        location: { coordinates: [-78.65, -1.67] },
        heritage_type: { name: 'Tangible' },
        heritage_category: { name: 'Architecture' },
        parish: { name: 'Parish' },
        address: '',
        primary_image: null,
        lom_metadata: {
          // Use a non-text resource type so the view doesn't reorder media to documents-first.
          educational: { learning_resource_type: 'simulation' },
        },
        video: [{ id: 'v1', file: 'https://example.test/video.mp4', mime_type: 'video/mp4' }],
        audio: [{ id: 'a1', file: 'https://example.test/audio.mp3', mime_type: 'audio/mpeg' }],
        images: [
          {
            id: 'i1',
            file: 'https://example.test/image.png',
            mime_type: 'image/png',
            caption: 'Image caption',
          },
        ],
        documents: [
          { id: 'd1', file: 'https://example.test/doc.pdf', mime_type: 'application/pdf' },
          { id: 't1', file: 'https://example.test/text.txt', mime_type: 'text/plain' },
        ],
      },
    })

    const wrapper = shallowMount(HeritageDetailView, {
      global: {
        stubs: {
          AnnotationList: true,
          LomEditor: true,
          'router-link': true,
        },
      },
    })

    await flushPromises()

    // Default active media is the first entry: video (never autoplayed).
    expect(wrapper.find('video').exists()).toBe(true)
    expect(wrapper.find('video').attributes('autoplay')).toBeUndefined()

    // Directions open the maps app at the item's [lat, lng].
    const directions = wrapper.find('a[href^="https://www.google.com/maps/dir/"]')
    expect(directions.attributes('href')).toContain('destination=-1.67,-78.65')
    // Public visitors get neither the raw-UUID relation form nor the item UUID.
    expect(wrapper.find('input[type="text"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('item-1')

    const playlistButtons = wrapper.findAll('button')
    // There are many buttons in the page; filter down to the media playlist.
    // Playlist buttons are the ones with fixed thumbnail size class.
    const mediaButtons = playlistButtons.filter((b) => b.classes().includes('w-24') && b.classes().includes('h-16'))

    expect(mediaButtons.length).toBe(5)

    // Click Audio (index 1)
    await mediaButtons[1]!.trigger('click')
    await wrapper.vm.$nextTick()
    expect(wrapper.find('audio').exists()).toBe(true)

    // Click Image (index 2)
    await mediaButtons[2]!.trigger('click')
    await wrapper.vm.$nextTick()
    expect(wrapper.find('img').exists()).toBe(true)

    // Click PDF (index 3) -> iframe
    await mediaButtons[3]!.trigger('click')
    await wrapper.vm.$nextTick()
    const pdfFrame = wrapper.find('iframe')
    expect(pdfFrame.exists()).toBe(true)
    expect(pdfFrame.attributes('src')).toBe('https://example.test/doc.pdf')

    // Click Text (index 4) -> iframe
    await mediaButtons[4]!.trigger('click')
    await wrapper.vm.$nextTick()
    const textFrame = wrapper.find('iframe')
    expect(textFrame.exists()).toBe(true)
    expect(textFrame.attributes('src')).toBe('https://example.test/text.txt')
  })
})

describe('HeritageDetailView — alt text is displayed (F4 review #3)', () => {
  beforeEach(() => apiGetMock.mockReset())

  it('uses alt_text for the viewer, falls back to caption then a generic label, and labels thumbnail buttons', async () => {
    apiGetMock.mockResolvedValue({
      data: {
        id: 'item-3', title: 'Catedral', description: '', location: { coordinates: [-78.65, -1.67] },
        heritage_type: { name: 'T' }, heritage_category: { name: 'C' }, parish: { name: 'P' }, address: '',
        primary_image: null, lom_metadata: { educational: { learning_resource_type: 'simulation' } },
        main_image: { id: 'm1', file: 'https://example.test/main.jpg', mime_type: 'image/jpeg', alt_text: 'Fachada de piedra con dos torres' },
        images: [
          { id: 'i1', file: 'https://example.test/a.jpg', mime_type: 'image/jpeg', caption: 'Detalle del pórtico', alt_text: '' },
          { id: 'i2', file: 'https://example.test/b.jpg', mime_type: 'image/jpeg' },
        ],
        video: [], audio: [], documents: [],
      },
    })
    const wrapper = shallowMount(HeritageDetailView, {
      global: { stubs: { AnnotationList: true, LomEditor: true, 'router-link': true } },
    })
    await flushPromises()
    expect(wrapper.get('[data-testid="viewer-image"]').attributes('alt')).toBe('Fachada de piedra con dos torres')
    const thumbs = wrapper.findAll('[data-testid="media-thumb"]')
    expect(thumbs).toHaveLength(3)
    // Thumbnails are decorative inside a labelled button.
    for (const thumb of thumbs) expect(thumb.get('img').attributes('alt')).toBe('')
    expect(thumbs[0]!.attributes('aria-label')).toBe('heritage.detail.showMedia')
    await thumbs[1]!.trigger('click')
    expect(wrapper.get('[data-testid="viewer-image"]').attributes('alt')).toBe('Detalle del pórtico')
    await thumbs[2]!.trigger('click')
    // useI18n is mocked to return the key: the generic "Imagen de {title}".
    expect(wrapper.get('[data-testid="viewer-image"]').attributes('alt')).toBe('a11y.altText.imageOf')
  })
})

describe('HeritageDetailView — the item question bank (QuizEditor)', () => {
  const lomItem = {
    id: 'item-2',
    title: 'Item',
    description: 'Desc',
    location: { coordinates: [-78.65, -1.67] },
    heritage_type: { name: 'Tangible' },
    heritage_category: { name: 'Architecture' },
    parish: { name: 'Parish' },
    address: '',
    primary_image: null,
    lom_metadata: { id: 'lom-9', educational: { learning_resource_type: 'simulation' } },
    images: [], video: [], audio: [], documents: [],
  }
  const mountView = () =>
    shallowMount(HeritageDetailView, {
      global: { stubs: { AnnotationList: true, LomEditor: true, QuizEditor: true, 'router-link': true } },
    })

  beforeEach(() => {
    apiGetMock.mockReset()
    apiGetMock.mockResolvedValue({ data: lomItem })
  })

  it('lets LOM editors open the bank editor bound to the item\'s LOM record', async () => {
    authState.isCurator = true
    const wrapper = mountView()
    await flushPromises()
    const toggle = wrapper.find('[data-test="question-bank-toggle"]')
    expect(toggle.exists()).toBe(true)
    expect(wrapper.findComponent({ name: 'QuizEditor' }).exists()).toBe(false) // on demand
    await toggle.trigger('click')
    const editor = wrapper.findComponent({ name: 'QuizEditor' })
    expect(editor.exists()).toBe(true)
    expect(editor.props('lomGeneralId')).toBe('lom-9')
    authState.isCurator = false
  })

  it('is not offered to visitors who cannot edit the LOM layer', async () => {
    const wrapper = mountView()
    await flushPromises()
    expect(wrapper.find('[data-test="question-bank"]').exists()).toBe(false)
  })
})
