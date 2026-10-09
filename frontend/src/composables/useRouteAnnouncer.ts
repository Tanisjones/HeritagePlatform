import { nextTick, onBeforeUnmount, ref } from 'vue'
import { START_LOCATION, type Router } from 'vue-router'
import { focusPageStart, pageTitleFor, waitForHeading } from '@/utils/a11y'

export interface RouteAnnouncerOptions {
  /** Brand appended to every document title. */
  brand: () => string
  /** Live-region message for a new page ("Página cargada: …"). */
  message: (title: string) => string
  /** Wait for the h1 at most this long (ms). */
  timeoutMs?: number
}

/**
 * SPA navigations don't reload the page, so assistive tech is never told the
 * page changed and focus stays on the link that was activated (often in a
 * menu that has just disappeared). After every real navigation this:
 *  - sets document.title from the new page's h1 (WCAG 2.4.2),
 *  - moves focus to that h1 (or <main>) so the next Tab starts in the page,
 *  - announces the new title through a polite live region (App.vue).
 * In-place URL syncs (same path: filters, query, hash) are not navigations,
 * the same policy as router/scroll.ts. The first load only sets the title:
 * focus starts at the top of the document, where the skip link is.
 */
export function useRouteAnnouncer(router: Router, opts: RouteAnnouncerOptions) {
  const announcement = ref('')
  let seq = 0

  const remove = router.afterEach(async (to, from, failure) => {
    if (failure) return
    const initial = from === START_LOCATION
    if (!initial && to.path === from.path) return
    const mine = ++seq
    // afterEach runs before <RouterView> re-renders: let the new view replace
    // the old one first, or the old page's h1 would be picked up.
    await nextTick()
    const heading = await waitForHeading(document, opts.timeoutMs ?? 1500)
    if (mine !== seq) return // a newer navigation took over
    const title = pageTitleFor(heading?.textContent, opts.brand())
    document.title = title
    if (initial) return
    focusPageStart(document)
    // Clear first so the same title twice in a row is still announced.
    announcement.value = ''
    setTimeout(() => {
      if (mine === seq) announcement.value = opts.message(title)
    }, 50)
  })

  // The first navigation may already have resolved before this ran (App
  // mounts after router.isReady): give that page its title too.
  void router.isReady().then(async () => {
    if (seq) return
    const heading = await waitForHeading(document, opts.timeoutMs ?? 1500)
    if (!seq) document.title = pageTitleFor(heading?.textContent, opts.brand())
  })

  onBeforeUnmount(remove)
  return { announcement }
}
