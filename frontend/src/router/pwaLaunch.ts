import { ALL_CITIES, CITY_STORAGE_KEY } from '@/services/api'
import { segmentForSlug } from './cityContext'

/**
 * Installed-app launch: the manifest's start_url is the gateway (`/`), but an
 * installed PWA should open straight into the city the user last CHOSE
 * (hp_city). The plain website keeps showing the gateway.
 */

/** Launched as an installed app (standalone display mode, or iOS home screen). */
export function isStandaloneDisplay(): boolean {
  if (typeof window === 'undefined') return false
  const nav = window.navigator as Navigator & { standalone?: boolean }
  if (nav.standalone === true) return true
  if (typeof window.matchMedia !== 'function') return false
  return (
    window.matchMedia('(display-mode: standalone)').matches ||
    window.matchMedia('(display-mode: fullscreen)').matches ||
    window.matchMedia('(display-mode: minimal-ui)').matches
  )
}

export function readChosenCity(): string | null {
  try {
    return localStorage.getItem(CITY_STORAGE_KEY)
  } catch {
    return null
  }
}

/** How long an app launch waits for the cities catalogue before showing the gateway. */
export const CATALOG_WAIT_MS = 2500

/**
 * Where an app launch on `/` should land, or null to stay on the gateway.
 * Only for the very first navigation: tapping the logo inside the app must
 * still reach the gateway (to pick another city).
 *
 * `knownSlugs` is the loaded cities catalogue (null = it could not be loaded
 * in time): a stale hp_city (deactivated / renamed city) must land on the
 * gateway, never on a 404.
 */
export function pwaLaunchRedirect(opts: {
  isFirstNavigation: boolean
  standalone: boolean
  chosenSlug: string | null
  knownSlugs: readonly string[] | null
}): string | null {
  if (!opts.isFirstNavigation || !opts.standalone || !opts.chosenSlug) return null
  if (opts.chosenSlug !== ALL_CITIES) {
    if (!opts.knownSlugs || !opts.knownSlugs.includes(opts.chosenSlug)) return null
  }
  return `/${segmentForSlug(opts.chosenSlug)}`
}

/** Is it worth waiting for the catalogue at all (cheap pre-check)? */
export function wantsPwaLaunchRedirect(opts: {
  isFirstNavigation: boolean
  standalone: boolean
  chosenSlug: string | null
}): boolean {
  return opts.isFirstNavigation && opts.standalone && !!opts.chosenSlug
}

/**
 * Load the catalogue (shared in-flight request) but give up after `timeoutMs`
 * — a slow/offline network shows the gateway instead of a blank launch.
 * Resolves the known slugs, or null when the catalogue is unavailable.
 */
export async function catalogSlugsWithin(
  load: () => Promise<unknown>,
  slugs: () => readonly string[],
  timeoutMs = CATALOG_WAIT_MS,
): Promise<readonly string[] | null> {
  let timer: ReturnType<typeof setTimeout> | undefined
  const timeout = new Promise<'timeout'>((resolve) => {
    timer = setTimeout(() => resolve('timeout'), timeoutMs)
  })
  try {
    const outcome = await Promise.race([load().then(() => 'loaded' as const), timeout])
    if (outcome === 'timeout') return null
    const list = slugs()
    return list.length ? list : null
  } catch {
    return null
  } finally {
    if (timer) clearTimeout(timer)
  }
}
