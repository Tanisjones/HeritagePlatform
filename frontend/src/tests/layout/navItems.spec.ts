import { describe, expect, it } from 'vitest'
import {
  ACCOUNT_NAV,
  ME_NAV,
  PRIMARY_NAV,
  isNavActive,
  overflowItems,
  resolveNav,
  tabBarItems,
  type NavContext,
} from '@/components/layout/navItems'

const builders = { cityPath: (p = '') => `/riobamba${p}` }

const guest: NavContext = { isAuthenticated: false, isCurator: false, isTeacher: false, isStaff: false, hasCity: true }
const user: NavContext = { ...guest, isAuthenticated: true }
const teacher: NavContext = { ...user, isTeacher: true }
const curator: NavContext = { ...user, isCurator: true }
const staff: NavContext = { ...user, isStaff: true }

const ids = (items: { id: string }[]) => items.map((i) => i.id)

describe('navItems — primary nav', () => {
  it('lists the content sections with city-prefixed paths', () => {
    const nav = resolveNav(PRIMARY_NAV, guest, builders)
    expect(ids(nav)).toEqual(['home', 'explore', 'routes', 'learn', 'contribute', 'research', 'inquiry'])
    expect(nav.find((i) => i.id === 'inquiry')?.to).toBe('/riobamba/preguntas')
    expect(nav.find((i) => i.id === 'explore')?.to).toBe('/riobamba/explore')
    expect(nav.find((i) => i.id === 'home')?.to).toBe('/riobamba')
  })

  it('drops city-scoped links when there is no city context (gateway / 404)', () => {
    // Research is unprefixed, so it survives without a city.
    expect(ids(resolveNav(PRIMARY_NAV, { ...guest, hasCity: false }, builders))).toEqual(['research'])
  })

  it('has exactly one call-to-action entry (Aportar)', () => {
    expect(PRIMARY_NAV.filter((i) => i.action).map((i) => i.id)).toEqual(['contribute'])
  })

  it('uses unique ids across every list', () => {
    const all = [...PRIMARY_NAV, ME_NAV, ...ACCOUNT_NAV].map((i) => i.id)
    expect(new Set(all).size).toBe(all.length)
  })
})

describe('navItems — tab bar', () => {
  it('is Explorar · Aprender · Aportar · Investigar · Yo, in that order', () => {
    expect(ids(tabBarItems(guest, builders))).toEqual(['explore', 'learn', 'contribute', 'research', 'me'])
  })

  it('keeps its tabs on the gateway (cityPath falls back to the chosen city)', () => {
    const tabs = tabBarItems({ ...guest, hasCity: false }, builders)
    expect(ids(tabs)).toEqual(['explore', 'learn', 'contribute', 'research', 'me'])
    expect(tabs[0]?.to).toBe('/riobamba/explore')
  })

  it('"Yo" points at the account hub', () => {
    expect(tabBarItems(guest, builders).slice(-1)[0]?.to).toBe('/dashboard')
  })

  it('folds non-tab entries into their tab for the active state', () => {
    const tabs = tabBarItems(user, builders)
    const explore = tabs.find((i) => i.id === 'explore')!
    const me = tabs.find((i) => i.id === 'me')!
    // Inicio and Rutas live under Explorar on phones…
    expect(isNavActive(explore, 'city-home')).toBe(true)
    expect(isNavActive(explore, 'route-detail')).toBe(true)
    // …and every account/management page under Yo.
    for (const name of ['dashboard', 'my-progress', 'profile', 'my-contributions', 'notifications', 'moderation-queue', 'lesson-plans']) {
      expect(isNavActive(me, name)).toBe(true)
    }
    expect(isNavActive(me, 'explore')).toBe(false)
  })

  it('the overflow ("more") menu holds exactly the primary entries the bar lacks', () => {
    expect(ids(overflowItems(guest, builders))).toEqual(['home', 'routes', 'inquiry'])
  })
})

describe('navItems — account nav visibility', () => {
  const manage = (ctx: NavContext) =>
    resolveNav(ACCOUNT_NAV, ctx, builders).filter((i) => i.group === 'manage').map((i) => i.id)

  it('shows personal and content entries to any signed-in user', () => {
    const nav = ids(resolveNav(ACCOUNT_NAV, user, builders))
    expect(nav).toEqual(['activity', 'achievements', 'profile', 'my-routes', 'active-routes', 'my-contributions', 'my-assignments', 'notifications'])
  })

  it('hides teacher/curator tools from plain users and guests', () => {
    expect(manage(user)).toEqual([])
    expect(manage(guest)).toEqual([])
    // A stale role flag without a session grants nothing.
    expect(manage({ ...guest, isCurator: true, isTeacher: true })).toEqual([])
  })

  it('shows "Enseñar" to teachers only', () => {
    expect(manage(teacher)).toEqual(['teach'])
  })

  it('shows moderation and AI usage to curators', () => {
    expect(manage(curator)).toEqual(['teach', 'moderation', 'ai-usage'])
  })

  it('shows every management tool to staff', () => {
    expect(manage(staff)).toEqual(['teach', 'moderation', 'research-team', 'ai-usage'])
    expect(manage({ ...user, isResearcher: true })).toEqual(['research-team'])
  })

  it('shows the research team area to study-team members without the researcher role', () => {
    expect(manage({ ...user, isResearchTeamMember: true })).toEqual(['research-team'])
    expect(manage({ ...guest, isResearchTeamMember: true })).toEqual([])
  })

  it('every activeFor route name exists in the router', async () => {
    const { default: router } = await import('@/router')
    const names = new Set(router.getRoutes().map((r) => r.name).filter(Boolean))
    const all = [...ACCOUNT_NAV, ...PRIMARY_NAV, ME_NAV].flatMap((i) => i.activeFor ?? [])
    expect(all.filter((n) => !names.has(n))).toEqual([])
    // The regression: the join-group page lights up "Mis tareas".
    expect(ACCOUNT_NAV.find((i) => i.id === 'my-assignments')?.activeFor).toContain('group-join')
  })

  it('hub tabs are the three personal entries, at the hub paths', () => {
    const tabs = resolveNav(ACCOUNT_NAV, user, builders).filter((i) => i.group === 'personal')
    expect(tabs.map((i) => i.to)).toEqual(['/dashboard', '/dashboard/achievements', '/dashboard/profile'])
  })
})
