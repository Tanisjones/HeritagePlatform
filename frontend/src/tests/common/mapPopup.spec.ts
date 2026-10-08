import { describe, it, expect, vi } from 'vitest'
import { buildMarkerPopup } from '@/utils/mapPopup'

describe('buildMarkerPopup', () => {
  it('renders user content as text, never as markup', () => {
    const evil = '<img src=x onerror="alert(1)">'
    const el = buildMarkerPopup(
      { title: evil, category: '<script>alert(2)</script>', image: 'https://example.test/a.png" onload="alert(3)' },
      'Ver detalles',
      () => {},
    )

    expect(el.querySelector('h3')!.textContent).toBe(evil)
    expect(el.querySelector('p')!.textContent).toBe('<script>alert(2)</script>')
    expect(el.querySelector('script')).toBeNull()
    // Only the deliberate cover image exists, and it carries no injected handler.
    const imgs = el.querySelectorAll('img')
    expect(imgs.length).toBe(1)
    expect(imgs[0]!.getAttribute('onload')).toBeNull()
    expect(imgs[0]!.getAttribute('onerror')).toBeNull()
    expect(imgs[0]!.alt).toBe(evil)
  })

  it('omits optional image/category and wires the details button', () => {
    const onDetails = vi.fn()
    const el = buildMarkerPopup({ title: 'Catedral' }, 'Ver detalles', onDetails)

    expect(el.querySelector('img')).toBeNull()
    expect(el.querySelector('p')).toBeNull()
    const button = el.querySelector('button')!
    expect(button.textContent).toBe('Ver detalles')
    button.click()
    expect(onDetails).toHaveBeenCalledTimes(1)
  })
})
