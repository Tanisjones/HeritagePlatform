import { defineStore } from 'pinia';
import { ref, computed } from 'vue';
import { authService } from '@/services/api';
import { clearAllCaches, clearApiCache } from '@/utils/swCache';
import { clearDesignerConversations } from '@/utils/designerStorage';
import { clearAskConversations } from '@/utils/askStorage';
import { clearWalkProgress } from '@/utils/walkStorage';

/**
 * Auth Store
 * Manages user authentication state, tokens, and role-based permissions.
 * Persists state to localStorage to survive page reloads.
 */
export const useAuthStore = defineStore('auth', () => {
    const token = ref<string | null>(localStorage.getItem('token'));
    const user = ref<any | null>(JSON.parse(localStorage.getItem('user') || 'null'));

    const isAuthenticated = computed(() => !!token.value);
    const roleSlug = computed(() => user.value?.profile?.role?.slug as string | undefined);
    const rolePermissions = computed<Record<string, any>>(() => user.value?.profile?.role?.permissions || {});

    /** Per-city governance grants from /users/me (multi-city). */
    const cityRoles = computed<Array<{ city: { id: number; slug: string; name: string }; role: string }>>(
        () => user.value?.city_roles ?? []
    );

    // Curator = a CityRole grant in ANY city (or staff). Gates the curator nav;
    // the server enforces the per-city scope on every request. The legacy
    // profile.role 'curator' slug is kept as a fallback for stale cached users
    // (it degrades safely: the API rejects what the grant doesn't cover).
    const isCurator = computed(() =>
        isAuthenticated.value && (
            !!user.value?.is_staff ||
            cityRoles.value.some((assignment) => assignment.role === 'curator') ||
            roleSlug.value === 'curator'
        )
    );
    const isTeacher = computed(() => isAuthenticated.value && roleSlug.value === 'teacher');
    /**
     * The backend's "education author" (AI authoring, LOM, /teach): a teacher,
     * a curator of ANY city through a CityRole grant, or staff. Unlike
     * isCurator it ignores the legacy profile role slug 'curator', which the
     * API grants nothing for.
     */
    const isEducationAuthor = computed(() =>
        isAuthenticated.value && (
            !!user.value?.is_staff ||
            roleSlug.value === 'teacher' ||
            cityRoles.value.some((assignment) => assignment.role === 'curator')
        )
    );
    const isContributor = computed(() => isAuthenticated.value);
    /** Member of ≥1 research study in any role (from /users/me), whatever the
     * profile role — gates the team area (/investigar). */
    const isResearchTeamMember = computed(
        () => isAuthenticated.value && user.value?.is_research_team_member === true
    );

    function isCuratorOf(citySlug: string | null | undefined): boolean {
        if (!isAuthenticated.value) return false;
        if (user.value?.is_staff) return true;
        if (!citySlug) return false;
        return cityRoles.value.some(
            (assignment) => assignment.role === 'curator' && assignment.city?.slug === citySlug
        );
    }
    const displayName = computed(() => {
        const profileName = user.value?.profile?.display_name;
        if (typeof profileName === 'string' && profileName.trim()) return profileName.trim();

        const username = user.value?.username;
        if (typeof username === 'string' && username.trim()) return username.trim();

        const email = user.value?.email;
        if (typeof email === 'string' && email.trim()) return email.trim();

        return 'Account';
    });

    function hasPermission(permission: string): boolean {
        if (!isAuthenticated.value) return false;
        if (user.value?.is_staff) return true;
        return !!rolePermissions.value?.[permission];
    }

    const userKeyOf = (u: any): string | null => (u?.id !== undefined && u?.id !== null ? String(u.id) : null);

    function setAuth(newToken: string, newUser: any) {
        // Whoever signs in keeps their own AI-designer conversation (an expiry
        // followed by a re-login), never someone else's.
        clearDesignerConversations(userKeyOf(newUser));
        clearAskConversations(userKeyOf(newUser));
        clearWalkProgress(userKeyOf(newUser));
        signOutReason.value = null;
        token.value = newToken;
        user.value = newUser;
        localStorage.setItem('token', newToken);
        localStorage.setItem('user', JSON.stringify(newUser));
    }

    /** Why the last session ended — the learning tracker keeps its queue on
     * an expiry (same user signs back in) but drops it on an explicit logout. */
    const signOutReason = ref<'logout' | 'expired' | null>(null);

    function resetSession() {
        token.value = null;
        user.value = null;
        localStorage.removeItem('token');
        localStorage.removeItem('user');
    }

    // Explicit sign-out (possibly on a shared device): drop every
    // service-worker cache. SW responses are keyed by URL only (the JWT is not
    // part of the key), so a previous user's cached data could otherwise be
    // served to the next user.
    function logout() {
        signOutReason.value = 'logout';
        clearDesignerConversations();
        clearAskConversations();
        clearWalkProgress();
        resetSession();
        void clearAllCaches();
    }

    /**
     * The API answered 401 to an authenticated request: the access token
     * expired (15 min) or was revoked. Forget the session in the store too —
     * not only in localStorage — so the guards see a signed-out user (and
     * /login is reachable instead of bouncing to /dashboard). Only the API
     * response cache is purged: wiping map tiles / media / the app shell every
     * time a token expires would break offline use for no privacy gain.
     */
    function expireSession() {
        if (!token.value && !user.value) return;
        signOutReason.value = 'expired';
        // Keep only the expiring user's designer conversation: it comes back
        // when they sign in again.
        clearDesignerConversations(userKeyOf(user.value));
        clearAskConversations(userKeyOf(user.value));
        clearWalkProgress(userKeyOf(user.value));
        resetSession();
        void clearApiCache();
    }

    let refreshedOnce = false;
    async function loadUserIfNeeded() {
        if (!token.value || user.value) return;
        try {
            const response = await authService.me();
            user.value = response.data;
            localStorage.setItem('user', JSON.stringify(response.data));
            refreshedOnce = true; // just fetched: no need for refreshUserOnce()
        } catch {
            logout();
        }
    }

    /**
     * Re-read /users/me once per app start when a token exists. The cached
     * user in localStorage is otherwise never refreshed, so roles/flags granted
     * since the last sign-in (a new study membership, a city grant) would only
     * show after logging out and in again. Non-blocking and forgiving: a
     * network error keeps the cached user (offline start); a 401 is handled by
     * the API client's session-expiry hook.
     */
    async function refreshUserOnce() {
        if (refreshedOnce || !token.value) return;
        refreshedOnce = true;
        const sentToken = token.value;
        try {
            const response = await authService.me();
            // Ignore a late answer for a session that has since changed.
            if (token.value !== sentToken) return;
            user.value = response.data;
            localStorage.setItem('user', JSON.stringify(response.data));
        } catch {
            /* keep the cached user */
        }
    }

    return {
        token,
        user,
        signOutReason,
        isAuthenticated,
        cityRoles,
        isCurator,
        isCuratorOf,
        isTeacher,
        isEducationAuthor,
        isContributor,
        hasPermission,
        displayName,
        setAuth,
        logout,
        expireSession,
        loadUserIfNeeded,
        refreshUserOnce,
        isResearchTeamMember
    };
});
