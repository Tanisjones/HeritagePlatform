import { describe, expect, it } from 'vitest'
import { mediaAlt, primaryImageAlt } from '@/utils/mediaAlt'
import { buildMarkerPopup } from '@/utils/mapPopup'
import { altTextServerError } from '@/utils/altText'

// F4 review #3 — the alt text people write must reach the <img> elements.
describe('displayed alt text', () => {
  it('prefers alt_text, then caption, then the generic fallback', () => {
    expect(mediaAlt({ alt_text: '  Torre  ', caption: 'Cap' }, 'Imagen de X')).toBe('Torre')
    expect(mediaAlt({ alt_text: '', caption: 'Cap' }, 'Imagen de X')).toBe('Cap')
    expect(mediaAlt(null, 'Imagen de X')).toBe('Imagen de X')
  })

  it('mirrors primary_image: main image first, else the first image', () => {
    expect(primaryImageAlt({ main_image: { alt_text: 'Main' }, images: [{ alt_text: 'First' }] }, 'f')).toBe('Main')
    expect(primaryImageAlt({ main_image: null, images: [{ alt_text: 'First' }] }, 'f')).toBe('First')
    expect(primaryImageAlt({}, 'f')).toBe('f')
  })

  it('map popups use the image alt, not just the title', () => {
    const node = buildMarkerPopup({ title: 'Catedral', image: 'https://x.test/a.jpg', imageAlt: 'Fachada de piedra' }, 'Ver', () => {})
    expect(node.querySelector('img')!.alt).toBe('Fachada de piedra')
  })
})

describe('altTextServerError (API rejects images without alt — F4 review #4)', () => {
  it('recognises the 400 body at the top level or keyed by the image field', () => {
    expect(altTextServerError({ alt_text: ['Las imágenes necesitan texto alternativo.'] })).toBe('Las imágenes necesitan texto alternativo.')
    expect(altTextServerError({ main_image: { alt_text: ['Falta.'] } })).toBe('Falta.')
    expect(altTextServerError({ images: ['La imagen 2 no tiene alt_text.'] })).toBe('La imagen 2 no tiene alt_text.')
    expect(altTextServerError({ alt_text: [] })).toBe('')
  })

  it('ignores unrelated errors', () => {
    expect(altTextServerError({ title: ['Obligatorio'] })).toBeNull()
    expect(altTextServerError('boom')).toBeNull()
    expect(altTextServerError(null)).toBeNull()
  })
})
