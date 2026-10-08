import { watch } from 'vue'
import { createI18n } from 'vue-i18n'
import en from './locales/en.json'
import es from './locales/es.json'

const LOCALE_STORAGE_KEY = 'hp_locale'
const SUPPORTED_LOCALES = ['es', 'en'] as const
type SupportedLocale = (typeof SUPPORTED_LOCALES)[number]

const normalizeLocale = (rawLocale: string | null | undefined): SupportedLocale | null => {
    if (!rawLocale) return null

    const normalized = rawLocale.trim().toLowerCase().split('-')[0] ?? ''
    return (SUPPORTED_LOCALES as readonly string[]).includes(normalized) ? (normalized as SupportedLocale) : null
}

// localStorage can be absent (SSR, web workers, some test runtimes) — access it
// defensively so importing this module never throws.
const safeGetStoredLocale = (): string | null => {
    try {
        return typeof localStorage !== 'undefined' ? localStorage.getItem(LOCALE_STORAGE_KEY) : null
    } catch {
        return null
    }
}

const safeStoreLocale = (locale: string): void => {
    try {
        if (typeof localStorage !== 'undefined') localStorage.setItem(LOCALE_STORAGE_KEY, locale)
    } catch {
        /* storage unavailable — non-fatal */
    }
}

const getInitialLocale = (): SupportedLocale => {
    const stored = normalizeLocale(safeGetStoredLocale())
    if (stored) return stored

    const browserLocale = normalizeLocale(
        typeof navigator !== 'undefined'
            ? (navigator.languages && navigator.languages.length > 0 ? navigator.languages[0] : navigator.language)
            : null
    )
    if (browserLocale) return browserLocale

    return 'es'
}

const i18n = createI18n({
    locale: getInitialLocale(), // set locale
    fallbackLocale: 'en', // set fallback locale
    legacy: false, // use Composition API
    messages: {
        en,
        es
    }
})

// Keep the persisted locale and <html lang> (index.html ships a static
// default) in sync with the active locale — at startup and on every switch.
const applyLocale = (rawLocale: unknown): void => {
    const current = normalizeLocale(typeof rawLocale === 'string' ? rawLocale : null)
    if (!current) return
    safeStoreLocale(current)
    if (typeof document !== 'undefined') document.documentElement.lang = current
}

// vue-i18n v9+ exposes the locale as a Ref when legacy: false.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const localeRef = (i18n.global as any).locale
if (localeRef && typeof localeRef === 'object' && 'value' in localeRef) {
    watch(localeRef, applyLocale, { immediate: true })
}

export default i18n
