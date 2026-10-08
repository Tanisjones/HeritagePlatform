import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { defineComponent, h } from 'vue'
import {
  firstInvalidStep,
  isStepValid,
  validateStep,
  type QuickDraftState,
} from '@/utils/quickContributionValidation'
import { guessParish, boundaryContains } from '@/utils/parishGuess'
import { audioExtensionFor, formatElapsed, pickAudioMimeType } from '@/composables/useAudioRecorder'
import es from '@/i18n/locales/es.json'
import en from '@/i18n/locales/en.json'

// Deterministic in-memory Storage (the auth/city stores read it at creation).
const backing = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (key: string) => backing.get(key) ?? null,
  setItem: (key: string, value: string) => void backing.set(key, String(value)),
  removeItem: (key: string) => void backing.delete(key),
  clear: () => backing.clear(),
})

vi.mock('@/services/api', () => ({
  default: {
    get: vi.fn(async (url: string) => ({
      data: url === '/parishes/' ? [{ id: 1, name: 'Veloz' }] : [{ id: 3, name: 'X' }],
    })),
    post: vi.fn(),
    defaults: { baseURL: '/api/v1' },
  },
  aiService: { contributionDraft: vi.fn(), contributionMetadata: vi.fn() },
  ALL_CITIES: '__all__',
  CITY_STORAGE_KEY: 'hp_city',
  cityService: { list: vi.fn(async () => ({ data: [] })) },
  authService: { me: vi.fn() },
  setRequestCity: vi.fn(),
}))
vi.mock('@/services/aiAvailability', () => ({
  useAIAvailability: () => ({ isAvailable: { value: false }, refresh: vi.fn(), markUnavailable: vi.fn() }),
}))
vi.mock('vue-router', () => ({
  useRoute: () => ({ fullPath: '/riobamba/contribute' }),
  useRouter: () => ({ push: vi.fn() }),
}))

const base = (over: Partial<QuickDraftState> = {}): QuickDraftState => ({
  mediaCount: 0,
  textOnly: false,
  fields: {
    title: 'Mural',
    description: 'Una descripción',
    heritage_type: 1,
    heritage_category: 2,
    parish: 5,
    location: { type: 'Point', coordinates: [-78.65, -1.67] },
  },
  parishesAvailable: true,
  ...over,
})

describe('step validation', () => {
  it('capture needs a file or an explicit "Solo texto"', () => {
    expect(validateStep('capture', base())).toEqual(['contribution.quick.errors.needCapture'])
    expect(isStepValid('capture', base({ mediaCount: 2 }))).toBe(true)
    expect(isStepValid('capture', base({ textOnly: true }))).toBe(true)
  })

  it('capture blocks while recording or downscaling', () => {
    expect(validateStep('capture', base({ mediaCount: 1, recording: true }))).toEqual([
      'contribution.quick.errors.stillRecording',
    ])
    expect(validateStep('capture', base({ mediaCount: 1, processing: true }))).toEqual([
      'contribution.quick.errors.stillProcessing',
    ])
  })

  it('where needs a valid point, and a parish only when the city has parishes', () => {
    const noParish = base()
    noParish.fields = { ...noParish.fields, parish: null }
    expect(validateStep('where', noParish)).toEqual(['contribution.quick.errors.needParish'])
    expect(isStepValid('where', { ...noParish, parishesAvailable: false })).toBe(true)

    const badPoint = base()
    badPoint.fields = { ...badPoint.fields, location: { type: 'Point', coordinates: [NaN, 0] } }
    expect(validateStep('where', badPoint)).toEqual(['contribution.quick.errors.needLocation'])
  })

  it('what needs title, description, type and category (whitespace is empty)', () => {
    const s = base()
    s.fields = { ...s.fields, title: '  ', description: '', heritage_type: null, heritage_category: null }
    expect(validateStep('what', s)).toEqual([
      'contribution.quick.errors.needTitle',
      'contribution.quick.errors.needDescription',
      'contribution.quick.errors.needType',
      'contribution.quick.errors.needCategory',
    ])
  })

  it('review aggregates everything and points at the first broken step', () => {
    expect(isStepValid('review', base({ textOnly: true }))).toBe(true)
    const s = base({ mediaCount: 1 })
    s.fields = { ...s.fields, title: '' }
    expect(validateStep('review', s)).toEqual(['contribution.quick.errors.needTitle'])
    expect(firstInvalidStep(s)).toBe('what')
    expect(firstInvalidStep(base())).toBe('capture')
    expect(firstInvalidStep(base({ textOnly: true }))).toBeNull()
  })

  it('every error key exists in both locales', () => {
    const lookup = (obj: unknown, path: string) =>
      path.split('.').reduce<unknown>((o, k) => (o as Record<string, unknown> | undefined)?.[k], obj)
    const keys = [
      ...validateStep('review', {
        mediaCount: 0,
        textOnly: false,
        fields: { title: '', description: '', heritage_type: null, heritage_category: null, parish: null, location: { type: 'Point', coordinates: [NaN, NaN] } },
        parishesAvailable: true,
      }),
      'contribution.quick.errors.stillRecording',
      'contribution.quick.errors.stillProcessing',
    ]
    for (const k of keys) {
      expect(typeof lookup(es, k), k).toBe('string')
      expect(typeof lookup(en, k), k).toBe('string')
    }
  })
})

describe('parish guess', () => {
  const square = { type: 'MultiPolygon', coordinates: [[[[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]]] }

  it('prefers a containing boundary', () => {
    expect(boundaryContains(square, [5, 5])).toBe(true)
    expect(boundaryContains(JSON.stringify(square), [5, 5])).toBe(true)
    expect(boundaryContains(square, [15, 5])).toBe(false)
    expect(guessParish([5, 5], [{ id: 1, boundary: null }, { id: 2, boundary: square }])).toEqual({
      parishId: 2,
      method: 'boundary',
    })
  })

  it('otherwise takes the parish of the nearest item within range', () => {
    const parishes = [{ id: 1 }, { id: 2 }]
    const items = [
      { location: { coordinates: [-78.66, -1.67] }, parish: { id: 1 } }, // ~1.1 km
      { location: 'SRID=4326;POINT (-78.651 -1.67)', parish: { id: 2 } }, // ~110 m, EWKT as the API serves it
      { location: { coordinates: [-78.6501, -1.67] }, parish: { id: 99 } }, // unknown parish (other city)
    ]
    expect(guessParish([-78.65, -1.67], parishes, items)).toMatchObject({ parishId: 2, method: 'nearest_item' })
    expect(guessParish([-78.65, -1.67], parishes, items, 50)).toBeNull()
    expect(guessParish([-78.65, -1.67], parishes, [])).toBeNull()
  })
})

describe('audio recorder helpers', () => {
  it('picks the first container the engine supports', () => {
    expect(pickAudioMimeType((t) => t.startsWith('audio/webm'))).toBe('audio/webm;codecs=opus')
    expect(pickAudioMimeType((t) => t === 'audio/mp4')).toBe('audio/mp4') // Safari
    expect(pickAudioMimeType((t) => t.startsWith('audio/ogg'))).toBe('audio/ogg;codecs=opus')
    expect(pickAudioMimeType(() => false)).toBe('')
    expect(pickAudioMimeType(undefined)).toBe('')
    expect(
      pickAudioMimeType((t) => {
        if (t.includes('webm')) throw new Error('boom')
        return t === 'audio/mp4'
      }),
    ).toBe('audio/mp4')
  })

  it('maps recorder types to backend-accepted extensions and formats time', () => {
    expect(audioExtensionFor('audio/webm;codecs=opus')).toBe('webm')
    expect(audioExtensionFor('audio/mp4')).toBe('m4a')
    expect(audioExtensionFor('audio/ogg;codecs=opus')).toBe('ogg')
    expect(audioExtensionFor('')).toBe('webm')
    expect(formatElapsed(0)).toBe('0:00')
    expect(formatElapsed(75_400)).toBe('1:15')
  })
})

describe('QuickContributionFlow navigation', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    localStorage.clear()
  })

  // Leaflet can't run in happy-dom; the "¿Dónde?" step is covered by unit tests above.
  const WhereStub = defineComponent({ name: 'WhereStep', setup: () => () => h('div', { 'data-test': 'where-stub' }) })

  async function mountFlow() {
    const { default: Flow } = await import('@/components/contribution/quick/QuickContributionFlow.vue')
    const w = mount(Flow, {
      attachTo: document.body,
      global: { stubs: { WhereStep: WhereStub, RouterLink: { template: '<a><slot /></a>' } } },
    })
    await flushPromises()
    return w
  }

  it('shows (and focuses) the errors when "Siguiente" is pressed on an empty capture step', async () => {
    const w = await mountFlow()
    await w.find('[data-test="next"]').trigger('click')
    await flushPromises()
    const errors = w.find('[data-test="step-errors"]')
    expect(errors.exists()).toBe(true)
    expect(errors.text()).toContain('Añade al menos una foto')
    expect(document.activeElement).toBe(errors.element)
    expect(w.find('[data-test="step-heading"]').text()).toBe('Captura')
    w.unmount()
  })

  it('"Solo texto" lets the user continue, and focus moves to the new step heading', async () => {
    const w = await mountFlow()
    await w.find('[data-capture="text"]').trigger('click')
    await w.find('[data-test="next"]').trigger('click')
    await flushPromises()
    const heading = w.find('[data-test="step-heading"]')
    expect(heading.text()).toBe('¿Dónde?')
    expect(document.activeElement).toBe(heading.element)
    expect(w.find('[data-test="where-stub"]').exists()).toBe(true)
    w.unmount()
  })
})

describe('i18n parity', () => {
  const flatten = (obj: Record<string, unknown>, prefix = ''): string[] =>
    Object.entries(obj).flatMap(([k, v]) =>
      v && typeof v === 'object' ? flatten(v as Record<string, unknown>, `${prefix}${k}.`) : [`${prefix}${k}`],
    )

  it('es and en define exactly the same keys', () => {
    const esKeys = new Set(flatten(es))
    const enKeys = new Set(flatten(en))
    expect([...esKeys].filter((k) => !enKeys.has(k))).toEqual([])
    expect([...enKeys].filter((k) => !esKeys.has(k))).toEqual([])
  })
})
