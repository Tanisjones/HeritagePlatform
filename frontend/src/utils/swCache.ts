/**
 * Service-worker cache housekeeping shared by the auth and city stores.
 *
 * SW responses are keyed by URL only (the JWT is not part of the cache key),
 * so whatever an authenticated session pulled into a cache could be served to
 * the next person on a shared device. The SW never caches per-user endpoints
 * (see `isUserDataPath` in src/sw/service-worker.js), but public endpoints can
 * still vary per caller, hence the purges below. All best effort: never block
 * a logout / city switch on cache clearing.
 */

/** NetworkFirst cache of public `/api/v1/` GETs (src/sw/service-worker.js). */
export const API_CACHE_NAME = 'api-v1';

/** Drop the API response cache only (tiles, media and the app shell stay). */
export async function clearApiCache(): Promise<void> {
  if (typeof caches === 'undefined') return;
  try {
    await caches.delete(API_CACHE_NAME);
  } catch {
    /* best effort */
  }
}

/** Drop every SW cache (explicit logout on a possibly shared device). */
export async function clearAllCaches(): Promise<void> {
  if (typeof caches === 'undefined') return;
  try {
    const keys = await caches.keys();
    await Promise.all(keys.map((key) => caches.delete(key)));
  } catch {
    /* best effort */
  }
}
