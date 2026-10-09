import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useCityStore } from '@/stores/city'
import { useCityPath } from '@/composables/useCityPath'
import { ALL_SEGMENT } from '@/router/cityContext'
import {
  ACCOUNT_NAV,
  PRIMARY_NAV,
  isNavActive,
  overflowItems,
  resolveNav,
  tabBarItems,
  type NavContext,
  type ResolvedNavItem,
} from './navItems'

/**
 * Reactive glue between the static nav data (navItems.ts) and the app state:
 * builds the NavContext from the auth/city stores and the current route, and
 * exposes every surface's resolved list.
 */
export function useNav() {
  const route = useRoute()
  const authStore = useAuthStore()
  const cityStore = useCityStore()
  const { cityPath } = useCityPath()

  const isGateway = computed(() => route.name === 'gateway')
  // A URL naming a city that does not exist renders a 404; city links built
  // from that slug would just be more 404s.
  const isUnknownCity = computed(() => {
    const segment = route.params.citySlug
    if (typeof segment !== 'string' || !segment) return false
    if (segment === ALL_SEGMENT) return false
    if (!cityStore.loaded || cityStore.cities.length === 0) return false
    return !cityStore.cities.some((c) => c.slug === segment)
  })
  /** No usable city context: suppress city nav, switcher and logo. */
  const noCityContext = computed(() => isGateway.value || isUnknownCity.value)

  const ctx = computed<NavContext>(() => ({
    isAuthenticated: authStore.isAuthenticated,
    isCurator: authStore.isCurator,
    isTeacher: authStore.isTeacher,
    isResearcher: authStore.user?.profile?.role?.slug === 'researcher',
    isResearchTeamMember: authStore.isResearchTeamMember,
    isStaff: !!authStore.user?.is_staff,
    hasCity: !noCityContext.value,
  }))
  const builders = { cityPath }

  const primary = computed(() => resolveNav(PRIMARY_NAV, ctx.value, builders))
  const account = computed(() => resolveNav(ACCOUNT_NAV, ctx.value, builders))
  const tabs = computed(() => tabBarItems(ctx.value, builders))
  const overflow = computed(() => overflowItems(ctx.value, builders))

  /** Account entries split into their sections (dividers between them). */
  const accountGroups = computed(() => {
    const groups: ResolvedNavItem[][] = []
    let last: string | undefined
    for (const item of account.value) {
      if (!groups.length || item.group !== last) groups.push([])
      groups[groups.length - 1]!.push(item)
      last = item.group
    }
    return groups
  })

  const isActive = (item: ResolvedNavItem) => isNavActive(item, route.name)

  return { ctx, noCityContext, primary, account, accountGroups, tabs, overflow, isActive }
}
