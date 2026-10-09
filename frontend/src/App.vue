<script setup lang="ts">
import { computed, onMounted, watch } from 'vue'
import { RouterView, useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import AppHeader from './components/layout/AppHeader.vue'
import AppFooter from './components/layout/AppFooter.vue'
import BottomTabBar from './components/layout/BottomTabBar.vue'
import OfflineBanner from './components/layout/OfflineBanner.vue'
import AppDialogHost from './components/common/AppDialogHost.vue'
import { useAuthStore } from '@/stores/auth'
import { useCityStore } from '@/stores/city'
import { ALL_SEGMENT } from '@/router/cityContext'
import { applyCityTheme } from '@/utils/cityTheme'
import { EMBED_ROUTE_NAME, isEmbedPath, isFramed } from '@/utils/framing'
import { MAIN_ID, skipToMain } from '@/utils/a11y'
import { useRouteAnnouncer } from '@/composables/useRouteAnnouncer'
import { applyCityLanguage } from '@/i18n'

const authStore = useAuthStore()
const cityStore = useCityStore()
const route = useRoute()
const router = useRouter()
const { locale, t } = useI18n()

// Page title + focus + announcement after every navigation (WCAG 2.4.2/2.4.3).
const { announcement } = useRouteAnnouncer(router, {
  brand: () => t('common.brand'),
  message: (title) => t('a11y.pageChanged', { title }),
  translate: (key) => t(key),
})

const currentPath = () => (typeof window !== 'undefined' ? window.location.pathname : '')

// Embeddable pages (/embed/…, meta.bare) render without any app chrome. Before
// the first navigation resolves, `matched` is empty: fall back to the path so
// an iframe never flashes the header.
const bare = computed(() =>
  route.matched.length
    ? route.matched.some((record) => record.meta.bare)
    : currentPath().startsWith('/embed/')
)

// Framed (iframe) anywhere but the viz embed: render only a link out — no
// header, no login form to overlay (clickjacking), no app-level requests.
const framed = isFramed()
const isEmbedRoute = computed(() =>
  route.matched.length ? route.name === EMBED_ROUTE_NAME : isEmbedPath(currentPath())
)
const framedBlocked = computed(() => framed && !isEmbedRoute.value)
const platformHref = typeof window !== 'undefined' ? `${window.location.origin}/` : '/'
/** Embeds and blocked frames make no app-level calls (user, catalog). */
const quiet = () => bare.value || framedBlocked.value

onMounted(() => {
  if (quiet()) return
  // Fetch the user when only a token is cached; otherwise refresh the cached
  // copy once in the background so new roles/flags show without a re-login.
  void authStore.loadUserIfNeeded().then(() => authStore.refreshUserOnce())
  cityStore.load()
})

// City name/description are translated server-side (django-modeltranslation,
// selected by Accept-Language), so the cached catalog goes stale when the user
// flips the language — refetch instead of leaving a half-translated page.
watch(locale, () => {
  if (quiet()) return
  void cityStore.load(true)
})

// C3 — re-theme the primary palette around a city's brand color. The URL
// decides which city: platform default on the gateway, the route's city on
// /:citySlug pages ('all' → default), and the persisted active city on the
// unprefixed account pages.
const themeCity = computed(() => {
  if (route.name === 'gateway') return null
  const slug = route.params.citySlug
  if (typeof slug === 'string' && slug) {
    if (slug === ALL_SEGMENT) return null
    return cityStore.cities.find((c) => c.slug === slug) ?? null
  }
  return cityStore.activeCity
})

watch(themeCity, (city) => applyCityTheme(city), { immediate: true })

// F9 — the city's own language becomes the UI language only when the user chose
// none AND no supported browser language matched, once per session
// (i18n/locale.ts documents the order). Only for a concrete city page or an
// account page with a chosen city, never the gateway or the 'all' mode.
watch(
  () => themeCity.value?.default_language,
  (language) => {
    if (!quiet()) applyCityLanguage(language)
  },
  { immediate: true }
)

// Mobile bottom tab bar: on everywhere except routes that opt out
// (meta.hideTabBar — e.g. the projector-style classroom view). The <html>
// class feeds --hp-tabbar-space (style.css), which pads the app shell and lifts
// toasts so nothing hides behind the bar.
const showTabBar = computed(
  () => !bare.value && !framedBlocked.value && !route.matched.some((record) => record.meta.hideTabBar)
)
watch(
  showTabBar,
  (show) => document.documentElement.classList.toggle('has-tabbar', show),
  { immediate: true }
)
</script>

<template>
  <main v-if="framedBlocked" class="flex min-h-dvh items-center justify-center bg-white p-4" data-testid="framed-blocked">
    <a :href="platformHref" target="_top" class="text-primary-700 underline font-semibold">{{ t('embed.openPlatform') }}</a>
  </main>
  <main v-else-if="bare" :id="MAIN_ID" tabindex="-1" class="min-w-0">
    <RouterView />
  </main>
  <div v-else class="flex flex-col min-h-dvh pb-[var(--hp-tabbar-space)]">
    <a :href="`#${MAIN_ID}`" class="hp-skip-link" data-testid="skip-link" @click="skipToMain($event)">{{ t('a11y.skipToContent') }}</a>
    <AppHeader />
    <OfflineBanner />
    <main :id="MAIN_ID" tabindex="-1" class="flex-grow min-w-0">
      <RouterView />
    </main>
    <AppFooter />
    <BottomTabBar v-if="showTabBar" />
    <AppDialogHost />
    <!-- Route changes (useRouteAnnouncer): one polite region for the whole app. -->
    <p class="sr-only" role="status" aria-live="polite" aria-atomic="true" data-testid="route-announcer">{{ announcement }}</p>
  </div>
</template>

<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Playfair+Display:wght@700&display=swap');

#app {
  font-family: 'Inter', system-ui, -apple-system, sans-serif;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
}

.font-display {
  font-family: 'Playfair Display', serif;
}
</style>
