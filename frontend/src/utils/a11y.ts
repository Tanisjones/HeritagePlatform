/**
 * App-wide accessibility helpers (WCAG 2.2 AA): reduced motion, the skip
 * link target and focus/title management after a client-side navigation.
 */

/** id of the app's <main> landmark (target of the "skip to content" link). */
export const MAIN_ID = 'main'

/** The user asked the OS for less motion (CSS honours it in style.css). */
export function prefersReducedMotion(): boolean {
  try {
    return typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  } catch {
    return false
  }
}

/** 'smooth' unless the user prefers reduced motion. */
export function scrollBehaviorPreference(): ScrollBehavior {
  return prefersReducedMotion() ? 'auto' : 'smooth'
}

/** "<page heading> · <brand>", or just the brand when they are the same. */
export function pageTitleFor(heading: string | null | undefined, brand: string): string {
  const clean = (heading ?? '').replace(/\s+/g, ' ').trim()
  if (!clean || clean === brand) return brand
  return `${clean} · ${brand}`
}

export function mainElement(doc: Document = document): HTMLElement | null {
  return doc.getElementById(MAIN_ID)
}

/** The page's first-level heading inside <main>, if it has rendered. */
export function pageHeading(doc: Document = document): HTMLElement | null {
  const main = mainElement(doc)
  const h1 = (main ?? doc).querySelector<HTMLElement>('h1')
  return h1 && h1.textContent?.trim() ? h1 : null
}

/**
 * Move keyboard/screen-reader focus to the start of the new page: its h1
 * when there is one, else <main>. Neither is in the tab order (tabindex -1),
 * so the next Tab continues from there. Returns the focused element.
 */
export function focusPageStart(doc: Document = document): HTMLElement | null {
  const target = pageHeading(doc) ?? mainElement(doc)
  if (!target) return null
  if (!target.hasAttribute('tabindex')) target.setAttribute('tabindex', '-1')
  target.focus({ preventScroll: true })
  return target
}

/** Skip link: jump to <main> without touching the router/URL. */
export function skipToMain(event?: Event, doc: Document = document): void {
  event?.preventDefault()
  const main = mainElement(doc)
  if (!main) return
  main.focus()
  main.scrollIntoView({ block: 'start', behavior: 'auto' })
}

/**
 * Resolve once the new view's h1 is in the DOM (lazy route chunks and data
 * loads render it late), or after `timeoutMs` with whatever is there.
 */
export function waitForHeading(doc: Document = document, timeoutMs = 1500, stepMs = 50): Promise<HTMLElement | null> {
  return new Promise((resolve) => {
    const started = Date.now()
    const tick = () => {
      const h1 = pageHeading(doc)
      if (h1 || Date.now() - started >= timeoutMs) return resolve(h1)
      setTimeout(tick, stepMs)
    }
    tick()
  })
}

/**
 * Watch for the page's h1 with a MutationObserver: `onHeading(h1)` runs as
 * soon as an h1 with text is in <main> (immediately if it already is), or
 * `onHeading(null)` once `timeoutMs` passes without one. A slow detail page
 * whose h1 only renders after its data arrives (seconds later) still gets its
 * title. Returns a cancel function (a newer navigation took over).
 */
export function observeHeading(
  doc: Document,
  timeoutMs: number,
  onHeading: (heading: HTMLElement | null) => void,
): () => void {
  let done = false
  let observer: MutationObserver | null = null
  let timer: ReturnType<typeof setTimeout> | null = null
  const finish = (heading: HTMLElement | null) => {
    if (done) return
    done = true
    observer?.disconnect()
    if (timer) clearTimeout(timer)
    onHeading(heading)
  }
  const check = () => {
    const h1 = pageHeading(doc)
    if (h1) finish(h1)
  }
  check()
  if (done) return () => undefined
  if (typeof MutationObserver !== 'undefined') {
    observer = new MutationObserver(check)
    observer.observe(doc.body ?? doc.documentElement, { childList: true, subtree: true, characterData: true })
  }
  timer = setTimeout(() => finish(pageHeading(doc)), timeoutMs)
  return () => {
    done = true
    observer?.disconnect()
    if (timer) clearTimeout(timer)
  }
}

/**
 * Nobody owns focus: it is on <body>/<html>, nowhere, or on an element that
 * was removed with the previous page. Only then may the app move it.
 */
export function focusIsFree(doc: Document = document): boolean {
  const active = doc.activeElement as HTMLElement | null
  return !active || active === doc.body || active === doc.documentElement || !active.isConnected
}

/** Focus is inside an open modal (a dialog/sheet owns the reading order). */
export function focusInModal(doc: Document = document): boolean {
  const active = doc.activeElement as HTMLElement | null
  return !!active?.closest?.('[role="dialog"][aria-modal="true"], [role="alertdialog"][aria-modal="true"]')
}
