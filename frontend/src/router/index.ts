import { START_LOCATION, createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import GatewayView from '../views/GatewayView.vue'
import CityShellView from '../views/CityShellView.vue'
import { pinia } from '@/pinia'
import { useAuthStore } from '@/stores/auth'
import { useCityStore } from '@/stores/city'
import {
  ALL_SEGMENT,
  legacyPathsFrom,
  makeLegacyRedirects,
  segmentForSlug,
  swapCitySegment,
} from './cityContext'
import { scrollBehavior } from './scroll'
import { EMBED_ROUTE_NAME, isFramed } from '@/utils/framing'
import { accountRoutes } from './accountRoutes'
import {
  catalogSlugsWithin,
  isStandaloneDisplay,
  pwaLaunchRedirect,
  readChosenCity,
  wantsPwaLaunchRedirect,
} from './pwaLaunch'
// V3 Fase 1B learning routes (player, groups, assignments) — see learningRoutes.ts.
import { learningCityChildren, learningRoutes } from './learningRoutes'

/**
 * Public city content: everything here is scoped to the `/:citySlug` shell
 * ('all' = the cross-city mode). Kept as a named const because the legacy
 * unprefixed redirects are derived from it — add a route once, and its
 * old-bookmark redirect comes along automatically.
 *
 * meta.cityScope declares what a city switch should do here, so the header
 * never has to guess from the shape of the params:
 *   'generic' — the page exists in every city: keep the subpath.
 *   'entity'  — the :id belongs to one city: go to the new city's home.
 * meta.requiresConcreteCity marks the write routes: the 'all' mode sends no
 * X-City, so the API would file the record under the platform default city.
 */
const cityChildren: RouteRecordRaw[] = [
  {
    path: '',
    name: 'city-home',
    component: () => import('../views/HomeView.vue'),
    meta: { cityScope: 'generic' },
    // The landing is city-specific (hero, map framing, {city} copy); the
    // all-cities mode has no landing of its own.
    beforeEnter: (to) =>
      to.params.citySlug === ALL_SEGMENT
        ? { path: `/${ALL_SEGMENT}/explore`, replace: true }
        : true,
  },
  {
    path: 'explore',
    name: 'explore',
    component: () => import('../views/ExploreView.vue'),
    meta: { cityScope: 'generic' },
  },
  {
    path: 'routes',
    name: 'routes',
    component: () => import('../views/routes/RouteListView.vue'),
    meta: { cityScope: 'generic' },
  },
  {
    path: 'routes/new',
    name: 'route-create',
    component: () => import('../views/routes/RouteCreateView.vue'),
    meta: { requiresAuth: true, cityScope: 'generic', requiresConcreteCity: true },
  },
  {
    path: 'routes/my',
    name: 'my-routes',
    component: () => import('../views/routes/MyRoutesView.vue'),
    meta: { requiresAuth: true, cityScope: 'generic' },
  },
  {
    path: 'routes/active',
    name: 'active-routes',
    component: () => import('../views/routes/ActiveRoutesView.vue'),
    meta: { requiresAuth: true, cityScope: 'generic' },
  },
  {
    path: 'routes/:id/edit',
    name: 'route-edit',
    component: () => import('../views/routes/RouteEditView.vue'),
    meta: { requiresAuth: true, cityScope: 'entity', requiresConcreteCity: true },
  },
  {
    path: 'routes/:id',
    name: 'route-detail',
    component: () => import('../views/routes/RouteDetailView.vue'),
    meta: { cityScope: 'entity' },
  },
  {
    path: 'contribute',
    name: 'contribute',
    component: () => import('../views/ContributeView.vue'),
    meta: { requiresAuth: true, cityScope: 'generic', requiresConcreteCity: true },
  },
  {
    path: 'heritage/:id',
    name: 'heritage-detail',
    component: () => import('../views/heritage/HeritageDetailView.vue'),
    meta: { cityScope: 'entity' },
  },
  // ── V3 Fase 3: "Pregúntale al patrimonio" + walk mode (city-scoped) ──
  {
    // The guide grounds on ONE city's published items: no /all mode.
    path: 'preguntale',
    name: 'ask-heritage',
    component: () => import('../views/ask/AskHeritageView.vue'),
    meta: { cityScope: 'generic', requiresConcreteCity: true },
  },
  {
    // Full-screen "Modo paseo" for walking a route on a phone.
    path: 'routes/:id/paseo',
    name: 'route-walk',
    component: () => import('../views/routes/RouteWalkView.vue'),
    meta: { cityScope: 'entity', hideTabBar: true },
  },
  // ── /V3 Fase 3 ──
  {
    // The old standalone resource list was an orphan; Aprender is the
    // catalog now. Kept as a redirect (old links, and the legacy unprefixed
    // /education derived from this list) — the :id detail below stays live.
    path: 'education',
    name: 'education',
    redirect: (to) => ({ name: 'learn', params: to.params, query: to.query, hash: to.hash }),
  },
  {
    path: 'education/:id',
    name: 'education-detail',
    component: () => import('../views/education/EducationalResourceDetailView.vue'),
    meta: { cityScope: 'entity' },
  },
  {
    path: 'learn',
    name: 'learn',
    component: () => import('../views/education/LearnView.vue'),
    meta: { cityScope: 'generic' },
  },
  {
    // Public lesson sheet (published + public); no auth — visibility enforced server-side.
    path: 'learn/plans/:id',
    name: 'lesson-plan-detail',
    component: () => import('../views/education/LessonPlanDetailView.vue'),
    meta: { cityScope: 'entity' },
  },
  {
    // A.4: projector/print-friendly classroom mode of the same lesson sheet.
    path: 'learn/plans/:id/class',
    name: 'lesson-plan-class',
    component: () => import('../views/education/LessonPlanClassView.vue'),
    // Projector mode: no bottom tab bar over the sheet.
    meta: { cityScope: 'entity', hideTabBar: true },
  },
  // ── Research (V3 Fase 1A) — city-scoped ────────────────────────────────
  {
    // Field capture for an observation campaign. Not requiresConcreteCity:
    // the evidence is filed under the campaign's own city server-side.
    path: 'campaigns/:id',
    name: 'research-campaign-capture',
    component: () => import('../views/research/CampaignCaptureView.vue'),
    meta: { requiresAuth: true, cityScope: 'entity' },
  },
  // ── /Research ──────────────────────────────────────────────────────────
  // ── V3 Fase 1B learning (city-scoped) ──
  ...learningCityChildren,
  // ── V3 Fase 3 inquiry ("Investigar": questions, data stories) — city-scoped ──
  {
    path: 'preguntas',
    name: 'inquiry-questions',
    component: () => import('../views/inquiry/QuestionListView.vue'),
    meta: { cityScope: 'generic' },
  },
  {
    path: 'preguntas/:id',
    name: 'inquiry-question',
    component: () => import('../views/inquiry/QuestionDetailView.vue'),
    meta: { cityScope: 'entity' },
  },
  {
    path: 'historias/nueva',
    name: 'inquiry-story-new',
    component: () => import('../views/inquiry/StoryEditView.vue'),
    meta: { requiresAuth: true, cityScope: 'generic', requiresConcreteCity: true },
  },
  {
    path: 'historias/:id/editar',
    name: 'inquiry-story-edit',
    component: () => import('../views/inquiry/StoryEditView.vue'),
    meta: { requiresAuth: true, cityScope: 'entity', requiresConcreteCity: true },
  },
  {
    path: 'historias/:id',
    name: 'inquiry-story',
    component: () => import('../views/inquiry/StoryReaderView.vue'),
    meta: { cityScope: 'entity' },
  },
  // ── /V3 Fase 3 inquiry ──
]

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  scrollBehavior,
  routes: [
    {
      path: '/',
      name: 'gateway',
      component: GatewayView,
      // Installed PWA: open in the last chosen city instead of the gateway.
      // Only into a city the loaded catalogue knows (a stale hp_city would
      // 404); a slow catalogue falls back to the gateway after a short wait.
      beforeEnter: async (to, from) => {
        const launch = {
          isFirstNavigation: from === START_LOCATION,
          standalone: isStandaloneDisplay(),
          chosenSlug: readChosenCity(),
        }
        if (!wantsPwaLaunchRedirect(launch)) return true
        const cityStore = useCityStore(pinia)
        const knownSlugs = await catalogSlugsWithin(
          () => cityStore.load(),
          () => cityStore.cities.map((c) => c.slug),
        )
        const target = pwaLaunchRedirect({ ...launch, knownSlugs })
        return target ? { path: target, query: to.query, replace: true } : true
      },
    },
    // ── V3 Fase 3 inquiry: embeddable visualization (iframe) — outside the
    // city shell and without the app chrome (meta.bare, see App.vue). ──
    {
      // A visualization UUID only (same pattern nginx lets other sites frame).
      path: '/embed/viz/:id([0-9a-fA-F-]{36})',
      name: EMBED_ROUTE_NAME,
      component: () => import('../views/inquiry/VizEmbedView.vue'),
      meta: { bare: true, hideTabBar: true },
    },
    // ── /V3 Fase 3 inquiry ──
    {
      // The city shell: validates the slug and syncs it into the store before
      // children render. Its children (and the legacy redirects derived from
      // them) live in `cityChildren` above.
      path: '/:citySlug',
      component: CityShellView,
      children: cityChildren,
    },
    // Legacy unprefixed content URLs → the persisted city context (old
    // bookmarks and any stray hardcoded pushes keep working).
    ...makeLegacyRedirects(legacyPathsFrom(cityChildren)),
    // ── V3 Fase 4: legal pages (top-level; the backend reserves these slugs) ──
    {
      path: '/privacidad',
      name: 'privacy',
      component: () => import('../views/legal/PrivacyPolicyView.vue'),
    },
    {
      path: '/accesibilidad',
      name: 'accessibility',
      component: () => import('../views/legal/AccessibilityView.vue'),
    },
    {
      path: '/licencias',
      name: 'licenses',
      component: () => import('../views/legal/LicensesView.vue'),
    },
    // ── /V3 Fase 4 legal ──
    {
      path: '/login',
      name: 'login',
      component: () => import('../views/LoginView.vue'),
      meta: { guestOnly: true },
    },
    {
      path: '/register',
      name: 'register',
      component: () => import('../views/RegisterView.vue'),
      meta: { guestOnly: true },
    },
    // "Yo" account hub (/dashboard + tabs) and the /progress, /profile redirects.
    ...accountRoutes,
    {
      path: '/my-contributions',
      name: 'my-contributions',
      component: () => import('../views/contributor/MyContributionsView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/my-contributions/:id',
      name: 'my-contribution-detail',
      component: () => import('../views/contributor/ContributionDetailView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/my-contributions/:id/edit',
      name: 'my-contribution-edit',
      component: () => import('../views/contributor/ContributionEditView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/notifications',
      name: 'notifications',
      component: () => import('../views/NotificationsView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/moderation',
      name: 'moderation',
      component: () => import('../views/curator/CuratorDashboardView.vue'),
      meta: { requiresAuth: true, requiresCurator: true },
    },
    {
      path: '/moderation/queue',
      name: 'moderation-queue',
      component: () => import('../views/curator/CuratorQueueView.vue'),
      meta: { requiresAuth: true, requiresCurator: true },
    },
    {
      path: '/moderation/resources',
      name: 'moderation-resources',
      component: () => import('../views/moderation/ResourceListView.vue'),
      meta: { requiresAuth: true, requiresCurator: true },
    },
    {
      path: '/moderation/resources/:id/edit',
      name: 'moderation-resource-edit',
      component: () => import('../views/moderation/ResourceEditView.vue'),
      meta: { requiresAuth: true, requiresCurator: true },
    },
    {
      path: '/moderation/ai-suggestions',
      name: 'moderation-ai-suggestions',
      component: () => import('../views/moderation/AISuggestionsView.vue'),
      meta: { requiresAuth: true, requiresCurator: true },
    },
    {
      path: '/moderation/queue/:id',
      name: 'moderation-review',
      component: () => import('../views/curator/ContributionReviewView.vue'),
      meta: { requiresAuth: true, requiresCurator: true },
    },
    {
      path: '/admin/ai-usage',
      name: 'admin-ai-usage',
      component: () => import('../views/admin/AiUsageDashboardView.vue'),
      meta: { requiresAuth: true, requiresCurator: true },
    },
    {
      path: '/teach',
      name: 'teach',
      component: () => import('../views/education/TeacherResourcesView.vue'),
      meta: { requiresAuth: true, requiresTeacher: true },
    },
    {
      // V3 Fase 2: AI unit designer (streaming chat → draft plan).
      path: '/teach/disenar',
      name: 'unit-designer',
      component: () => import('../views/education/UnitDesignerView.vue'),
      meta: { requiresAuth: true, requiresTeacher: true },
    },
    {
      path: '/teach/plans',
      name: 'lesson-plans',
      component: () => import('../views/education/LessonPlanListView.vue'),
      meta: { requiresAuth: true, requiresTeacher: true },
    },
    {
      path: '/teach/plans/new',
      name: 'lesson-plan-new',
      component: () => import('../views/education/LessonPlanEditView.vue'),
      meta: { requiresAuth: true, requiresTeacher: true },
    },
    {
      path: '/teach/plans/:id/edit',
      name: 'lesson-plan-edit',
      component: () => import('../views/education/LessonPlanEditView.vue'),
      meta: { requiresAuth: true, requiresTeacher: true },
    },
    // ── Research (V3 Fase 1A) — unprefixed participant + team pages ──────
    {
      path: '/estudios',
      name: 'my-studies',
      component: () => import('../views/research/MyStudiesView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/estudios/cuestionarios/:id',
      name: 'research-questionnaire',
      component: () => import('../views/research/QuestionnaireView.vue'),
      meta: { requiresAuth: true },
    },
    {
      // Study landing + consent. Not requiresAuth: the page itself invites a
      // signed-out visitor to log in and come back here.
      path: '/estudios/:code',
      alias: '/join/:code',
      name: 'study-join',
      component: () => import('../views/research/StudyJoinView.vue'),
    },
    {
      path: '/investigar',
      name: 'research-home',
      component: () => import('../views/research/ResearchHomeView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/investigar/estudios/:id',
      name: 'research-study',
      component: () => import('../views/research/StudyManageView.vue'),
      meta: { requiresAuth: true },
    },
    // ── /Research ──────────────────────────────────────────────────────────
    // ── V3 Fase 1B learning (unprefixed: /grupos/unirse, /mis-tareas, /teach/grupos, /teach/tareas/:id/resultados) ──
    ...learningRoutes,
    {
      path: '/:pathMatch(.*)*',
      name: 'not-found',
      component: () => import('../views/NotFoundView.vue'),
    },
  ],
})

router.beforeEach(async (to, from) => {
  // Inside a frame only the viz embed is a page (utils/framing.ts). The first
  // navigation still resolves — App.vue renders just an "open the platform"
  // link for it — but nothing may navigate elsewhere while framed.
  if (isFramed() && to.name !== EMBED_ROUTE_NAME) return from === START_LOCATION
  // Embeds (meta.bare) make no app-level calls: no /users/me, no redirects.
  if (to.matched.some((record) => record.meta.bare)) return true

  const authStore = useAuthStore(pinia)

  // ?city=<slug> deep-link: re-target the URL under that city and strip the
  // param. The slug is deliberately NOT persisted here — CityShellView
  // validates it against the catalog first, so a typo'd or hand-edited
  // ?city= can no longer poison the stored context (which would make every
  // later request unscoped and every write land in the default city).
  if (typeof to.query.city === 'string' && to.query.city) {
    const query = { ...to.query }
    delete query.city
    const segment = segmentForSlug(to.query.city)
    const current = to.params.citySlug
    if (typeof current === 'string' && current) {
      if (current !== segment) {
        return { path: swapCitySegment(to.path, segment), query, hash: to.hash, replace: true }
      }
    } else if (to.path === '/') {
      // Old-style `/?city=x` deep links land on that city's home, not the gateway.
      return { path: `/${segment}`, query, hash: to.hash, replace: true }
    }
    return { path: to.path, query, hash: to.hash, replace: true }
  }

  const hasToken = !!authStore.token
  if (hasToken && !authStore.user) {
    await authStore.loadUserIfNeeded()
  }

  const isAuthed = authStore.isAuthenticated
  const requiresAuth = to.matched.some((record) => record.meta.requiresAuth)
  const guestOnly = to.matched.some((record) => record.meta.guestOnly)
  const requiresCurator = to.matched.some((record) => record.meta.requiresCurator)
  const requiresTeacher = to.matched.some((record) => record.meta.requiresTeacher)

  if (guestOnly && isAuthed) return { path: '/dashboard' }

  if (requiresAuth && !isAuthed) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }

  if (requiresCurator) {
    const isAllowed = authStore.isCurator || !!authStore.user?.is_staff
    if (!isAllowed) return { path: '/dashboard' }
  }

  if (requiresTeacher) {
    // Same population the server calls an education author: teachers, curators
    // of any city, staff.
    // (CityRole grants — never the legacy profile role slug 'curator').
    const isAllowed = authStore.isEducationAuthor
    if (!isAllowed) return { path: '/dashboard' }
  }

  // Writes need a concrete city. In all-cities mode no X-City is sent, so the
  // API would silently file the record under City.get_default() — send the
  // user to the gateway to pick a city instead of guessing one for them.
  if (
    to.params.citySlug === ALL_SEGMENT &&
    to.matched.some((record) => record.meta.requiresConcreteCity)
  ) {
    return { path: '/', replace: true }
  }

  return true
})

export default router
