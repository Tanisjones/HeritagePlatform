import { describe, expect, it } from 'vitest'
import { cityBackgroundStyle, cityFallbackGradient } from '@/utils/cityTheme'

/**
 * Every city must be visually distinguishable on the gateway. Cities seeded
 * from data/cities/ carry a hero photo; those onboarded through the admin have
 * none, so the gradient fallback is what keeps their cards from being
 * identical.
 */
describe('cityBackgroundStyle', () => {
  it('uses the city hero image when it has one', () => {
    const style = cityBackgroundStyle({
      slug: 'riobamba',
      hero_image: 'https://example.test/media/cities/heroes/riobamba_hero.jpg',
    })
    expect(style.backgroundImage).toBe(
      "url('https://example.test/media/cities/heroes/riobamba_hero.jpg')",
    )
  })

  it('escapes quotes so a URL cannot break out of the css value', () => {
    const style = cityBackgroundStyle({ slug: 'x', hero_image: "a'.jpg" })
    expect(style.backgroundImage).toBe("url('a%27.jpg')")
    expect(style.backgroundImage).not.toContain("a'.jpg")
  })

  it('falls back to a gradient when the city has no hero image', () => {
    const style = cityBackgroundStyle({ slug: 'cuenca', hero_image: null })
    expect(style.backgroundImage).toContain('linear-gradient')
  })
})

describe('cityFallbackGradient', () => {
  it('gives different cities different gradients', () => {
    const cuenca = cityFallbackGradient({ slug: 'cuenca' })
    const quito = cityFallbackGradient({ slug: 'quito' })
    const loja = cityFallbackGradient({ slug: 'loja' })
    expect(new Set([cuenca, quito, loja]).size).toBe(3)
  })

  it('is deterministic — a city keeps its identity across reloads', () => {
    expect(cityFallbackGradient({ slug: 'cuenca' })).toBe(
      cityFallbackGradient({ slug: 'cuenca' }),
    )
  })

  it('derives from the brand color when the city has one', () => {
    const branded = cityFallbackGradient({ slug: 'cuenca', brand_color: '#1F6F8B' })
    expect(branded).toContain('rgb(')
    expect(branded).not.toContain('hsl(')
    // Brand color wins over the slug hash.
    expect(branded).not.toBe(cityFallbackGradient({ slug: 'cuenca' }))
  })

  it('stays in range for long slugs and handles a missing slug', () => {
    const long = cityFallbackGradient({ slug: 'a'.repeat(500) })
    const hues = [...long.matchAll(/hsl\((\d+(?:\.\d+)?)\s/g)].map((m) => Number(m[1]))
    expect(hues).toHaveLength(2)
    for (const hue of hues) {
      expect(hue).toBeGreaterThanOrEqual(0)
      expect(hue).toBeLessThan(360)
    }
    expect(cityFallbackGradient(null)).toContain('linear-gradient')
    expect(cityFallbackGradient(undefined)).toContain('linear-gradient')
  })
})
