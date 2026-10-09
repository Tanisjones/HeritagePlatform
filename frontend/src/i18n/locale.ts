/**
 * UI-language resolution, kept free of Vue/i18n so it can be unit-tested.
 *
 * Order (first match wins):
 *  1. the user's explicit choice (hp_locale, unless flagged automatic);
 *  2. the active city's language (City.default_language), applied once the
 *     catalog has loaded — see applyCityLanguage in ./index.ts;
 *  3. the browser's preferred languages, among the shipped ones;
 *  4. Spanish.
 */
export const SUPPORTED_LOCALES = ['es', 'en', 'ca'] as const
export type SupportedLocale = (typeof SUPPORTED_LOCALES)[number]
export type LocaleSource = 'user' | 'auto'

/** Active UI locale, also sent as Accept-Language by the API client. */
export const LOCALE_STORAGE_KEY = 'hp_locale'
/** '1' when hp_locale was set automatically (browser/city), not by the user. */
export const LOCALE_AUTO_KEY = 'hp_locale_auto'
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

export interface LocaleInputs {
    stored?: string | null
    storedIsAuto?: boolean
    cityLanguage?: string | null
    browserLanguages?: readonly string[]
}

export function resolveInitialLocale(inputs: LocaleInputs): { locale: SupportedLocale; source: LocaleSource } {
    const stored = normalizeLocale(inputs.stored)
    if (stored && !inputs.storedIsAuto) return { locale: stored, source: 'user' }

    const city = normalizeLocale(inputs.cityLanguage)
    if (city) return { locale: city, source: 'auto' }

    for (const lang of inputs.browserLanguages ?? []) {
        const browser = normalizeLocale(lang)
        if (browser) return { locale: browser, source: 'auto' }
    }

    // A previous automatic pick still beats the hard default.
    if (stored) return { locale: stored, source: 'auto' }
    return { locale: DEFAULT_LOCALE, source: 'auto' }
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
