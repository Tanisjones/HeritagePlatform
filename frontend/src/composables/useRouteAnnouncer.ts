import { nextTick, onBeforeUnmount, ref } from 'vue'
import { START_LOCATION, type RouteLocationNormalized, type Router } from 'vue-router'
import { focusInModal, focusIsFree, focusPageStart, observeHeading, pageTitleFor } from '@/utils/a11y'

export interface RouteAnnouncerOptions {
  /** Brand appended to every document title. */
  brand: () => string
  /** Live-region message for a new page ("Página cargada: …"). */
  message: (title: string) => string
  /** Translate a route's `meta.titleKey` (a sub-page such as a hub tab). */
  translate?: (key: string) => string
  /** Keep watching for a late h1 at most this long (ms). */
  timeoutMs?: number
}

declare module 'vue-router' {
  interface RouteMeta {
    /**
     * Sub-page label (i18n key) prefixed to the page's h1 in document.title,
     * e.g. the account hub tabs: "Perfil · Mi cuenta · Plataforma".
     */
    titleKey?: string
    /**
     * Routes sharing a tabGroup are tabs of ONE page: switching between them
     * updates the title and announces it, but never moves focus to the h1.
     */
    tabGroup?: string
  }
}

// The next navigation only re-addresses the page already on screen (a draft
// saved for the first time: /new → /:id/edit). Set by markInPlaceNavigation().
let inPlaceNext = false

/**
 * Call right before a `router.replace` that keeps the same view on screen
 * (e.g. "Guardar" on a new lesson plan swaps /new for /:id/edit): the title is
 * refreshed quietly, focus and the live region are left alone.
 */
export function markInPlaceNavigation(): void {
  inPlaceNext = true
}

/**
 * SPA navigations don't reload the page, so assistive tech is never told the
 * page changed and focus stays on the link that was activated (often in a
 * menu that has just disappeared). After every real navigation this:
 *  - sets document.title from the new page's h1 (WCAG 2.4.2) — watching the
 *    DOM (MutationObserver, up to `timeoutMs`, 10 s by default) so a page
 *    whose h1 only renders after its data arrives still gets its title;
 *  - tells the user ONCE that the page changed. The choice: when focus is
 *    free (on <body>, on the removed link of the previous page, or still on
 *    the link that triggered the navigation) focus moves to the h1 (or
 *    <main>) and the screen reader reads it — no live message on top. When the
 *    user has put focus somewhere else in the meantime, or the route is a tab
 *    of the same page (meta.tabGroup), focus is left alone and the new title
 *    is announced through the polite live region (App.vue) instead. Focus the
 *    user placed is never stolen, and nothing fires while a modal dialog owns
 *    the focus (walk-mode sheets announce themselves).
 * In-place URL syncs (same path: filters, query, hash) and navigations marked
 * with markInPlaceNavigation() are not page changes. The first load only sets
 * the title: focus starts at the top of the document, where the skip link is.
 */
export function useRouteAnnouncer(router: Router, opts: RouteAnnouncerOptions) {
  const announcement = ref('')
  const timeoutMs = opts.timeoutMs ?? 10_000
  let seq = 0
  let cancel: (() => void) | null = null

  const titleFor = (to: RouteLocationNormalized, heading: HTMLElement | null): string => {
    const text = heading?.textContent?.replace(/\s+/g, ' ').trim() ?? ''
    const key = to.meta.titleKey
    const sub = key && opts.translate ? opts.translate(key) : ''
    return pageTitleFor(sub && text ? `${sub} · ${text}` : sub || text, opts.brand())
  }

  const announce = (mine: number, title: string) => {
    // Clear first so the same title twice in a row is still announced.
    announcement.value = ''
    setTimeout(() => {
      if (mine === seq) announcement.value = opts.message(title)
    }, 50)
  }

  const remove = router.afterEach(async (to, from, failure) => {
    const inPlace = inPlaceNext
    inPlaceNext = false
    if (failure) return
    const initial = from === START_LOCATION
    if (!initial && to.path === from.path) return
    const sameTabGroup = !initial && !!to.meta.tabGroup && to.meta.tabGroup === from.meta.tabGroup
    // What had focus when the navigation happened: usually the activated link.
    const trigger = typeof document !== 'undefined' ? document.activeElement : null
    const mine = ++seq
    cancel?.()
    cancel = null
    // afterEach runs before <RouterView> re-renders: let the new view replace
    // the old one first, or the old page's h1 would be picked up.
    await nextTick()
    if (mine !== seq) return
    cancel = observeHeading(document, timeoutMs, (heading) => {
      if (mine !== seq) return
      const title = titleFor(to, heading)
      document.title = title
      if (initial || inPlace) return
      if (focusInModal(document)) return
      const untouched = focusIsFree(document) || document.activeElement === trigger
      if (!sameTabGroup && untouched) {
        focusPageStart(document)
        return
      }
      announce(mine, title)
    })
  })

  // The first navigation may already have resolved before this ran (App
  // mounts after router.isReady): give that page its title too.
  void router.isReady().then(() => {
    if (seq) return
    const to = router.currentRoute.value
    cancel = observeHeading(document, timeoutMs, (heading) => {
      if (!seq) document.title = titleFor(to, heading)
    })
  })

  onBeforeUnmount(() => {
    remove()
    cancel?.()
  })
  return { announcement }
}

