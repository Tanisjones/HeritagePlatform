<script setup lang="ts">
/**
 * /<city>/routes/:id/paseo — "Modo paseo" (V3 Fase 3, F4): a full-screen,
 * phone-first view for walking a route. Big next-stop card (name, photo,
 * distance + direction + minutes on foot), auto-arrival within ~30 m with
 * manual "He llegado" / "Saltar", a stop sheet, progress, and the screen
 * kept on (Wake Lock) while walking. Works from the offline route cache
 * (route JSON + tiles + media prefetched by useOfflineRoute) — progress is
 * local first and synced when there is a connection.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useAuthStore } from '@/stores/auth'
import { useRoutesStore } from '@/stores/routes'
import { useCityPath } from '@/composables/useCityPath'
import { useWalkMode } from '@/composables/useWalkMode'
import { useWakeLock } from '@/composables/useWakeLock'
import { useOfflineRoute } from '@/composables/useOfflineRoute'
import { resolveMediaUrl } from '@/utils/apiUrl'
import { primaryImageAlt } from '@/utils/mediaAlt'
import { roundDistance } from '@/utils/walk'
import { trapTabKey } from '@/utils/focusTrap'
import RouteMap from '@/components/routes/RouteMap.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import type { RouteStop } from '@/types/heritage'

const route = useRoute()
const router = useRouter()
const { t, locale } = useI18n()
const authStore = useAuthStore()
const routesStore = useRoutesStore()
const { cityPathFor } = useCityPath()
const offline = useOfflineRoute()

const routeId = computed(() => String(route.params.id || ''))
const current = computed(() => (routesStore.currentRoute?.id === routeId.value ? routesStore.currentRoute : null))
const loading = ref(true)
const loadError = ref(false)
const online = ref(typeof navigator === 'undefined' ? true : navigator.onLine !== false)

// Server progress sync only for a signed-in walker with an unfinished route progress.
const canSync = computed(
  () => authStore.isAuthenticated && !!current.value?.user_progress && !current.value.user_progress.completed_at,
)

const userKey = computed<string | null>(() => {
  const id = authStore.isAuthenticated ? authStore.user?.id : null
  return id !== undefined && id !== null ? String(id) : null
})

/** Signed in, published and not started yet: start it, so arrivals sync as check-ins. */
async function ensureStarted() {
  const r = routesStore.currentRoute
  if (!authStore.isAuthenticated || !r || r.id !== routeId.value || r.status !== 'published' || r.user_progress) return
  await routesStore.startRoute(routeId.value)
}

const walk = useWalkMode(current, {
  canSync,
  userKey,
  ensureStarted,
  onProgress: (progress) => {
    if (routesStore.currentRoute?.id === routeId.value) routesStore.currentRoute.user_progress = progress
  },
  onArrived: (stop) => onArrived(stop),
})
const wake = useWakeLock()

const citySlug = computed(() => current.value?.city?.slug ?? null)
const detailPath = computed(() => cityPathFor(citySlug.value, `/routes/${routeId.value}`))
const itemPath = (stop: RouteStop) => cityPathFor(stop.heritage_item?.city?.slug ?? citySlug.value, `/heritage/${stop.heritage_item?.id}`)

function photo(stop: RouteStop | null): string {
  const item = stop?.heritage_item
  return resolveMediaUrl(item?.primary_image || item?.main_image?.file || item?.images?.[0]?.file || '')
}

/** alt_text → caption → "Imagen de {title}" of the photo shown for a stop. */
function photoAlt(stop: RouteStop | null): string {
  const item = stop?.heritage_item
  return primaryImageAlt(item, t('a11y.altText.imageOf', { title: item?.title ?? '' }))
}

const distanceText = computed(() => {
  const d = walk.distance.value
  if (d === null) return null
  const r = roundDistance(d)
  return r.unit === 'm'
    ? t('walk.meters', { n: r.value.toLocaleString(String(locale.value)) })
    : t('walk.kilometers', { n: r.value.toLocaleString(String(locale.value)) })
})

const stopNumber = computed(() => {
  const next = walk.nextStop.value
  return next ? walk.stops.value.findIndex((s) => s.id === next.id) + 1 : walk.total.value
})

// ── stop sheet ─────────────────────────────────────────────────────────────
const sheetStop = ref<RouteStop | null>(null)
const sheetArrived = ref(false)
const sheetEl = ref<HTMLElement | null>(null)
let sheetReturnFocus: HTMLElement | null = null

/** Arrivals waiting for their sheet (stops < 30 m apart arrive in a chain). */
const arrivalQueue = ref<RouteStop[]>([])

async function openSheet(stop: RouteStop, arrived = false) {
  // Keep the original trigger while a chain of sheets is shown.
  if (!sheetStop.value) sheetReturnFocus = document.activeElement as HTMLElement | null
  sheetStop.value = stop
  sheetArrived.value = arrived
  await nextTick()
  sheetEl.value?.focus()
}

function closeSheet() {
  const next = arrivalQueue.value.shift()
  if (next) {
    // The next arrival of the chain, in turn.
    void openSheet(next, true)
    return
  }
  sheetStop.value = null
  void nextTick(() => {
    if (sheetReturnFocus && document.contains(sheetReturnFocus)) sheetReturnFocus.focus()
    sheetReturnFocus = null
    // The arrival's live message waited for the sheet: say it now, once.
    if (pendingArrival.value) {
      announcement.value = pendingArrival.value
      pendingArrival.value = ''
    }
  })
}

// ── live announcements (arrival, not every position update) ──────────────
// ONE message per arrival. The arrival sheet takes focus and is read as a
// dialog ("Has llegado" + the stop), so the live region does not speak over
// it: its message ("…; siguiente: …") is held until the sheet closes. An
// arrival chained behind an open sheet is announced right away instead.
const announcement = ref('')
const pendingArrival = ref('')
function onArrived(stop: RouteStop) {
  const next = walk.nextStop.value
  const message = next
    ? t('walk.announceArrived', { stop: stop.heritage_item?.title ?? '', next: next.heritage_item?.title ?? '' })
    : t('walk.announceFinished', { stop: stop.heritage_item?.title ?? '' })
  if (sheetStop.value && sheetArrived.value) {
    arrivalQueue.value.push(stop)
    pendingArrival.value = '' // superseded: this message carries the newer "next"
    announcement.value = message
    return
  }
  pendingArrival.value = message
  void openSheet(stop, true)
}

function onArrive() {
  const next = walk.nextStop.value
  if (next) walk.arrive(next.id)
}

function onSkip() {
  const next = walk.nextStop.value
  if (!next) return
  walk.skip(next.id)
  const after = walk.nextStop.value
  announcement.value = after
    ? t('walk.announceSkipped', { next: after.heritage_item?.title ?? '' })
    : t('walk.announceDone')
}

// ── completion (server) ────────────────────────────────────────────────────
const completing = ref(false)
const completed = ref(false)
const completeError = ref(false)
async function completeRoute() {
  completing.value = true
  completeError.value = false
  try {
    await routesStore.completeRoute(routeId.value)
    completed.value = true
  } catch {
    completeError.value = true
  } finally {
    completing.value = false
  }
}

async function exit() {
  walk.stop()
  await wake.release()
  void router.push(detailPath.value)
}

function onKey(event: KeyboardEvent) {
  if (!sheetStop.value) return
  if (event.key === 'Escape') {
    event.preventDefault()
    closeSheet()
  } else if (event.key === 'Tab') {
    // A real modal: Tab / Shift+Tab stay inside the sheet.
    trapTabKey(event, sheetEl.value)
  }
}

const updateOnline = () => (online.value = navigator.onLine !== false)

let unmounted = false

/** Location + wake lock, once there is a route to walk (after ANY successful load). */
function startIfReady() {
  if (unmounted || !current.value) return
  void walk.start()
  void wake.request()
}

async function load(refetch = false) {
  loading.value = true
  loadError.value = false
  try {
    if (refetch || !current.value) await routesStore.fetchRoute(routeId.value)
    // Offline here is fine: the walk queues arrivals and starts the route later.
    await ensureStarted().catch(() => undefined)
  } catch {
    loadError.value = !current.value
  } finally {
    loading.value = false
  }
  startIfReady()
}

// Signed out / another user signed in: the route's progress was the previous
// user's — forget it (no syncing against it) and reload theirs.
watch(userKey, () => {
  if (routesStore.currentRoute?.id === routeId.value) routesStore.currentRoute.user_progress = null
  void load(true)
})

onMounted(async () => {
  // Full screen: the page underneath must not scroll behind the overlay.
  document.documentElement.classList.add('overflow-hidden')
  window.addEventListener('online', updateOnline)
  window.addEventListener('offline', updateOnline)
  await load()
})

onBeforeUnmount(() => {
  unmounted = true
  document.documentElement.classList.remove('overflow-hidden')
  window.removeEventListener('online', updateOnline)
  window.removeEventListener('offline', updateOnline)
  walk.stop()
  void wake.release()
})
</script>

<template>
  <div
    class="fixed inset-0 z-[60] flex flex-col bg-neutral-100 text-gray-900"
    style="padding-top: env(safe-area-inset-top)"
    @keydown="onKey"
  >
    <!-- Top bar -->
    <header class="flex items-center gap-2 bg-gray-900 px-3 py-2 text-white">
      <button
        type="button"
        class="inline-flex min-h-11 items-center gap-1 rounded-lg px-3 font-semibold hover:bg-white/10"
        data-action="exit"
        @click="exit"
      >
        <span aria-hidden="true">←</span> {{ t('walk.exit') }}
      </button>
      <h1 class="min-w-0 flex-1 truncate text-base font-semibold">{{ current?.title ?? t('walk.title') }}</h1>
      <p v-if="walk.total.value" class="shrink-0 rounded-full bg-white/15 px-3 py-1 text-sm tabular-nums" data-testid="walk-progress">
        <span class="sr-only">{{ t('walk.progressLabel') }}</span>
        {{ walk.completedCount.value }}/{{ walk.total.value }}
      </p>
    </header>
    <div
      v-if="walk.total.value"
      class="h-1.5 w-full bg-gray-300"
      role="progressbar"
      :aria-valuenow="walk.completedCount.value"
      aria-valuemin="0"
      :aria-valuemax="walk.total.value"
      :aria-label="t('walk.progressLabel')"
    >
      <div class="h-full bg-primary-600 transition-all" :style="{ width: `${(100 * walk.completedCount.value) / walk.total.value}%` }"></div>
    </div>

    <p class="sr-only" aria-live="polite" role="status" data-testid="walk-live">{{ announcement }}</p>

    <div v-if="loading" class="flex flex-1 items-center justify-center"><BaseSpinner class="h-10 w-10 text-primary-600" /></div>

    <div v-else-if="loadError || !current" class="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center">
      <p class="text-gray-800">{{ online ? t('walk.loadError') : t('walk.offlineNotSaved') }}</p>
      <button type="button" class="min-h-11 rounded-lg bg-primary-600 px-4 font-semibold text-white" data-action="retry" @click="load()">{{ t('walk.retry') }}</button>
    </div>

    <template v-else>
      <!-- Status strip: location / battery / offline / screen -->
      <div class="space-y-1 px-3 pt-2 text-sm">
        <div
          v-if="walk.geoStatus.value === 'denied'"
          class="rounded-lg border border-amber-300 bg-amber-50 p-3 text-amber-950"
          role="alert"
          data-testid="walk-denied"
        >
          <p class="font-semibold">{{ t('walk.deniedTitle') }}</p>
          <p class="mt-1">{{ t('walk.deniedText') }}</p>
          <button type="button" class="mt-2 min-h-11 rounded-lg border border-amber-400 bg-white px-3 font-medium" @click="walk.retryLocation()">
            {{ t('walk.retryLocation') }}
          </button>
        </div>
        <p v-else-if="walk.geoStatus.value === 'unsupported'" class="rounded-lg bg-gray-200 p-2 text-gray-800">{{ t('walk.unsupported') }}</p>
        <p v-else-if="walk.geoStatus.value === 'unavailable'" class="rounded-lg bg-gray-200 p-2 text-gray-800">{{ t('walk.unavailable') }}</p>
        <p v-else-if="walk.geoStatus.value === 'locating'" class="flex items-center gap-2 text-gray-700"><BaseSpinner class="h-4 w-4" /> {{ t('walk.locating') }}</p>
        <div class="flex flex-wrap gap-1.5 text-xs">
          <span v-if="!online" class="rounded-full bg-gray-800 px-2 py-0.5 text-white">{{ offline.isSaved(routeId) ? t('walk.offlineSaved') : t('walk.offline') }}</span>
          <span v-if="walk.lowBattery.value" class="rounded-full bg-amber-100 px-2 py-0.5 text-amber-900">{{ t('walk.lowBattery') }}</span>
          <span v-if="wake.held.value" class="rounded-full bg-green-100 px-2 py-0.5 text-green-900">{{ t('walk.screenOn') }}</span>
          <span v-if="walk.accuracy.value !== null && walk.accuracy.value > 50" class="rounded-full bg-gray-200 px-2 py-0.5 text-gray-800">{{ t('walk.lowAccuracy', { m: Math.round(walk.accuracy.value) }) }}</span>
        </div>
      </div>

      <!-- Map -->
      <div class="min-h-[140px] flex-1 p-2">
        <RouteMap :route="current" :live-position="walk.position.value" />
      </div>

      <!-- Next stop / finished -->
      <section
        class="rounded-t-2xl bg-white p-4 shadow-[0_-4px_16px_rgba(0,0,0,0.08)]"
        style="padding-bottom: max(1rem, env(safe-area-inset-bottom))"
        aria-labelledby="walk-next-title"
      >
        <template v-if="walk.finished.value">
          <h2 id="walk-next-title" class="font-display text-2xl font-bold text-gray-900">{{ t('walk.finishedTitle') }}</h2>
          <p class="mt-1 text-gray-700">{{ t('walk.finishedText', { n: walk.total.value }) }}</p>
          <div class="mt-3 flex flex-wrap gap-2">
            <button
              v-if="canSync && !completed"
              type="button"
              class="min-h-12 flex-1 rounded-xl bg-primary-600 px-4 text-lg font-semibold text-white disabled:opacity-50"
              :disabled="completing"
              @click="completeRoute"
            >
              {{ t('walk.complete') }}
            </button>
            <button type="button" class="min-h-12 flex-1 rounded-xl border border-gray-300 px-4 font-semibold" @click="exit">{{ t('walk.exit') }}</button>
          </div>
          <p v-if="completed" class="mt-2 text-sm text-green-800" role="status">{{ t('walk.completed') }}</p>
          <p v-if="completeError" class="mt-2 text-sm text-red-700" role="alert">{{ t('walk.completeError') }}</p>
        </template>

        <template v-else-if="walk.nextStop.value">
          <div class="flex items-start gap-3">
            <img
              v-if="photo(walk.nextStop.value)"
              :src="photo(walk.nextStop.value)"
              :alt="photoAlt(walk.nextStop.value)"
              class="h-20 w-20 shrink-0 rounded-xl bg-gray-100 object-cover"
              loading="lazy"
            />
            <div class="min-w-0 flex-1">
              <p class="text-xs font-semibold uppercase tracking-wide text-gray-500">
                {{ t('walk.nextStop', { n: stopNumber, total: walk.total.value }) }}
              </p>
              <h2 id="walk-next-title" class="break-words text-xl font-bold leading-tight text-gray-900" data-testid="walk-next-name">
                {{ walk.nextStop.value.heritage_item?.title }}
              </h2>
              <p v-if="distanceText" class="mt-1 flex flex-wrap items-center gap-x-2 text-lg font-semibold text-primary-800" data-testid="walk-distance">
                <span
                  v-if="walk.bearing.value !== null"
                  class="inline-block"
                  :style="{ transform: `rotate(${walk.bearing.value}deg)` }"
                  aria-hidden="true"
                >↑</span>
                <span>{{ distanceText }}</span>
                <span v-if="walk.direction.value" class="text-base font-medium text-gray-700">{{ t(`walk.compass.${walk.direction.value}`) }}</span>
                <span v-if="walk.minutes.value !== null" class="text-base font-medium text-gray-700">· {{ t('walk.minutes', { n: walk.minutes.value }) }}</span>
              </p>
              <p v-else class="mt-1 text-sm text-gray-600">{{ t('walk.noDistance') }}</p>
            </div>
          </div>
          <p v-if="walk.nextStop.value.arrival_instructions" class="mt-2 line-clamp-2 text-sm text-gray-700">{{ walk.nextStop.value.arrival_instructions }}</p>
          <div class="mt-3 grid grid-cols-2 gap-2">
            <button
              type="button"
              class="col-span-2 min-h-14 rounded-xl bg-primary-600 px-4 text-lg font-bold text-white hover:bg-primary-700"
              data-action="arrived"
              @click="onArrive"
            >
              {{ t('walk.arrived') }}
            </button>
            <button type="button" class="min-h-12 rounded-xl border border-gray-300 px-3 font-semibold text-gray-800" @click="openSheet(walk.nextStop.value!)">
              {{ t('walk.details') }}
            </button>
            <button type="button" class="min-h-12 rounded-xl border border-gray-300 px-3 font-semibold text-gray-800" data-action="skip" @click="onSkip">
              {{ t('walk.skip') }}
            </button>
          </div>
          <p class="mt-2 text-xs text-gray-500">{{ t('walk.autoHint') }}</p>
        </template>

        <p v-else class="text-gray-700">{{ t('walk.noStops') }}</p>
      </section>

      <!-- Stop sheet -->
      <div v-if="sheetStop" class="fixed inset-0 z-[65]">
        <div class="absolute inset-0 bg-black/40" aria-hidden="true" @click="closeSheet"></div>
        <section
          ref="sheetEl"
          role="dialog"
          aria-modal="true"
          aria-labelledby="walk-sheet-title"
          :aria-describedby="sheetArrived ? 'walk-sheet-arrived' : undefined"
          tabindex="-1"
          class="absolute inset-x-0 bottom-0 max-h-[85dvh] overflow-y-auto rounded-t-2xl bg-white p-4 focus:outline-none sm:mx-auto sm:max-w-lg"
          style="padding-bottom: max(1rem, env(safe-area-inset-bottom))"
        >
          <p v-if="sheetArrived" id="walk-sheet-arrived" class="text-sm font-semibold text-green-800">{{ t('walk.youArrived') }}</p>
          <h2 id="walk-sheet-title" class="break-words font-display text-2xl font-bold text-gray-900">{{ sheetStop.heritage_item?.title }}</h2>
          <img v-if="photo(sheetStop)" :src="photo(sheetStop)" :alt="photoAlt(sheetStop)" class="mt-3 max-h-56 w-full rounded-xl bg-gray-100 object-cover" />
          <p v-if="sheetStop.arrival_instructions" class="mt-3 rounded-lg bg-primary-50 p-3 text-sm text-primary-950">{{ sheetStop.arrival_instructions }}</p>
          <p class="mt-3 line-clamp-[12] whitespace-pre-line text-gray-700">{{ sheetStop.heritage_item?.description }}</p>
          <div class="mt-4 flex flex-wrap gap-2">
            <RouterLink
              v-if="sheetStop.heritage_item?.id"
              :to="itemPath(sheetStop)"
              class="inline-flex min-h-12 flex-1 items-center justify-center rounded-xl border border-primary-300 px-4 font-semibold text-primary-800"
            >
              {{ t('walk.openItem') }}
            </RouterLink>
            <button type="button" class="min-h-12 flex-1 rounded-xl bg-gray-900 px-4 font-semibold text-white" data-action="close-sheet" @click="closeSheet">
              {{ arrivalQueue.length ? t('walk.nextArrival', { n: arrivalQueue.length }) : sheetArrived && !walk.finished.value ? t('walk.continue') : t('walk.close') }}
            </button>
          </div>
        </section>
      </div>
    </template>
  </div>
</template>
