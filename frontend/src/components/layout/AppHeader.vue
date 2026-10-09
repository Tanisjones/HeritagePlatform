<script setup lang="ts">
import { ref, onMounted, onUnmounted, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useCityStore } from '@/stores/city'
import { segmentForSlug, swapCitySegment } from '@/router/cityContext'
import { ALL_CITIES } from '@/services/api'
import NotificationBell from '@/components/notifications/NotificationBell.vue'
import NavIcon from './NavIcon.vue'
import { useNav } from './useNav'
import { useI18n } from 'vue-i18n'
import { LOCALE_NAMES, SUPPORTED_LOCALES } from '@/i18n/locale'
import { chooseLocale } from '@/i18n'

/**
 * App header. Every link comes from navItems.ts (via useNav), shared with the
 * bottom tab bar, the "Yo" hub and the footer:
 *  - desktop: primary content links + city switcher + language + bell +
 *    account menu (personal, content and — by role — Enseñar/Moderación);
 *  - mobile: brand + city + bell + a small "more" menu holding the primary
 *    entries that are not in the bottom tab bar, the language and auth.
 * The bell is rendered once (one unread-count poll) for both layouts.
 */
const moreOpen = ref(false)
const userDropdownOpen = ref(false)
const authStore = useAuthStore()
const cityStore = useCityStore()
const route = useRoute()
const { t, locale } = useI18n()
const { noCityContext, primary, accountGroups, overflow, isActive } = useNav()
const LOCALES = SUPPORTED_LOCALES

const onCityChange = (event: Event) => {
  const slug = (event.target as HTMLSelectElement).value
  const segment = segmentForSlug(slug)
  // Where the switch lands is declared by the route (meta.cityScope), not
  // inferred from the shape of its params:
  //   generic city page → keep the subpath, query and hash
  //   entity page (:id belongs to one city) → the new city's home
  //   unprefixed account/management page → stay put (target stays undefined,
  //     and the store reloads the current location with the new scope)
  const onCityRoute = typeof route.params.citySlug === 'string' && !!route.params.citySlug
  let target: string | undefined
  if (onCityRoute) {
    const scope = route.matched.reduce<string | undefined>(
      (acc, record) => (record.meta.cityScope as string | undefined) ?? acc,
      undefined
    )
    // route.fullPath minus route.path is exactly '?query#hash'.
    const suffix = route.fullPath.slice(route.path.length)
    target =
      scope === 'entity' ? `/${segment}` : swapCitySegment(route.path, segment) + suffix
  }
  cityStore.setCity(slug, target)
}

// Persisting the locale and syncing <html lang> live in src/i18n/index.ts.

const logout = () => {
  authStore.logout()
  moreOpen.value = false
  userDropdownOpen.value = false
}

const closeMenus = (event: MouseEvent) => {
  const target = event.target as HTMLElement
  if (!target.closest('#user-menu-button') && !target.closest('#user-menu-dropdown')) {
    userDropdownOpen.value = false
  }
  if (!target.closest('#more-menu-button') && !target.closest('#more-menu')) {
    moreOpen.value = false
  }
}
const onKeydown = (e: KeyboardEvent) => {
  if (e.key === 'Escape') {
    userDropdownOpen.value = false
    moreOpen.value = false
  }
}

// Any navigation closes the menus.
watch(
  () => route.fullPath,
  () => {
    userDropdownOpen.value = false
    moreOpen.value = false
  }
)

onMounted(() => {
  document.addEventListener('click', closeMenus)
  document.addEventListener('keydown', onKeydown)
})

onUnmounted(() => {
  document.removeEventListener('click', closeMenus)
  document.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <header class="bg-white shadow-md relative z-50 pt-[env(safe-area-inset-top)]">
    <nav class="container mx-auto px-4 h-14 md:h-16 flex items-center justify-between gap-3">
      <!-- Logo -->
      <RouterLink to="/" class="flex items-center gap-2 min-w-0 min-h-11 shrink rounded-lg">
        <!-- C3: the active city's logo, when it has one -->
        <img
          v-if="!noCityContext && cityStore.activeCity?.logo"
          :src="cityStore.activeCity.logo"
          :alt="cityStore.activeCity.name"
          class="h-8 w-8 rounded object-contain shrink-0"
        />
        <span class="text-lg md:text-xl xl:text-2xl font-display font-bold text-primary-600 truncate">
          <span class="xl:hidden">{{ t('common.brandShort') }}</span>
          <span class="hidden xl:inline">{{ t('common.brand') }}</span>
        </span>
      </RouterLink>

      <!-- Desktop: primary content links (none on the gateway: no city there).
           md–lg (tablets) shows the tab-bar entries; the rest sit in the
           "more" menu until lg. -->
      <div class="hidden md:flex items-center gap-1 lg:gap-2">
        <template v-for="link in primary" :key="link.id">
          <RouterLink
            v-if="link.action"
            :to="link.to"
            class="ml-1 inline-flex items-center gap-1 px-3 py-2 min-h-11 rounded-lg bg-primary-600 text-white hover:bg-primary-700 transition-colors font-medium text-sm lg:text-base whitespace-nowrap"
            :aria-current="isActive(link) ? 'page' : undefined"
          >
            <NavIcon :name="link.icon" class="h-4 w-4" />
            {{ t(link.labelKey) }}
          </RouterLink>
          <RouterLink
            v-else
            :to="link.to"
            class="items-center min-h-11 px-2 lg:px-3 py-2 rounded-lg transition-colors font-medium text-sm lg:text-base whitespace-nowrap"
            :class="[
              isActive(link) ? 'text-primary-700 bg-primary-50' : 'text-gray-700 hover:text-primary-600',
              link.tabBar ? 'inline-flex' : 'hidden lg:inline-flex',
            ]"
            :aria-current="isActive(link) ? 'page' : undefined"
          >
            {{ t(link.labelKey) }}
          </RouterLink>
        </template>
      </div>

      <div class="flex items-center gap-1 md:gap-2 shrink-0">
        <!-- City switcher (only when the platform hosts more than one city) -->
        <select
          v-if="!noCityContext && cityStore.hasMultipleCities"
          :value="cityStore.switcherValue"
          :aria-label="t('common.citySwitcher')"
          class="max-w-[8rem] min-h-11 md:min-h-0 bg-transparent border border-gray-200 md:border-transparent rounded-lg text-gray-700 font-medium text-sm lg:text-base focus:ring-2 focus:ring-primary-500 cursor-pointer py-1 pl-2 pr-7"
          @change="onCityChange"
        >
          <option v-for="city in cityStore.cities" :key="city.slug" :value="city.slug">
            {{ city.name }}
          </option>
          <!-- C1: explicit unscoped mode — no X-City header, badges on cards -->
          <option :value="ALL_CITIES">{{ t('common.allCities') }}</option>
        </select>

        <!-- Desktop (lg+): language; below lg it lives in the "more" menu -->
        <select
          :value="locale"
          :aria-label="t('common.language')"
          @change="chooseLocale(($event.target as HTMLSelectElement).value)"
          class="hidden lg:block min-h-11 bg-transparent border-none text-gray-700 font-medium focus:ring-2 focus:ring-primary-500 rounded-lg cursor-pointer py-1 pl-2 pr-7"
        >
          <option v-for="code in LOCALES" :key="code" :value="code" :lang="code" :title="LOCALE_NAMES[code]">{{ code.toUpperCase() }}</option>
        </select>

        <NotificationBell v-if="authStore.isAuthenticated" />

        <!-- Desktop: account menu / auth buttons -->
        <div v-if="authStore.isAuthenticated" class="relative hidden md:block">
          <button
            id="user-menu-button"
            type="button"
            class="flex items-center gap-2 px-3 py-2 min-h-11 rounded-lg hover:bg-gray-100 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-primary-500"
            :aria-expanded="userDropdownOpen ? 'true' : 'false'"
            aria-controls="user-menu-dropdown"
            @click="userDropdownOpen = !userDropdownOpen"
          >
            <span class="sr-only lg:not-sr-only text-gray-700 font-medium max-w-[9rem] truncate">{{ authStore.displayName }}</span>
            <NavIcon name="me" class="h-6 w-6 text-gray-600 lg:hidden" />
            <svg class="w-4 h-4 text-gray-500" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 9l-7 7-7-7" />
            </svg>
          </button>

          <div
            v-if="userDropdownOpen"
            id="user-menu-dropdown"
            class="absolute right-0 mt-2 w-60 bg-white rounded-lg shadow-lg py-1 border border-gray-100 z-50"
          >
            <template v-for="(group, gi) in accountGroups" :key="gi">
              <div v-if="gi > 0" class="border-t border-gray-100 my-1" role="separator"></div>
              <RouterLink
                v-for="link in group"
                :key="link.id"
                :to="link.to"
                class="flex items-center gap-3 px-4 py-2 min-h-11 text-sm hover:bg-gray-50 hover:text-primary-600"
                :class="isActive(link) ? 'text-primary-700 font-semibold' : 'text-gray-700'"
                :aria-current="isActive(link) ? 'page' : undefined"
              >
                <NavIcon :name="link.icon" class="h-4 w-4 text-gray-400" />
                {{ t(link.labelKey) }}
              </RouterLink>
            </template>
            <div class="border-t border-gray-100 my-1" role="separator"></div>
            <button
              type="button"
              class="block w-full text-left px-4 py-2 min-h-11 text-sm text-gray-700 hover:bg-red-50 hover:text-red-600"
              @click="logout"
            >
              {{ t('nav.logout') }}
            </button>
          </div>
        </div>
        <template v-else>
          <RouterLink
            to="/login"
            class="hidden md:inline-flex items-center min-h-11 px-3 py-2 text-gray-700 hover:text-primary-600 transition-colors font-medium whitespace-nowrap"
          >
            {{ t('nav.login') }}
          </RouterLink>
          <RouterLink
            to="/register"
            class="hidden xl:inline-flex items-center min-h-11 px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors font-medium whitespace-nowrap"
          >
            {{ t('nav.signup') }}
          </RouterLink>
        </template>

        <!-- Below lg: "more" menu (entries not in the bar, language, auth) -->
        <div class="relative lg:hidden">
          <button
            id="more-menu-button"
            type="button"
            class="h-11 w-11 flex items-center justify-center rounded-lg hover:bg-gray-100"
            :aria-label="moreOpen ? t('nav.closeMenu') : t('nav.openMenu')"
            :aria-expanded="moreOpen ? 'true' : 'false'"
            aria-controls="more-menu"
            @click="moreOpen = !moreOpen"
          >
            <svg class="w-6 h-6 text-gray-700" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
              <path v-if="!moreOpen" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 6h16M4 12h16M4 18h16" />
              <path v-else stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>

          <div
            v-if="moreOpen"
            id="more-menu"
            class="absolute right-0 mt-2 w-64 max-w-[calc(100vw-2rem)] bg-white rounded-xl shadow-xl border border-gray-100 py-2 z-50"
          >
            <RouterLink
              v-for="link in overflow"
              :key="link.id"
              :to="link.to"
              class="flex items-center gap-3 px-4 min-h-11 hover:bg-gray-50 font-medium"
              :class="isActive(link) ? 'text-primary-700' : 'text-gray-700'"
              :aria-current="isActive(link) ? 'page' : undefined"
            >
              <NavIcon :name="link.icon" class="h-5 w-5 text-gray-400" />
              {{ t(link.labelKey) }}
            </RouterLink>

            <div class="px-4 pt-2 pb-1" :class="{ 'border-t border-gray-100 mt-2': overflow.length }">
              <span class="text-xs font-semibold text-gray-500 uppercase tracking-wider">{{ t('common.language') }}</span>
              <div class="mt-1 flex gap-2" role="group" :aria-label="t('common.language')">
                <button
                  v-for="code in LOCALES"
                  :key="code"
                  type="button"
                  class="min-h-11 min-w-11 px-3 rounded-lg border font-semibold uppercase"
                  :class="locale === code ? 'border-primary-600 bg-primary-50 text-primary-700' : 'border-gray-200 text-gray-600'"
                  :aria-pressed="locale === code ? 'true' : 'false'"
                  :aria-label="LOCALE_NAMES[code]"
                  :lang="code"
                  @click="chooseLocale(code)"
                >
                  {{ code }}
                </button>
              </div>
            </div>

            <div class="border-t border-gray-100 mt-2 pt-2 px-4 space-y-2">
              <button
                v-if="authStore.isAuthenticated"
                type="button"
                class="w-full min-h-11 text-left text-gray-700 hover:text-red-600 font-medium"
                @click="logout"
              >
                {{ t('nav.logout') }}
              </button>
              <template v-else>
                <RouterLink to="/login" class="flex items-center min-h-11 text-gray-700 font-medium">
                  {{ t('nav.login') }}
                </RouterLink>
                <RouterLink
                  to="/register"
                  class="flex items-center justify-center min-h-11 px-4 bg-primary-600 text-white rounded-lg hover:bg-primary-700 font-medium"
                >
                  {{ t('nav.signup') }}
                </RouterLink>
              </template>
            </div>
          </div>
        </div>
      </div>
    </nav>
  </header>
</template>
