import { describe, expect, it, vi, beforeEach } from 'vitest'
import es from '@/i18n/locales/es.json'
import en from '@/i18n/locales/en.json'
import ca from '@/i18n/locales/ca.json'
import { cachedCityLanguage, intlLocale, normalizeLocale, resolveInitialLocale } from '@/i18n/locale'

type Tree = { [k: string]: string | string[] | Tree }

/** "a.b.c" → leaf (strings, or arrays of strings for list messages). */
function flatten(tree: Tree, prefix = ''): Map<string, string | string[]> {
  const out = new Map<string, string | string[]>()
  for (const [k, v] of Object.entries(tree)) {
    const key = prefix ? `${prefix}.${k}` : k
    if (typeof v === 'string' || Array.isArray(v)) out.set(key, v)
    else for (const [kk, vv] of flatten(v, key)) out.set(kk, vv)
  }
  return out
}

const placeholders = (s: string) => [...s.matchAll(/\{\s*([\w.]+)\s*\}/g)].map((m) => m[1]).sort()
const pluralParts = (s: string) => s.split(' | ').length
const linked = (s: string) => [...s.matchAll(/@:[\w.]+/g)].map((m) => m[0]).sort()

describe('Catalan locale (F9)', () => {
  const esFlat = flatten(es as Tree)
  const caFlat = flatten(ca as Tree)

  it('has exactly the same keys as Spanish', () => {
    const missing = [...esFlat.keys()].filter((k) => !caFlat.has(k))
    const extra = [...caFlat.keys()].filter((k) => !esFlat.has(k))
    expect(missing).toEqual([])
    expect(extra).toEqual([])
  })

  it('keeps placeholders, plural forms and linked messages intact', () => {
    const problems: string[] = []
    for (const [key, source] of esFlat) {
      const target = caFlat.get(key)
      if (target === undefined) continue
      const pairs: [string, string][] = Array.isArray(source)
        ? source.map((s, i) => [s, (target as string[])[i] ?? ''])
        : [[source, target as string]]
      if (Array.isArray(source) && (!Array.isArray(target) || target.length !== source.length)) problems.push(`${key}: list length`)
      for (const [s, t] of pairs) {
        if (!t.trim()) problems.push(`${key}: empty`)
        if (placeholders(s).join() !== placeholders(t).join()) problems.push(`${key}: placeholders ${placeholders(s)} ≠ ${placeholders(t)}`)
        if (pluralParts(s) !== pluralParts(t)) problems.push(`${key}: plural forms`)
        if (linked(s).join() !== linked(t).join()) problems.push(`${key}: linked messages`)
      }
    }
    expect(problems).toEqual([])
  })

  it('English still covers the Spanish keys too', () => {
    const enFlat = flatten(en as Tree)
    expect([...esFlat.keys()].filter((k) => !enFlat.has(k))).toEqual([])
  })
})

describe('UI language resolution', () => {
  it('normalizes regional tags to the shipped locales', () => {
    expect(normalizeLocale('ca-ES')).toBe('ca')
    expect(normalizeLocale('ca_ES-valencia')).toBe('ca')
    expect(normalizeLocale('EN-gb')).toBe('en')
    expect(normalizeLocale('fr')).toBeNull()
    expect(normalizeLocale(null)).toBeNull()
  })

  it('1. an explicit choice wins over everything', () => {
    expect(resolveInitialLocale({ stored: 'en', storedIsAuto: false, cityLanguage: 'ca', browserLanguages: ['es'] })).toMatchObject({ locale: 'en', source: 'user' })
  })

  it('2. else the first supported browser language — even over the city language', () => {
    expect(resolveInitialLocale({ browserLanguages: ['fr-FR', 'ca-ES', 'en'] })).toMatchObject({ locale: 'ca', source: 'auto', origin: 'browser' })
    // An English browser on a Spanish-speaking city stays English (the bug:
    // the city language flipped it, refetching the catalog mid-load).
    expect(resolveInitialLocale({ stored: null, cityLanguage: 'es', browserLanguages: ['en-US', 'en'] })).toMatchObject({ locale: 'en', origin: 'browser' })
    expect(resolveInitialLocale({ stored: 'es', storedIsAuto: true, cityLanguage: 'es', browserLanguages: ['en-US'] }).locale).toBe('en')
  })

  it('3. else the city language (when the UI ships it), only when no browser language matches', () => {
    expect(resolveInitialLocale({ stored: null, cityLanguage: 'ca', browserLanguages: ['fr-FR'] })).toMatchObject({ locale: 'ca', source: 'auto', origin: 'city' })
    // An automatic earlier pick (previous session) does not block the city's language.
    expect(resolveInitialLocale({ stored: 'es', storedIsAuto: true, cityLanguage: 'ca' }).locale).toBe('ca')
    // …but within the same session the settled pick is kept (no flip).
    expect(resolveInitialLocale({ stored: 'es', storedIsAuto: true, sessionResolved: true, cityLanguage: 'ca' })).toMatchObject({ locale: 'es', origin: 'session' })
    // A city language the UI lacks falls through.
    expect(resolveInitialLocale({ cityLanguage: 'qu', browserLanguages: ['de'] }).locale).toBe('es')
  })

  it('4. else Spanish', () => {
    expect(resolveInitialLocale({ browserLanguages: ['fr', 'de'] })).toMatchObject({ locale: 'es', source: 'auto', origin: 'default' })
    expect(resolveInitialLocale({})).toMatchObject({ locale: 'es', source: 'auto' })
  })

  it('reads the cached city language for the URL (or chosen) city', () => {
    const map = JSON.stringify({ tarragona: 'ca', riobamba: 'es' })
    expect(cachedCityLanguage('/tarragona/explore', 'riobamba', map)).toBe('ca')
    expect(cachedCityLanguage('/dashboard', 'tarragona', map)).toBe('ca')
    expect(cachedCityLanguage('/', 'tarragona', map)).toBeNull()
    expect(cachedCityLanguage('/all/explore', 'tarragona', map)).toBeNull()
    expect(cachedCityLanguage('/tarragona', null, 'not json')).toBeNull()
  })

  it('formats dates and numbers with a regional tag per locale', () => {
    expect(intlLocale('ca')).toBe('ca-ES')
    expect(intlLocale('en')).toBe('en-GB')
    expect(intlLocale('es')).toBe('es-ES')
    expect(intlLocale(undefined)).toBe('es-ES')
    expect(new Intl.NumberFormat(intlLocale('ca')).format(1234.5)).toBe(new Intl.NumberFormat('ca-ES').format(1234.5))
  })
})

describe('applyCityLanguage (runtime)', () => {
  const backing = new Map<string, string>()
  const session = new Map<string, string>()
  const storage = (m: Map<string, string>) => ({
    getItem: (k: string) => m.get(k) ?? null,
    setItem: (k: string, v: string) => void m.set(k, String(v)),
    removeItem: (k: string) => void m.delete(k),
    clear: () => m.clear(),
  })
  const setBrowser = (langs: string[]) => {
    vi.spyOn(navigator, 'languages', 'get').mockReturnValue(langs)
    vi.spyOn(navigator, 'language', 'get').mockReturnValue(langs[0] ?? '')
  }
  beforeEach(() => {
    backing.clear()
    session.clear()
    vi.stubGlobal('localStorage', storage(backing))
    vi.stubGlobal('sessionStorage', storage(session))
    vi.restoreAllMocks()
    setBrowser(['fr-FR']) // no supported browser language unless a test says so
    vi.resetModules()
  })

  const flush = () => new Promise((r) => setTimeout(r, 0))
  const localeOf = (mod: { default: unknown }) =>
    ((mod.default as { global: unknown }).global as unknown as { locale: { value: string } }).locale

  it('adopts the city language when no browser language matches, and persists it as automatic', async () => {
    const mod = await import('@/i18n')
    const locale = localeOf(mod)
    await flush()
    expect(locale.value).toBe('es')
    expect(mod.isAutomaticLocale()).toBe(true)
    expect(mod.applyCityLanguage('qu')).toBeNull() // unknown languages are ignored
    expect(mod.applyCityLanguage('ca')).toBe('ca')
    await flush()
    expect(locale.value).toBe('ca')
    expect(backing.get('hp_locale')).toBe('ca')
    expect(backing.get('hp_locale_auto')).toBe('1')
    expect(document.documentElement.lang).toBe('ca')
    // Resolved once per session: another city does not flip it back.
    expect(mod.applyCityLanguage('es')).toBeNull()
    expect(locale.value).toBe('ca')
  })

  it('a supported browser language wins over the city language — no flip, no refetch', async () => {
    setBrowser(['en-US', 'en'])
    const mod = await import('@/i18n')
    const locale = localeOf(mod)
    await flush()
    expect(locale.value).toBe('en')
    // Accept-Language is correct from the very first request.
    expect(backing.get('hp_locale')).toBe('en')
    expect(mod.applyCityLanguage('es')).toBeNull()
    expect(locale.value).toBe('en')
  })

  it('uses the cached city language at startup so the first request is already right', async () => {
    backing.set('hp_city_languages', JSON.stringify({ tarragona: 'ca' }))
    window.history.replaceState(null, '', '/tarragona/explore')
    try {
      const mod = await import('@/i18n')
      await flush()
      expect(localeOf(mod).value).toBe('ca')
      expect(backing.get('hp_locale')).toBe('ca')
      expect(mod.applyCityLanguage('ca')).toBeNull()
    } finally {
      window.history.replaceState(null, '', '/')
    }
  })

  it('never overrides an explicit choice (the language switcher)', async () => {
    const mod = await import('@/i18n')
    const locale = localeOf(mod)
    await flush()
    const picked = locale.value === 'en' ? 'es' : 'en'
    locale.value = picked // what the header switcher does
    await flush()
    expect(backing.get('hp_locale')).toBe(picked)
    expect(backing.has('hp_locale_auto')).toBe(false)
    expect(mod.applyCityLanguage('ca')).toBeNull()
    expect(locale.value).toBe(picked)
  })

  it('choosing the language that is already active still counts as a choice', async () => {
    const mod = await import('@/i18n')
    const locale = localeOf(mod)
    await flush()
    expect(mod.isAutomaticLocale()).toBe(true)
    mod.chooseLocale(locale.value)
    expect(mod.isAutomaticLocale()).toBe(false)
    expect(mod.applyCityLanguage(locale.value === 'ca' ? 'es' : 'ca')).toBeNull()
  })

  it('keeps a stored explicit choice across reloads (hp_locale persistence)', async () => {
    backing.set('hp_locale', 'ca')
    const mod = await import('@/i18n')
    const locale = localeOf(mod)
    expect(locale.value).toBe('ca')
    expect(mod.isAutomaticLocale()).toBe(false)
    expect(mod.applyCityLanguage('es')).toBeNull()
  })
})
