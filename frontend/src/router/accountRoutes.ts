import type { RouteLocation, RouteRecordRaw } from 'vue-router'

/**
 * "Yo" — the account hub. /dashboard, /progress and /profile used to be
 * three overlapping pages; they are now the tabs of one view. The tab routes
 * keep the names other code links to ('dashboard', 'my-progress', 'profile'),
 * and the old paths redirect to the matching tab (query and hash preserved),
 * so bookmarks and pushes keep working.
 *
 * `dashboard`, `profile` and `progress` are reserved city slugs on the
 * backend (RESERVED_CITY_SLUGS), which is why the hub lives under /dashboard
 * rather than a new top-level segment that a city could claim.
 */
const keep = (name: string) => (to: RouteLocation) => ({
  name,
  query: to.query,
  hash: to.hash,
})

export const accountRoutes: RouteRecordRaw[] = [
  {
    path: '/dashboard',
    component: () => import('../views/user/AccountHubView.vue'),
    meta: { requiresAuth: true },
    children: [
      {
        path: '',
        name: 'dashboard',
        component: () => import('../views/DashboardView.vue'),
      },
      {
        path: 'achievements',
        name: 'my-progress',
        component: () => import('../views/user/MyProgressView.vue'),
      },
      {
        path: 'profile',
        name: 'profile',
        component: () => import('../views/user/UserProfileView.vue'),
      },
    ],
  },
  // Legacy paths → the matching hub tab.
  { path: '/progress', redirect: keep('my-progress') },
  { path: '/profile', redirect: keep('profile') },
]
