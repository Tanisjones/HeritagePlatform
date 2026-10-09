/**
 * UI-language resolution, kept free of Vue/i18n so it can be unit-tested.
 *
 * Order (first match wins):
 *  1. the user's explicit choice (hp_locale, unless flagged automatic);
 *  2. the browser's preferred languages, among the shipped ones (es/en/ca);
 *  3. the active city's language (City.default_language) — used ONLY when no
 *     supported browser language matches. At startup it comes from the
 *     languages cached with the last catalog (hp_city_languages), so the very
 *     first request already carries the right Accept-Language; otherwise
 *     applyCityLanguage (./index.ts) adopts it once the catalog arrives;
 *  4. Spanish.
 *
 * The automatic pick is resolved once per session: it is persisted
 * (hp_locale + hp_locale_auto) and, once a city language was adopted in this
 * tab session (hp_locale_session), navigating to another city does not flip
 * the UI language again.
 */
export const SUPPORTED_LOCALES = ['es', 'en', 'ca'] as const
export type SupportedLocale = (typeof SUPPORTED_LOCALES)[number]
export type LocaleSource = 'user' | 'auto'
/** Why the automatic locale was picked (diagnostics + applyCityLanguage). */
export type LocaleOrigin = 'user' | 'browser' | 'city' | 'session' | 'previous' | 'default'

/** Active UI locale, also sent as Accept-Language by the API client. */
export const LOCALE_STORAGE_KEY = 'hp_locale'
/** '1' when hp_locale was set automatically (browser/city), not by the user. */
export const LOCALE_AUTO_KEY = 'hp_locale_auto'
/** sessionStorage: '1' once the automatic locale was settled in this session. */
export const LOCALE_SESSION_KEY = 'hp_locale_session'
/** slug → default_language, cached from the last city catalog. */
export const CITY_LANGUAGES_KEY = 'hp_city_languages'
export const DEFAULT_LOCALE: SupportedLocale = 'es'

/** Labels shown by the language switchers (each in its own language). */
export const LOCALE_NAMES: Record<SupportedLocale, string> = {
    es: 'Español',
    en: 'English',
    ca: 'Català',
}

export function normalizeLocale(rawLocale: string | null | undefined): SupportedLocale | null {
    if (!rawLocale) return null
    const normalized = rawLocale.trim().toLowerCase().split(/[-_]/)[0] ?? ''
    return (SUPPORTED_LOCALES as readonly string[]).includes(normalized) ? (normalized as SupportedLocale) : null
}

/** The first browser language the UI ships, if any. */
export function browserLocale(browserLanguages: readonly string[] | undefined): SupportedLocale | null {
    for (const lang of browserLanguages ?? []) {
        const browser = normalizeLocale(lang)
        if (browser) return browser
    }
    return null
}

export interface LocaleInputs {
    stored?: string | null
    storedIsAuto?: boolean
    /** An automatic pick was already settled earlier in this session. */
    sessionResolved?: boolean
    cityLanguage?: string | null
    browserLanguages?: readonly string[]
}

export function resolveInitialLocale(inputs: LocaleInputs): {
    locale: SupportedLocale
    source: LocaleSource
    origin: LocaleOrigin
} {
    const stored = normalizeLocale(inputs.stored)
    if (stored && !inputs.storedIsAuto) return { locale: stored, source: 'user', origin: 'user' }

    const browser = browserLocale(inputs.browserLanguages)
    if (browser) return { locale: browser, source: 'auto', origin: 'browser' }

    // Same session, automatic pick already made: keep it (no flip on reload or
    // on a full-page city switch).
    if (stored && inputs.sessionResolved) return { locale: stored, source: 'auto', origin: 'session' }

    const city = normalizeLocale(inputs.cityLanguage)
    if (city) return { locale: city, source: 'auto', origin: 'city' }

    // A previous session's automatic pick still beats the hard default (not
    // settled: this session's city may still bring its own language).
    if (stored) return { locale: stored, source: 'auto', origin: 'previous' }
    return { locale: DEFAULT_LOCALE, source: 'auto', origin: 'default' }
}

/** First path segment, i.e. the city slug of a /:citySlug URL (or null). */
export function citySegment(pathname: string | null | undefined): string | null {
    const segment = (pathname ?? '').split('/').filter(Boolean)[0]
    return segment ? decodeURIComponent(segment) : null
}

/**
 * The cached language of the city the page is about to show: the URL's city,
 * else (unprefixed account pages) the chosen city. Unknown slugs — the gateway,
 * '/login', '/all' — have no entry and yield null.
 */
export function cachedCityLanguage(
    pathname: string | null | undefined,
    chosenSlug: string | null | undefined,
    rawMap: string | null | undefined
): string | null {
    let map: Record<string, unknown>
    try {
        map = rawMap ? (JSON.parse(rawMap) as Record<string, unknown>) : {}
    } catch {
        return null
    }
    if (!map || typeof map !== 'object') return null
    const segment = citySegment(pathname)
    if (!segment || segment === 'all') return null // gateway / cross-city mode
    const fromUrl = map[segment]
    if (typeof fromUrl === 'string') return fromUrl
    // Not a known city URL (an unprefixed account page): the chosen city.
    const fromChosen = chosenSlug ? map[chosenSlug] : undefined
    return typeof fromChosen === 'string' ? fromChosen : null
}

/** Cache slug → default_language from a fresh catalog (best effort). */
export function rememberCityLanguages(cities: readonly { slug: string; default_language?: string | null }[]): void {
    try {
        if (typeof localStorage === 'undefined') return
        const map: Record<string, string> = {}
        for (const city of cities) if (city.slug && city.default_language) map[city.slug] = city.default_language
        localStorage.setItem(CITY_LANGUAGES_KEY, JSON.stringify(map))
    } catch {
        /* storage unavailable — non-fatal */
    }
}

/** BCP-47 tag for Intl date/number formatting of a UI locale. */
export function intlLocale(locale: string | null | undefined): string {
    switch (normalizeLocale(locale)) {
        case 'en':
            return 'en-GB'
        case 'ca':
            return 'ca-ES'
        default:
            return 'es-ES'
    }
}
