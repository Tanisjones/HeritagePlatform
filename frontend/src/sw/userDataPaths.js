/**
 * API paths the service worker must NEVER cache (imported by
 * service-worker.js and by the unit tests).
 *
 * SW responses are keyed by URL only — the JWT is not part of the cache key —
 * so caching a per-user or private response would serve one user's data to
 * the next person on a shared device. The page also purges `api-v1` on logout
 * and on session expiry (src/utils/swCache.ts), but that is defence in depth:
 * these must simply never land in the cache.
 *
 * Only the public catalogue (heritage-items, routes, cities, categories,
 * types, parishes, lom, …) is cached. Keep this list in sync with any new
 * per-user or private endpoint.
 */
export const USER_DATA_PREFIXES = [
  '/api/v1/auth/',
  '/api/v1/users/',
  '/api/v1/notifications/',
  '/api/v1/my-contributions/',
  '/api/v1/contributions/',
  '/api/v1/moderation/',
  '/api/v1/route-progress/',
  '/api/v1/point-transactions/',
  '/api/v1/user-badges/',
  // V3 research + learning: participations, consents, evidence (signed media
  // URLs), groups, assignments, results, xAPI statements.
  '/api/v1/research/',
  '/api/v1/learning/',
  '/api/v1/xapi/',
  // Lesson plans and their activities include unpublished/private drafts.
  '/api/v1/lesson-plans/',
  '/api/v1/lesson-activities/',
  // Media metadata, including private uploads.
  '/api/v1/media/',
  // AI calls are per-user (quotas, drafts).
  '/api/v1/ai/',
]

/** @param {string} pathname */
export const isUserDataPath = (pathname) =>
  USER_DATA_PREFIXES.some((prefix) => pathname.startsWith(prefix))

/**
 * A signed (private, expiring) media URL — e.g. a research evidence photo.
 * Public media is served as plain `/media/<path>`; a query string on a media
 * path means a signature/expiry, so it must not be cached.
 * @param {URL} url
 */
export const isSignedMediaUrl = (url) =>
  (url.pathname === '/media' || url.pathname.startsWith('/media/')) && url.search.length > 1
