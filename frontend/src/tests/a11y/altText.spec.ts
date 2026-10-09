import { describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick, ref } from 'vue'
import AltTextField from '@/components/common/AltTextField.vue'
import CaptureStep from '@/components/contribution/quick/CaptureStep.vue'
import { imagesMissingAlt, isAltTextValid, normalizeAltText } from '@/utils/altText'
import { validateStep, type QuickDraftState } from '@/utils/quickContributionValidation'
import { sendContributionEntry } from '@/services/contributionSender'
import type { CapturedMedia, OutboxEntry } from '@/types/contribution'

const image = (localId: string, extra: Partial<CapturedMedia> = {}): CapturedMedia => ({
  localId,
  kind: 'image',
  source: 'gallery',
  blob: new Blob(['x'], { type: 'image/jpeg' }),
  name: `${localId}.jpg`,
  mimeType: 'image/jpeg',
  size: 1,
  ...extra,
})

describe('alt text rules', () => {
  it('requires at least 3 meaningful characters, trimmed and capped at 500', () => {
    expect(isAltTextValid('')).toBe(false)
    expect(isAltTextValid('   ab  ')).toBe(false)
    expect(isAltTextValid('Torre')).toBe(true)
    expect(normalizeAltText('  dos\n  torres ')).toBe('dos torres')
    expect(normalizeAltText('a'.repeat(600))).toHaveLength(500)
  })

  it('only images need it', () => {
    const audio: CapturedMedia = { ...image('a'), kind: 'audio' }
    expect(imagesMissingAlt([image('i1'), image('i2', { altText: 'Fachada con dos torres' }), audio]).map((m) => m.localId)).toEqual(['i1'])
  })

  it('blocks the capture step of the quick flow while an image lacks it', () => {
    const base: QuickDraftState = {
      mediaCount: 1,
      textOnly: false,
      fields: { title: '', description: '', heritage_type: null, heritage_category: null, parish: null, location: null } as never,
      parishesAvailable: false,
    }
    expect(validateStep('capture', { ...base, imagesWithoutAlt: 1 })).toContain('a11y.altText.missing')
    expect(validateStep('capture', { ...base, imagesWithoutAlt: 0 })).toEqual([])
    expect(validateStep('review', { ...base, imagesWithoutAlt: 1 })).toContain('a11y.altText.missing')
  })
})

describe('AltTextField', () => {
  it('is a labelled, required field with a hint, and shows the error after blur', async () => {
    const w = mount(AltTextField, { props: { modelValue: '', subject: 'la foto 1' } })
    const textarea = w.get('textarea')
    const label = w.get('label')
    expect(label.attributes('for')).toBe(textarea.attributes('id'))
    expect(label.text()).toContain('Texto alternativo de la foto 1')
    expect(textarea.attributes('required')).toBeDefined()
    expect(textarea.attributes('aria-required')).toBe('true')
    const hintId = textarea.attributes('aria-describedby')!
    expect(w.get(`#${hintId}`).text()).toMatch(/Describe en una frase/)
    expect(w.find('[data-testid="alt-text-error"]').exists()).toBe(false)

    await textarea.trigger('blur')
    expect(w.get('[data-testid="alt-text-error"]').text()).toMatch(/texto alternativo/i)
    expect(textarea.attributes('aria-invalid')).toBe('true')
    expect(textarea.attributes('aria-describedby')).toContain(w.get('[data-testid="alt-text-error"]').attributes('id'))
  })

  it('accepts a valid description', async () => {
    const w = mount(AltTextField, { props: { modelValue: 'Puerta de madera tallada', showError: true } })
    expect(w.find('[data-testid="alt-text-error"]').exists()).toBe(false)
    expect(w.get('textarea').attributes('aria-invalid')).toBe('false')
  })
})

describe('CaptureStep', () => {
  it('asks for alt text under every captured image (not for audio)', async () => {
    URL.createObjectURL = vi.fn(() => 'blob:x')
    URL.revokeObjectURL = vi.fn()
    const media = ref<CapturedMedia[]>([image('p1'), { ...image('a1'), kind: 'audio', name: 'a1.webm' }])
    const w = mount(CaptureStep, {
      props: {
        media: media.value,
        'onUpdate:media': (v: CapturedMedia[]) => (media.value = v),
        textOnly: false,
        showAltErrors: true,
      },
    })
    const fields = w.findAll('[data-testid="alt-text-field"]')
    expect(fields).toHaveLength(1)
    expect(fields[0]!.get('label').text()).toContain('la foto 1')
    // Forced errors (a refused "Siguiente") are visible right away.
    expect(w.find('[data-testid="alt-text-error"]').exists()).toBe(true)
    await fields[0]!.get('textarea').setValue('Plato de fritada con mote')
    await nextTick()
    expect(media.value[0]!.altText).toBe('Plato de fritada con mote')
    expect(w.get('img').attributes('alt')).toBe('Plato de fritada con mote')
  })
})

describe('sending alt text', () => {
  const entry = (media: CapturedMedia[]): OutboxEntry =>
    ({
      id: 'e1',
      createdAt: 0,
      updatedAt: 0,
      ownerId: 1,
      citySlug: 'riobamba',
      clientUuid: 'u1',
      fields: { title: 't', description: 'd' },
      media,
      mediaIds: { images: [], audio: [], video: [], documents: [] },
      status: 'pending',
      attempts: 0,
    }) as unknown as OutboxEntry

  it('uploads new images with their alt text and patches images uploaded before it was written', async () => {
    const upload = vi.fn(async () => 'srv-new')
    const setAlt = vi.fn(async () => undefined)
    const post = vi.fn(async () => ({ data: { id: 'c1' } }))
    const early = image('early', { mediaId: 'srv-early', altText: 'Iglesia de Balbanera' })
    const fresh = image('fresh', { altText: '  Campanario  ' })
    const result = await sendContributionEntry(entry([early, fresh]), { upload, setAlt, post })
    expect(result.ok).toBe(true)
    expect(upload).toHaveBeenCalledWith(expect.any(File), 'image', { altText: 'Campanario' })
    expect(setAlt).toHaveBeenCalledTimes(1)
    expect(setAlt).toHaveBeenCalledWith('srv-early', 'Iglesia de Balbanera')
    expect(early.altSynced).toBe('Iglesia de Balbanera')
    // A retry does not patch again.
    await sendContributionEntry(entry([early, fresh]), { upload, setAlt, post })
    expect(setAlt).toHaveBeenCalledTimes(1)
  })
})
