import type { Pinia } from 'pinia';
import type { Router } from 'vue-router';
import { setSessionExpiredHandler, type SessionExpiredInfo } from '@/services/api';
import { useAuthStore } from '@/stores/auth';

/**
 * Wire the API client's 401 hook to the auth store and the router.
 *
 * On an expired/revoked JWT the store forgets the session (so guards see a
 * signed-out user and /login is reachable) and the SW API cache is purged.
 * If the user is sitting on a page that requires auth, send them to /login
 * with ?redirect= back here — except when the failing request handles the
 * 401 itself (`skipAnonymousRetry` writes, e.g. the contribution flows, which
 * park the draft and show their own "session expired" screen with a login
 * link).
 */
export function handleSessionExpired(router: Router, pinia: Pinia, info: SessionExpiredInfo) {
  useAuthStore(pinia).expireSession();
  if (info.handledByCaller) return;
  const current = router.currentRoute.value;
  if (current.path === '/login') return;
  if (!current.matched.some((record) => record.meta.requiresAuth)) return;
  void router.replace({ path: '/login', query: { redirect: current.fullPath } });
}

export function installSessionExpiryHandler(router: Router, pinia: Pinia) {
  setSessionExpiredHandler((info) => handleSessionExpired(router, pinia, info));
}
