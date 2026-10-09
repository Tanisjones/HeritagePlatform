import { watch } from 'vue'
import { createI18n } from 'vue-i18n'
import en from './locales/en.json'
import es from './locales/es.json'
import ca from './locales/ca.json'
import {
    CITY_LANGUAGES_KEY,
    LOCALE_AUTO_KEY,
    LOCALE_SESSION_KEY,
    LOCALE_STORAGE_KEY,
    browserLocale,
    cachedCityLanguage,
    normalizeLocale,
    resolveInitialLocale,
    type LocaleSource,
    type SupportedLocale,
} from './locale'

export { SUPPORTED_LOCALES, normalizeLocale, resolveInitialLocale } from './locale'
export type { SupportedLocale } from './locale'

// localStorage can be absent (SSR, web workers, some test runtimes) — access it
// defensively so importing this module never throws.
const safeGet = (key: string): string | null => {
    try {
        return typeof localStorage !== 'undefined' ? localStorage.getItem(key) : null
    } catch {
        return null
    }
}

const safeSet = (key: string, value: string | null): void => {
    try {
        if (typeof localStorage === 'undefined') return
        if (value === null) localStorage.removeItem(key)
        else localStorage.setItem(key, value)
    } catch {
        /* storage unavailable — non-fatal */
    }
}

const sessionGet = (key: string): string | null => {
    try {
        return typeof sessionStorage !== 'undefined' ? sessionStorage.getItem(key) : null
    } catch {
        return null
    }
}

const sessionSet = (key: string, value: string): void => {
    try {
        if (typeof sessionStorage !== 'undefined') sessionStorage.setItem(key, value)
    } catch {
        /* storage unavailable — non-fatal */
    }
}

const browserLanguages = (): readonly string[] => {
    if (typeof navigator === 'undefined') return []
    if (navigator.languages && navigator.languages.length > 0) return navigator.languages
    return navigator.language ? [navigator.language] : []
}

const initial = resolveInitialLocale({
    stored: safeGet(LOCALE_STORAGE_KEY),
    storedIsAuto: safeGet(LOCALE_AUTO_KEY) === '1',
    sessionResolved: sessionGet(LOCALE_SESSION_KEY) === '1',
    cityLanguage: cachedCityLanguage(
        typeof window !== 'undefined' ? window.location.pathname : null,
        safeGet('hp_city'),
        safeGet(CITY_LANGUAGES_KEY)
    ),
    browserLanguages: browserLanguages(),
})

/** A supported browser language matched: the city language never applies. */
const browserMatched = browserLocale(browserLanguages()) !== null
// The cached city language (or a pick carried over in this session) settles
// the automatic choice right away — the catalog must not flip it again.
if (initial.origin === 'city' || initial.origin === 'session') sessionSet(LOCALE_SESSION_KEY, '1')

const i18n = createI18n({
    locale: initial.locale,
    // Spanish is the source language: Catalan falls back to it, then English.
    fallbackLocale: { ca: ['es', 'en'], es: ['en'], default: ['es'] },
    legacy: false, // use Composition API
    messages: {
        es,
        en,
        ca,
    },
})

/**
 * Where the next locale change comes from. Every change made through the
 * language switcher (a plain `locale = code`) is the user's explicit choice;
 * only `applyCityLanguage` marks its change as automatic.
 */
let nextSource: LocaleSource = initial.source

// Keep the persisted locale and <html lang> (index.html ships a static
// default) in sync with the active locale — at startup and on every switch.
// hp_locale always holds the active locale (the API client sends it as
// Accept-Language); hp_locale_auto marks it as not chosen by the user, so a
// city's own language may still replace it.
const applyLocale = (rawLocale: unknown): void => {
    const current = normalizeLocale(typeof rawLocale === 'string' ? rawLocale : null)
    const source = nextSource
    nextSource = 'user'
    if (!current) return
    safeSet(LOCALE_STORAGE_KEY, current)
    safeSet(LOCALE_AUTO_KEY, source === 'auto' ? '1' : null)
    if (typeof document !== 'undefined') document.documentElement.lang = current
}

// vue-i18n v9+ exposes the locale as a Ref when legacy: false.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const localeRef = (i18n.global as any).locale as { value: string } | undefined
if (localeRef && typeof localeRef === 'object' && 'value' in localeRef) {
    watch(localeRef, applyLocale, { immediate: true })
}

/**
 * The user picked a language (header switcher). Marks it explicit even when it
 * is already the active one (no change event → the watcher would not run).
 */
export function chooseLocale(code: string): void {
    const target = normalizeLocale(code)
    if (!target || !localeRef) return
    nextSource = 'user'
    if (localeRef.value === target) applyLocale(target)
    else localeRef.value = target
}

/** True while the UI language was never chosen explicitly by the user. */
export function isAutomaticLocale(): boolean {
    return !normalizeLocale(safeGet(LOCALE_STORAGE_KEY)) || safeGet(LOCALE_AUTO_KEY) === '1'
}

/**
 * The active city speaks `language` (City.default_language from the
 * catalog): adopt it as the UI language only when the user picked none, no
 * supported browser language matched, and no automatic pick was settled yet in
 * this session (so browsing between cities never flips the UI). Ignored for
 * languages the UI does not ship.
 */
export function applyCityLanguage(language: string | null | undefined): SupportedLocale | null {
    const target = normalizeLocale(language)
    if (!target || !localeRef || !isAutomaticLocale() || browserMatched) return null
    if (sessionGet(LOCALE_SESSION_KEY) === '1') return null
    sessionSet(LOCALE_SESSION_KEY, '1')
    if (localeRef.value === target) return null
    nextSource = 'auto'
    localeRef.value = target
    return target
}

export default i18n
