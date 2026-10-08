import { CITY_STORAGE_KEY } from '@/services/api'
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

/**
 * Where an app launch on `/` should land, or null to stay on the gateway.
 * Only for the very first navigation: tapping the logo inside the app must
 * still reach the gateway (to pick another city).
 */
export function pwaLaunchRedirect(opts: {
  isFirstNavigation: boolean
  standalone: boolean
  chosenSlug: string | null
}): string | null {
  if (!opts.isFirstNavigation || !opts.standalone || !opts.chosenSlug) return null
  return `/${segmentForSlug(opts.chosenSlug)}`
}
