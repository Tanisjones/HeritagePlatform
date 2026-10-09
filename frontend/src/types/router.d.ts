import 'vue-router'

/**
 * Type augmentation for route `meta`. Lets the navigation guard read
 * `record.meta.requiresAuth` etc. with full typing instead of the
 * `(record.meta as any)` casts that used to be in router/index.ts.
 */
declare module 'vue-router' {
  interface RouteMeta {
    /** Route requires an authenticated user. */
    requiresAuth?: boolean
    /** Route is only for guests (redirects authed users to the /dashboard account hub). */
    guestOnly?: boolean
    /** Route requires curator (or staff) privileges. */
    requiresCurator?: boolean
    /** Route requires teacher (or staff) privileges. */
    requiresTeacher?: boolean
    /** Hide the mobile bottom tab bar (full-screen / projector-style pages). */
    hideTabBar?: boolean
    /** City switch behaviour on /:citySlug pages (see router/index.ts). */
    cityScope?: 'generic' | 'entity'
    /** Write route: needs a concrete city, not the all-cities mode. */
    requiresConcreteCity?: boolean
    /** No app chrome (header, footer, tab bar): embeddable pages (/embed/…). */
    bare?: boolean
  }
}
