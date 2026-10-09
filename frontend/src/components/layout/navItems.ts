/**
 * Navigation as data — the ONE definition of the app's menus. The desktop
 * header, the mobile bottom tab bar, the mobile "more" menu, the desktop
 * account dropdown, the "Yo" account hub and the footer all render from these
 * lists, so they cannot drift apart again.
 *
 * Adding an entry is one line in `PRIMARY_NAV` (content) or `ACCOUNT_NAV`
 * (personal/management). City-scoped entries build their path through
 * `cityPath()` (useCityPath), so they follow the browsing context.
 */

export type NavIcon =
  | 'home'
  | 'explore'
  | 'routes'
  | 'learn'
  | 'contribute'
  | 'research'
  | 'me'
  | 'activity'
  | 'achievements'
  | 'profile'
  | 'myRoutes'
  | 'activeRoutes'
  | 'contributions'
  | 'notifications'
  | 'teach'
  | 'moderation'
  | 'ai'

/** Who is looking, and whether there is a city to scope content links to. */
export interface NavContext {
  isAuthenticated: boolean
  isCurator: boolean
  isTeacher: boolean
  /** Profile role 'researcher' (creates and runs studies). */
  isResearcher?: boolean
  /** Member of ≥1 study team in any role (/users/me `is_research_team_member`). */
  isResearchTeamMember?: boolean
  isStaff: boolean
  /** False on the gateway and on an unknown-city 404: no city to link into. */
  hasCity: boolean
}

export interface NavBuilders {
  /** City-prefixed path in the current browsing context (useCityPath). */
  cityPath: (path?: string) => string
}

export interface NavItem {
  id: string
  /** vue-i18n key. */
  labelKey: string
  icon: NavIcon
  to: (b: NavBuilders) => string
  /** Content under /:citySlug — hidden in the header when there is no city. */
  cityScoped?: boolean
  /** Shown in the mobile bottom tab bar (else: the mobile "more" menu). */
  tabBar?: boolean
  /** Rendered as the emphasised call to action (tab bar centre, header button). */
  action?: boolean
  /** Account-menu section; a divider separates sections. */
  group?: 'personal' | 'content' | 'manage'
  /** Route names that light this entry up (aria-current). */
  activeFor?: readonly string[]
  /** Non-tab entry: the tab that lights up for its routes on mobile. */
  tab?: string
  visible?: (ctx: NavContext) => boolean
}

const canModerate = (ctx: NavContext) => ctx.isAuthenticated && (ctx.isCurator || ctx.isStaff)
const canTeach = (ctx: NavContext) => ctx.isAuthenticated && (ctx.isTeacher || ctx.isCurator || ctx.isStaff)

/** Primary (content) navigation, in display order. */
export const PRIMARY_NAV: readonly NavItem[] = [
  { id: 'home', labelKey: 'nav.home', icon: 'home', to: (b) => b.cityPath(''), cityScoped: true, tab: 'explore', activeFor: ['city-home'] },
  { id: 'explore', labelKey: 'nav.explore', icon: 'explore', to: (b) => b.cityPath('/explore'), cityScoped: true, tabBar: true, activeFor: ['explore', 'heritage-detail'] },
  { id: 'routes', labelKey: 'nav.routes', icon: 'routes', to: (b) => b.cityPath('/routes'), cityScoped: true, tab: 'explore', activeFor: ['routes', 'route-detail', 'route-create', 'route-edit'] },
  { id: 'learn', labelKey: 'nav.learn', icon: 'learn', to: (b) => b.cityPath('/learn'), cityScoped: true, tabBar: true, activeFor: ['learn', 'lesson-plan-detail', 'lesson-plan-class', 'education-detail'] },
  { id: 'contribute', labelKey: 'nav.contribute', icon: 'contribute', to: (b) => b.cityPath('/contribute'), cityScoped: true, tabBar: true, action: true, activeFor: ['contribute'] },
  // Participant side of research (studies I take part in, open campaigns);
  // the study team's area is the 'research-team' account entry.
  { id: 'research', labelKey: 'nav.research', icon: 'research', to: () => '/estudios', tabBar: true, activeFor: ['my-studies', 'study-join', 'research-questionnaire', 'research-campaign-capture'] },
  // V3 Fase 3: the city's research questions and data stories (lives under
  // the Investigar tab on phones).
  { id: 'inquiry', labelKey: 'inquiry.nav.questions', icon: 'research', to: (b) => b.cityPath('/preguntas'), cityScoped: true, tab: 'research', activeFor: ['inquiry-questions', 'inquiry-question', 'inquiry-story', 'inquiry-story-new', 'inquiry-story-edit'] },
]

/** The tab bar's last slot: the account hub ("Yo"). */
export const ME_NAV: NavItem = {
  id: 'me',
  labelKey: 'nav.me',
  icon: 'me',
  to: () => '/dashboard',
  // Plus every ACCOUNT_NAV entry's routes (merged in tabBarItems).
  activeFor: ['login', 'register'],
}

/** Personal + management links (desktop account menu, "Yo" hub). */
export const ACCOUNT_NAV: readonly NavItem[] = [
  { id: 'activity', labelKey: 'account.tabs.activity', icon: 'activity', to: () => '/dashboard', group: 'personal', activeFor: ['dashboard'] },
  { id: 'achievements', labelKey: 'account.tabs.achievements', icon: 'achievements', to: () => '/dashboard/achievements', group: 'personal', activeFor: ['my-progress'] },
  { id: 'profile', labelKey: 'account.tabs.profile', icon: 'profile', to: () => '/dashboard/profile', group: 'personal', activeFor: ['profile'] },
  { id: 'my-routes', labelKey: 'nav.myRoutes', icon: 'myRoutes', to: (b) => b.cityPath('/routes/my'), group: 'content', activeFor: ['my-routes'] },
  { id: 'active-routes', labelKey: 'nav.activeRoutes', icon: 'activeRoutes', to: (b) => b.cityPath('/routes/active'), group: 'content', activeFor: ['active-routes'] },
  { id: 'my-contributions', labelKey: 'nav.myContributions', icon: 'contributions', to: () => '/my-contributions', group: 'content', activeFor: ['my-contributions', 'my-contribution-detail', 'my-contribution-edit'] },
  { id: 'my-assignments', labelKey: 'nav.myAssignments', icon: 'learn', to: () => '/mis-tareas', group: 'content', activeFor: ['my-assignments', 'group-join'] },
  { id: 'notifications', labelKey: 'nav.notifications', icon: 'notifications', to: () => '/notifications', group: 'content', activeFor: ['notifications'] },
  { id: 'teach', labelKey: 'nav.teach', icon: 'teach', to: () => '/teach', group: 'manage', visible: canTeach, activeFor: ['teach', 'lesson-plans', 'lesson-plan-new', 'lesson-plan-edit'] },
  { id: 'moderation', labelKey: 'nav.moderation', icon: 'moderation', to: () => '/moderation', group: 'manage', visible: canModerate, activeFor: ['moderation', 'moderation-queue', 'moderation-review', 'moderation-resources', 'moderation-resource-edit', 'moderation-ai-suggestions'] },
  { id: 'research-team', labelKey: 'nav.researchTeam', icon: 'research', to: () => '/investigar', group: 'manage', visible: (ctx) => ctx.isAuthenticated && (!!ctx.isResearcher || ctx.isStaff || !!ctx.isResearchTeamMember), activeFor: ['research-home', 'research-study'] },
  { id: 'ai-usage', labelKey: 'nav.aiUsage', icon: 'ai', to: () => '/admin/ai-usage', group: 'manage', visible: canModerate, activeFor: ['admin-ai-usage'] },
]

/** A nav item resolved for the current user/context: a concrete `to`. */
export interface ResolvedNavItem extends Omit<NavItem, 'to' | 'visible'> {
  to: string
}

/**
 * Filter by visibility and build paths. `cityScoped` entries need a city
 * context unless `ignoreCity` (the tab bar: cityPath falls back to the chosen
 * city, so its tabs stay useful on the gateway).
 */
export function resolveNav(
  items: readonly NavItem[],
  ctx: NavContext,
  builders: NavBuilders,
  { ignoreCity = false }: { ignoreCity?: boolean } = {}
): ResolvedNavItem[] {
  return items
    .filter((item) => (ignoreCity || !item.cityScoped || ctx.hasCity) && (!item.visible || item.visible(ctx)))
    .map(({ to, visible: _visible, ...rest }) => ({ ...rest, to: to(builders) }))
}

/**
 * Entries of the mobile bottom tab bar, in order (content tabs + "Yo"). Each
 * tab also lights up for the routes of the entries folded into it: `tab`
 * children (Inicio/Rutas → Explorar) and, for "Yo", every account entry.
 */
export function tabBarItems(ctx: NavContext, builders: NavBuilders): ResolvedNavItem[] {
  const accountRoutes = ACCOUNT_NAV.flatMap((i) => i.activeFor ?? [])
  const tabs = [...PRIMARY_NAV.filter((i) => i.tabBar), ME_NAV].map((tab) => ({
    ...tab,
    activeFor: [
      ...(tab.activeFor ?? []),
      ...PRIMARY_NAV.filter((i) => i.tab === tab.id).flatMap((i) => i.activeFor ?? []),
      ...(tab.id === ME_NAV.id ? accountRoutes : []),
    ],
  }))
  return resolveNav(tabs, ctx, builders, { ignoreCity: true })
}

/** Primary entries that do not fit the tab bar (mobile "more" menu). */
export function overflowItems(ctx: NavContext, builders: NavBuilders): ResolvedNavItem[] {
  return resolveNav(PRIMARY_NAV.filter((i) => !i.tabBar), ctx, builders)
}

/** Is this entry the current section? Drives aria-current on every surface. */
export function isNavActive(item: Pick<NavItem, 'activeFor'>, routeName: unknown): boolean {
  return typeof routeName === 'string' && !!item.activeFor?.includes(routeName)
}
