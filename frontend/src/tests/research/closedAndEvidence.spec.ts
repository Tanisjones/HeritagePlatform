import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import type { MyFieldEvidence, PublicCampaign, PublicStudy } from '@/types/research'

const backing = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (key: string) => backing.get(key) ?? null,
  setItem: (key: string, value: string) => void backing.set(key, String(value)),
  removeItem: (key: string) => void backing.delete(key),
  clear: () => backing.clear(),
})

const mineMock = vi.fn()
const joinMock = vi.fn()
const revokeMock = vi.fn()
const evidenceMineMock = vi.fn()
const openMock = vi.fn(async () => [])
vi.mock('@/services/research', () => ({
  participationService: {
    mine: (...a: unknown[]) => mineMock(...a),
    join: (...a: unknown[]) => joinMock(...a),
    revoke: (...a: unknown[]) => revokeMock(...a),
    consent: vi.fn(),
  },
  evidenceService: { mine: (...a: unknown[]) => evidenceMineMock(...a), submit: vi.fn() },
  campaignService: { open: () => openMock() },
}))

const routeState = vi.hoisted(() => ({ params: {} as Record<string, string>, fullPath: '/' }))
vi.mock('vue-router', () => ({
  useRoute: () => routeState,
  useRouter: () => ({ push: vi.fn(), back: vi.fn() }),
}))

// No catalogue fetch (no network in tests).
vi.mock('@/stores/city', () => ({
  useCityStore: () => ({ load: vi.fn(async () => undefined), cities: [], activeCitySlug: 'riobamba' }),
}))

const confirmMock = vi.fn(async () => true)
vi.mock('@/composables/useDialogs', () => ({
  useConfirm: () => ({ confirm: confirmMock }),
  useToast: () => ({ success: vi.fn(), error: vi.fn() }),
}))

const downscaleMock = vi.fn(async (f: File) => new File(['small'], f.name.replace(/\.\w+$/, '.jpg'), { type: 'image/jpeg' }))
vi.mock('@/utils/imageDownscale', async (orig) => ({
  ...(await orig<typeof import('@/utils/imageDownscale')>()),
  downscaleImage: (f: File) => downscaleMock(f),
}))

const uploadMock = vi.fn(async () => 'media-1')
vi.mock('@/composables/useFileUpload', () => ({
  useFileUpload: () => ({ uploadFile: uploadMock, progress: { value: 0 } }),
}))

import MyStudiesCard from '@/components/research/MyStudiesCard.vue'
import StudyJoinView from '@/views/research/StudyJoinView.vue'
import EvidenceMediaThumb from '@/components/research/EvidenceMediaThumb.vue'
import CampaignCaptureView from '@/views/research/CampaignCaptureView.vue'
import { useAuthStore } from '@/stores/auth'
import { useResearchRole } from '@/composables/useResearchRole'

const STUDY_ID = '11111111-2222-3333-4444-555555555555'

function study(over: Partial<PublicStudy> = {}): PublicStudy {
  return {
    id: STUDY_ID, title: 'Memoria del mercado', research_question: 'Q', description: '', status: 'active',
    cities: ['riobamba'], ethics_reference: '',
    consent_form: { id: 1, version: 2, title: 'C', body: 'Texto', data_uses: [], adult_only: true } as never,
    my_consent: { version: 2, accepted_at: '2026-01-01T00:00:00Z' }, needs_reconsent: false,
    instruments: [{ id: 'i1', title: 'Pretest', kind: 'pretest' as never, answered: false }],
    campaigns: [],
    ...over,
  }
}

const closed = () => study({ status: 'closed', instruments: [], campaigns: [], needs_reconsent: true })

function signIn() {
  useAuthStore().setAuth('tok', { id: 7 })
}

describe('closed studies (participant side)', () => {
  beforeEach(() => {
    backing.clear()
    setActivePinia(createPinia())
    signIn()
    mineMock.mockReset()
    joinMock.mockReset()
    revokeMock.mockReset()
    confirmMock.mockClear()
  })

  it('"Mis estudios" marks a closed study "Cerrado" with no pending actions', async () => {
    mineMock.mockResolvedValue([closed(), study({ id: 'other', title: 'Abierto' })])
    const wrapper = mount(MyStudiesCard)
    await flushPromises()
    const items = wrapper.findAll('li')
    expect(items[0]!.find('[data-test="closed-badge"]').text()).toBe('Cerrado')
    expect(items[0]!.text()).not.toContain('consentimiento') // no re-consent badge
    expect(items[0]!.text()).not.toMatch(/cuestionario/i)
    expect(items[1]!.find('[data-test="closed-badge"]').exists()).toBe(false)
  })

  it('the study page of a closed study: read-only, but withdraw + erase still work', async () => {
    routeState.params = { code: STUDY_ID }
    mineMock.mockResolvedValue([closed()])
    revokeMock.mockResolvedValue({ revoked: true })
    const wrapper = mount(StudyJoinView)
    await flushPromises()
    expect(wrapper.find('[data-test="closed-badge"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="closed-notice"]').exists()).toBe(true)
    // No consent / questionnaire / campaign actions.
    expect(wrapper.find('#q-title').exists()).toBe(false)
    expect(wrapper.find('#c-title').exists()).toBe(false)
    expect(wrapper.find('form').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('El consentimiento ha cambiado')
    // Leave + erase.
    expect(wrapper.find('[data-test="leave-section"]').exists()).toBe(true)
    await wrapper.get('#leave-delete').setValue(true)
    await wrapper.get('[data-test="leave-section"] button').trigger('click')
    await flushPromises()
    expect(revokeMock).toHaveBeenCalledWith(STUDY_ID, true)
  })

  it('a closed study reached by code (not a participant) offers nothing to join', async () => {
    routeState.params = { code: 'ABCD1234' }
    joinMock.mockResolvedValue(study({ status: 'closed', my_consent: null, instruments: [], campaigns: [] }))
    const wrapper = mount(StudyJoinView)
    await flushPromises()
    expect(wrapper.find('[data-test="closed-notice"]').text()).toMatch(/ya no recoge datos/i)
    expect(wrapper.find('form').exists()).toBe(false) // no ConsentPanel
    expect(wrapper.find('[data-test="leave-section"]').exists()).toBe(false)
  })
})

describe('research team area visibility', () => {
  it('study-team members without the researcher profile role see the team area', () => {
    setActivePinia(createPinia())
    const auth = useAuthStore()
    auth.setAuth('tok', { id: 7, profile: { role: { slug: 'contributor' } }, is_research_team_member: true })
    const { canSeeTeamArea, canCreateStudy } = useResearchRole()
    expect(canSeeTeamArea.value).toBe(true)
    expect(canCreateStudy.value).toBe(false)
    auth.setAuth('tok', { id: 7, profile: { role: { slug: 'contributor' } } })
    expect(canSeeTeamArea.value).toBe(false)
  })
})

describe('EvidenceMediaThumb (signed, expiring URLs)', () => {
  it('renders the signed URL directly and asks once for fresh URLs when it stops loading', async () => {
    const wrapper = mount(EvidenceMediaThumb, { props: { url: 'https://cdn.test/media/e1.jpg?sig=a', fileType: 'image' } })
    const img = wrapper.get('img')
    expect(img.attributes('src')).toBe('https://cdn.test/media/e1.jpg?sig=a')
    await img.trigger('error')
    expect(wrapper.emitted('expired')).toHaveLength(1)
    // Still broken → a manual "Recargar".
    const reload = wrapper.get('[data-test="thumb-reload"]')
    expect(reload.text()).toBe('Recargar')
    // Parent re-read the list: a fresh URL shows again; a second failure does
    // not loop automatically.
    await wrapper.setProps({ url: 'https://cdn.test/media/e1.jpg?sig=b' })
    await wrapper.get('img').trigger('error')
    expect(wrapper.emitted('expired')).toHaveLength(1)
    await wrapper.get('[data-test="thumb-reload"]').trigger('click')
    expect(wrapper.emitted('expired')).toHaveLength(2)
  })
})

describe('CampaignCaptureView', () => {
  const campaign: PublicCampaign = {
    id: 'camp-1', title: 'Puestos', question: '¿Qué ves?', instructions: '', city: 'riobamba',
    study: STUDY_ID, accepting: true, observation_form: [],
  } as never

  beforeEach(() => {
    backing.clear()
    setActivePinia(createPinia())
    signIn()
    routeState.params = { id: 'camp-1' }
    mineMock.mockReset().mockResolvedValue([study({ campaigns: [campaign] })])
    evidenceMineMock.mockReset()
    downscaleMock.mockClear()
  })

  it('"Mis evidencias" shows media_files URLs and re-reads the list once when one expires', async () => {
    const row = (sig: string): MyFieldEvidence => ({
      id: 'ev-1', campaign: 'camp-1', location: null, location_accuracy_m: null, note: '', observations: {},
      media: ['m1'], media_files: [{ id: 'm1', url: `https://cdn.test/media/m1.jpg?sig=${sig}`, file_type: 'image' }],
      review_status: 'pending', created_at: '2026-10-08T10:00:00Z',
    })
    evidenceMineMock.mockResolvedValueOnce([row('old')]).mockResolvedValueOnce([row('new')])
    const wrapper = mount(CampaignCaptureView)
    await flushPromises()
    const img = wrapper.get('img[src*="m1.jpg"]')
    expect(img.attributes('src')).toContain('sig=old')
    await img.trigger('error')
    await flushPromises()
    expect(evidenceMineMock).toHaveBeenCalledTimes(2)
    expect(wrapper.get('img[src*="m1.jpg"]').attributes('src')).toContain('sig=new')
  })

  it('photos are downscaled (EXIF stripped) on the device before upload', async () => {
    evidenceMineMock.mockResolvedValue([])
    const createObjectURL = vi.fn(() => 'blob:preview')
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL, revokeObjectURL: vi.fn() }))
    const wrapper = mount(CampaignCaptureView)
    await flushPromises()
    const input = wrapper.get('#evidence-photos')
    const original = new File(['big-raw-photo-with-exif'], 'IMG_1.HEIC', { type: '' })
    Object.defineProperty(input.element, 'files', { value: [original], configurable: true })
    await input.trigger('change')
    await flushPromises()
    expect(downscaleMock).toHaveBeenCalledWith(original)
    // F4 review #4 — no upload until the photo has alt text.
    uploadMock.mockClear()
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(uploadMock).not.toHaveBeenCalled()
    expect(wrapper.find('[data-testid="alt-text-error"]').exists()).toBe(true)
    await wrapper.get('[data-testid="evidence-photo"] textarea').setValue('Puesto de frutas en la feria')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const uploaded = uploadMock.mock.calls[0] as unknown as [File, string, { altText: string }]
    expect(uploaded[0].name).toBe('IMG_1.jpg')
    expect(uploaded[0]).not.toBe(original)
    expect(uploaded[2]).toEqual({ altText: 'Puesto de frutas en la feria' })
  })
})
