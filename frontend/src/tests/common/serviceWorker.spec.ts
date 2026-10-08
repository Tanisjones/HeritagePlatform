import { describe, expect, it } from 'vitest'
import swSource from '@/sw/service-worker.js?raw'
import { isSignedMediaUrl, isUserDataPath } from '@/sw/userDataPaths.js'

/**
 * The SW caches GET /api/v1/ responses keyed by URL only (the JWT is not part
 * of the key): every per-user/private endpoint must bypass the `api-v1` cache.
 */
describe('service worker — never cache per-user data', () => {
  const PRIVATE = [
    '/api/v1/research/participation/mine/',
    '/api/v1/research/evidence/?mine=1',
    '/api/v1/learning/assignments/mine/',
    '/api/v1/xapi/statements',
    '/api/v1/lesson-plans/3/',
    '/api/v1/lesson-activities/9/',
    '/api/v1/media/abc/',
    '/api/v1/users/me/',
    '/api/v1/my-contributions/',
    '/api/v1/notifications/',
    '/api/v1/contributions/',
    '/api/v1/moderation/queue/',
    '/api/v1/ai/status/',
  ]
  const PUBLIC = [
    '/api/v1/heritage-items/',
    '/api/v1/heritage-items/geojson/',
    '/api/v1/routes/5/',
    '/api/v1/cities/',
    '/api/v1/categories/all/',
    '/api/v1/types/',
    '/api/v1/parishes/',
    '/api/v1/lom/1/',
  ]

  it.each(PRIVATE)('%s is network-only', (url) => {
    expect(isUserDataPath(new URL(url, 'https://x.test').pathname)).toBe(true)
  })

  it.each(PUBLIC)('%s (public catalogue) stays cacheable', (url) => {
    expect(isUserDataPath(new URL(url, 'https://x.test').pathname)).toBe(false)
  })

  it('signed (expiring) media URLs bypass the image cache; public media does not', () => {
    expect(isSignedMediaUrl(new URL('https://x.test/media/evidence/a.jpg?sig=1&exp=2'))).toBe(true)
    expect(isSignedMediaUrl(new URL('https://x.test/media/heritage/a.jpg'))).toBe(false)
    expect(isSignedMediaUrl(new URL('https://x.test/mediana/a.jpg?x=1'))).toBe(false)
  })

  it('the legacy Workbox background-sync queue for contributions is gone', () => {
    const src = swSource
    expect(src).not.toMatch(/from 'workbox-background-sync'/)
    expect(src).not.toMatch(/new Queue\(/)
    expect(src).toMatch(/isUserDataPath/)
  })
})
