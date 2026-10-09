import { describe, expect, it, vi, beforeEach } from 'vitest'
import es from '@/i18n/locales/es.json'
import en from '@/i18n/locales/en.json'
import ca from '@/i18n/locales/ca.json'
import { intlLocale, normalizeLocale, resolveInitialLocale } from '@/i18n/locale'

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
    expect(resolveInitialLocale({ stored: 'en', storedIsAuto: false, cityLanguage: 'ca', browserLanguages: ['es'] })).toEqual({ locale: 'en', source: 'user' })
  })

  it('2. else the city language (when the UI ships it)', () => {
    expect(resolveInitialLocale({ stored: null, cityLanguage: 'ca', browserLanguages: ['en-US'] })).toEqual({ locale: 'ca', source: 'auto' })
    // An automatic earlier pick does not block the city's language.
    expect(resolveInitialLocale({ stored: 'en', storedIsAuto: true, cityLanguage: 'ca' }).locale).toBe('ca')
    // A city language the UI lacks falls through to the browser.
    expect(resolveInitialLocale({ cityLanguage: 'qu', browserLanguages: ['en'] }).locale).toBe('en')
  })

  it('3. else the first supported browser language', () => {
    expect(resolveInitialLocale({ browserLanguages: ['fr-FR', 'ca-ES', 'en'] })).toEqual({ locale: 'ca', source: 'auto' })
  })

  it('4. else Spanish', () => {
    expect(resolveInitialLocale({ browserLanguages: ['fr', 'de'] })).toEqual({ locale: 'es', source: 'auto' })
    expect(resolveInitialLocale({})).toEqual({ locale: 'es', source: 'auto' })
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
  beforeEach(() => {
    backing.clear()
    vi.stubGlobal('localStorage', {
      getItem: (k: string) => backing.get(k) ?? null,
      setItem: (k: string, v: string) => void backing.set(k, String(v)),
      removeItem: (k: string) => void backing.delete(k),
      clear: () => backing.clear(),
    })
    vi.resetModules()
  })

  const flush = () => new Promise((r) => setTimeout(r, 0))

  it('adopts the city language while the user has not chosen one, and persists it as automatic', async () => {
    const mod = await import('@/i18n')
    const locale = (mod.default.global as unknown as { locale: { value: string } }).locale
    await flush()
    expect(mod.isAutomaticLocale()).toBe(true)
    expect(mod.applyCityLanguage('ca')).toBe('ca')
    await flush()
    expect(locale.value).toBe('ca')
    expect(backing.get('hp_locale')).toBe('ca')
    expect(backing.get('hp_locale_auto')).toBe('1')
    expect(document.documentElement.lang).toBe('ca')
    // Unknown languages are ignored.
    expect(mod.applyCityLanguage('qu')).toBeNull()
  })

  it('never overrides an explicit choice (the language switcher)', async () => {
    const mod = await import('@/i18n')
    const locale = (mod.default.global as unknown as { locale: { value: string } }).locale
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
    const locale = (mod.default.global as unknown as { locale: { value: string } }).locale
    await flush()
    expect(mod.isAutomaticLocale()).toBe(true)
    mod.chooseLocale(locale.value)
    expect(mod.isAutomaticLocale()).toBe(false)
    expect(mod.applyCityLanguage(locale.value === 'ca' ? 'es' : 'ca')).toBeNull()
  })

  it('keeps a stored explicit choice across reloads (hp_locale persistence)', async () => {
    backing.set('hp_locale', 'ca')
    const mod = await import('@/i18n')
    const locale = (mod.default.global as unknown as { locale: { value: string } }).locale
    expect(locale.value).toBe('ca')
    expect(mod.isAutomaticLocale()).toBe(false)
    expect(mod.applyCityLanguage('es')).toBeNull()
  })
})
