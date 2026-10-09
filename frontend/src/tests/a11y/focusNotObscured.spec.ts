import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const css = readFileSync(resolve(process.cwd(), 'src/style.css'), 'utf8')

// F4 review #5 — WCAG 2.4.11: the fixed bottom tab bar covered focused
// controls near the bottom of the viewport. The scroll padding must follow
// the bar's own space variable (0 when the route hides the bar).
describe('focus is never scrolled under the tab bar', () => {
  const htmlRule = /(^|\n)html\s*\{([^}]*)\}/.exec(css)?.[2] ?? ''

  it('pads scrolling at the bottom by the tab bar space and at the top by the header', () => {
    expect(htmlRule).toMatch(/scroll-padding-bottom:\s*calc\(var\(--hp-tabbar-space\)/)
    expect(htmlRule).toMatch(/scroll-padding-top:\s*var\(--hp-header-space\)/)
  })

  it('the tab bar space includes the safe-area inset', () => {
    expect(css).toMatch(/--hp-tabbar-space:\s*calc\(4rem \+ env\(safe-area-inset-bottom\)\)/)
  })
})
