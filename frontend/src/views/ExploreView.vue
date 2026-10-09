<script setup lang="ts">
/**
 * ExploreView.vue
 * 
 * Main interface for browsing heritage resources.
 * Features:
 * - Search by text (debounced)
 * - Filter by heritage type, category, parish, and media type
 * - Offline support: allows users to download the current query results for offline viewing
 * - Responsive grid layout for results
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '@/services/api'
import { useAsyncAction } from '@/composables/useAsyncAction'
import { unwrapResults } from '@/utils/pagination'
import { useCityStore } from '@/stores/city'
import { parsePoint } from '@/utils/geo'
import type { HeritageCategory, HeritageItem, HeritageType, Parish, TagCount } from '@/types/heritage'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import MapContainer from '@/components/map/MapContainer.vue'
import { primaryImageAlt } from '@/utils/mediaAlt'
import { useI18n } from 'vue-i18n'
import { createSearchCommitTracker, trackCatalogueSearch } from '@/composables/useLearningTracker'

const { t, te } = useI18n()
const route = useRoute()
const router = useRouter()
const cityStore = useCityStore()

const items = ref<HeritageItem[]>([])
// H.3: unified fetch via the V1 composable.
const { loading, error, run } = useAsyncAction()

const types = ref<HeritageType[]>([])
const categories = ref<HeritageCategory[]>([])
const parishes = ref<Parish[]>([])

const search = ref(route.query.search?.toString() || '')
const selectedTypeSlug = ref<string>(route.query.type?.toString() || 'all')
const selectedCategoryId = ref<string>(route.query.category?.toString() || '')
const selectedParishId = ref<string>(route.query.parish?.toString() || '')
const selectedMedia = ref<string>(route.query.media?.toString() || '')
const selectedOrdering = ref<string>(route.query.sort?.toString() || '-created_at')
// B1 — free-form tag filter, fed by the top-tags chips row.
const selectedTag = ref<string>(route.query.tag?.toString() || '')
const topTags = ref<TagCount[]>([])
// C6 — list/map presentation of the same filtered results.
const viewMode = ref<'list' | 'map'>(route.query.view === 'map' ? 'map' : 'list')

// C6 — the current results as map markers. parsePoint handles both the
// GeoJSON-object and WKT-string shapes the API uses for `location`
// (the list endpoint returns EWKT strings) and yields Leaflet [lat, lng].
const mapMarkers = computed(() =>
  items.value
    .map((item) => {
      const coordinates = parsePoint(item.location as any)
      if (!coordinates) return null
      return {
        id: item.id,
        title: item.title,
        coordinates,
        type: item.heritage_type?.name,
        category: item.heritage_category?.name,
        image: item.primary_image || item.images?.[0]?.file || undefined,
        imageAlt: primaryImageAlt(item, t('a11y.altText.imageOf', { title: item.title })),
      }
    })
    .filter((m): m is NonNullable<typeof m> => m !== null)
)

const setViewMode = (mode: 'list' | 'map') => {
  if (viewMode.value === mode) return
  viewMode.value = mode
  syncQuery()
}

const OFFLINE_AREA_STORAGE_KEY = 'hp_offline_area'
const offlineDownloading = ref(false)
const offlineDownloadError = ref<string | null>(null)

let debounceTimeout: ReturnType<typeof setTimeout> | null = null

const selectedTypeId = computed(() => {
  if (selectedTypeSlug.value === 'all') return ''
  const match = types.value.find((t) => t.slug === selectedTypeSlug.value)
  return match ? String(match.id) : ''
})

const currentQuerySnapshot = computed(() => {
  const params: Record<string, any> = {}
  if (search.value.trim()) params.search = search.value.trim()
  if (selectedTypeId.value) params.heritage_type = selectedTypeId.value
  if (selectedCategoryId.value) params.heritage_category = selectedCategoryId.value
  if (selectedParishId.value) params.parish = selectedParishId.value
  if (selectedTag.value) params.tag = selectedTag.value
  if (selectedOrdering.value) params.ordering = selectedOrdering.value

  if (selectedMedia.value === 'images') params.has_images = true
  if (selectedMedia.value === 'audio') params.has_audio = true
  if (selectedMedia.value === 'video') params.has_video = true
  if (selectedMedia.value === 'documents') params.has_documents = true
  if (selectedMedia.value === 'text') params.text_only = true

  return params
})

const hasOfflineBundleForCurrentQuery = computed(() => {
  try {
    const raw = localStorage.getItem(OFFLINE_AREA_STORAGE_KEY)
    if (!raw) return false
    const parsed = JSON.parse(raw)
    return JSON.stringify(parsed?.query ?? {}) === JSON.stringify(currentQuerySnapshot.value)
  } catch {
    return false
  }
})

// Research: at most ONE `searched` statement per committed search (Enter, or
// the input idle long enough) once its results loaded — and never the query
// text itself. No-op unless the user is a consenting study participant.
const searchCommit = createSearchCommitTracker({ track: () => trackCatalogueSearch() })
onBeforeUnmount(() => searchCommit.dispose())

const fetchItems = () =>
  run(async () => {
    const params: Record<string, any> = { ...currentQuerySnapshot.value }

    const response = await api.get('/heritage-items/', { params })
    items.value = unwrapResults<HeritageItem>(response.data)
    searchCommit.loaded(String(params.search ?? ''))
  });

const downloadForOffline = async () => {
  offlineDownloadError.value = null
  if (typeof navigator !== 'undefined' && navigator && navigator.onLine === false) {
    offlineDownloadError.value = t('explore.offline.mustBeOnline')
    return
  }

  offlineDownloading.value = true
  try {
    const baseParams = { ...currentQuerySnapshot.value }
    const pageSize = 100
    const maxPages = 5

    let page = 1
    let totalItems = 0

    while (page <= maxPages) {
      const response = await api.get('/heritage-items/', { params: { ...baseParams, page, page_size: pageSize } })
      const data = response.data
      const results: HeritageItem[] = Array.isArray(data?.results) ? data.results : Array.isArray(data) ? data : []

      for (const listItem of results) {
        totalItems += 1
        const detailRes = await api.get(`/heritage-items/${listItem.id}/`)
        const detail: HeritageItem = detailRes.data

        const urls: Array<string | undefined | null> = [
          detail.primary_image,
          ...(detail.images || []).map((m) => m.file),
          ...(detail.audio || []).map((m) => m.file),
          ...(detail.video || []).map((m) => m.file),
          ...(detail.documents || []).map((m) => m.file),
        ]

        // Best-effort warm media cache
        await Promise.all(
          urls
            .filter((u): u is string => typeof u === 'string' && u.length > 0)
            .map((u) => fetch(u).catch(() => null))
        )
      }

      if (!data?.next || results.length === 0) break
      page += 1
    }

    localStorage.setItem(
      OFFLINE_AREA_STORAGE_KEY,
      JSON.stringify({
        query: currentQuerySnapshot.value,
        downloadedAt: Date.now(),
        itemCount: totalItems,
      })
    )
  } catch (e) {
    console.error('Offline download failed:', e)
    offlineDownloadError.value = t('explore.offline.downloadError')
  } finally {
    offlineDownloading.value = false
  }
}

const fetchFilterOptions = async () => {
  try {
    const [typesRes, categoriesRes, parishesRes, tagsRes] = await Promise.all([
      api.get('/types/'),
      api.get('/categories/all/'),
      api.get('/parishes/'),
      api.get('/heritage-items/tags/'),
    ])
    types.value = typesRes.data?.results || typesRes.data || []
    categories.value = categoriesRes.data || []
    parishes.value = parishesRes.data?.results || parishesRes.data || []
    topTags.value = tagsRes.data || []
  } catch (e) {
    console.error('Error loading filter options:', e)
  }
}

// Chips toggle: clicking the active tag clears it. Card tags pass display
// names — map them onto the catalog slug when we know it so the chips row
// highlights consistently (the API accepts either form).
const toggleTag = (value: string) => {
  const match = topTags.value.find(
    (t) => t.slug === value || t.name.toLowerCase() === value.toLowerCase()
  )
  const next = match?.slug ?? value
  selectedTag.value = selectedTag.value === next ? '' : next
  syncQuery()
}

const syncQuery = () => {
  router.replace({
    query: {
      ...route.query,
      search: search.value.trim() || undefined,
      type: selectedTypeSlug.value !== 'all' ? selectedTypeSlug.value : undefined,
      category: selectedCategoryId.value || undefined,
      parish: selectedParishId.value || undefined,
      media: selectedMedia.value || undefined,
      tag: selectedTag.value || undefined,
      sort: selectedOrdering.value !== '-created_at' ? selectedOrdering.value : undefined,
      view: viewMode.value === 'map' ? 'map' : undefined,
    },
  })
}

const onSearchInput = () => {
  if (debounceTimeout) clearTimeout(debounceTimeout)
  
  searchCommit.input(search.value)
  debounceTimeout = setTimeout(() => {
    syncQuery()
  }, 300)
};

const onSearchSubmit = () => {
  if (debounceTimeout) clearTimeout(debounceTimeout)
  syncQuery()
  searchCommit.submit(search.value)
};

const clearFilters = () => {
  selectedTypeSlug.value = 'all'
  selectedCategoryId.value = ''
  selectedParishId.value = ''
  selectedMedia.value = ''
  selectedTag.value = ''
  selectedOrdering.value = '-created_at'
  syncQuery()
}

onMounted(async () => {
  await fetchFilterOptions()
  await fetchItems()
})

watch(
  () => route.query,
  (q) => {
    const nextSearch = q.search?.toString() || ''
    const nextType = q.type?.toString() || 'all'
    const nextCategory = q.category?.toString() || ''
    const nextParish = q.parish?.toString() || ''
    const nextMedia = q.media?.toString() || ''
    const nextTag = q.tag?.toString() || ''
    const nextSort = q.sort?.toString() || '-created_at'

    search.value = nextSearch
    selectedTypeSlug.value = nextType
    selectedCategoryId.value = nextCategory
    selectedParishId.value = nextParish
    selectedMedia.value = nextMedia
    selectedTag.value = nextTag
    selectedOrdering.value = nextSort
    viewMode.value = q.view === 'map' ? 'map' : 'list'

    fetchItems()
  },
  { deep: true }
)

const getResourceType = (item: HeritageItem): string | null => {
  const educational = item.lom_metadata?.educational;
  if (!educational) return null;
  // Handle array or single object
  if (Array.isArray(educational)) {
     return educational[0]?.learning_resource_type ?? null;
  }
  return educational.learning_resource_type || null;
};
</script>

<template>
  <div class="p-5">
    <h1 class="text-2xl font-bold text-gray-900 mb-4">{{ t('explore.title') }}</h1>

    <div class="mb-5 space-y-3">
      <input
        type="search"
        v-model="search"
        :aria-label="t('a11y.searchItems')"
        :placeholder="t('explore.searchPlaceholder')"
        @input="onSearchInput"
        @keydown.enter.prevent="onSearchSubmit"
        class="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-600 focus:border-transparent"
      >

      <div class="flex flex-wrap gap-2 items-center">
        <div class="flex rounded-lg border border-gray-300 overflow-hidden bg-white" role="group" :aria-label="t('a11y.typeFilter')">
          <button
            class="px-3 py-1.5 text-sm min-h-11 md:min-h-0"
            :aria-pressed="selectedTypeSlug === 'all'"
            :class="selectedTypeSlug === 'all' ? 'bg-primary-600 text-white' : 'text-gray-700 hover:bg-gray-50'"
            @click="selectedTypeSlug = 'all'; syncQuery()"
          >
            {{ t('explore.filters.all') }}
          </button>
          <button
            class="px-3 py-1.5 text-sm min-h-11 md:min-h-0"
            :aria-pressed="selectedTypeSlug === 'tangible'"
            :class="selectedTypeSlug === 'tangible' ? 'bg-primary-600 text-white' : 'text-gray-700 hover:bg-gray-50'"
            @click="selectedTypeSlug = 'tangible'; syncQuery()"
          >
            {{ t('explore.filters.tangible') }}
          </button>
          <button
            class="px-3 py-1.5 text-sm min-h-11 md:min-h-0"
            :aria-pressed="selectedTypeSlug === 'intangible'"
            :class="selectedTypeSlug === 'intangible' ? 'bg-primary-600 text-white' : 'text-gray-700 hover:bg-gray-50'"
            @click="selectedTypeSlug = 'intangible'; syncQuery()"
          >
            {{ t('explore.filters.intangible') }}
          </button>
        </div>

        <select
          v-model="selectedCategoryId"
          :aria-label="t('explore.filters.category')"
          @change="syncQuery()"
          class="px-3 py-2 min-h-11 md:min-h-0 border border-gray-300 rounded-lg bg-white text-sm"
        >
          <option value="">{{ t('explore.filters.category') }}</option>
          <option v-for="c in categories" :key="c.id" :value="String(c.id)">{{ c.name }}</option>
        </select>

        <select
          v-model="selectedParishId"
          :aria-label="t('explore.filters.parish')"
          @change="syncQuery()"
          class="px-3 py-2 min-h-11 md:min-h-0 border border-gray-300 rounded-lg bg-white text-sm"
        >
          <option value="">{{ t('explore.filters.parish') }}</option>
          <option v-for="p in parishes" :key="p.id" :value="String(p.id)">{{ p.name }}</option>
        </select>

        <select
          v-model="selectedMedia"
          :aria-label="t('explore.filters.media')"
          @change="syncQuery()"
          class="px-3 py-2 min-h-11 md:min-h-0 border border-gray-300 rounded-lg bg-white text-sm"
        >
          <option value="">{{ t('explore.filters.media') }}</option>
          <option value="images">{{ t('explore.filters.mediaImages') }}</option>
          <option value="audio">{{ t('explore.filters.mediaAudio') }}</option>
          <option value="video">{{ t('explore.filters.mediaVideo') }}</option>
          <option value="documents">{{ t('explore.filters.mediaDocuments') }}</option>
          <option value="text">{{ t('explore.filters.mediaTextOnly') }}</option>
        </select>

        <select
          v-model="selectedOrdering"
          :aria-label="t('a11y.sortBy')"
          @change="syncQuery()"
          class="px-3 py-2 min-h-11 md:min-h-0 border border-gray-300 rounded-lg bg-white text-sm"
        >
          <option value="-created_at">{{ t('explore.filters.sortNewest') }}</option>
          <option value="-view_count">{{ t('explore.filters.sortMostViewed') }}</option>
          <option value="-favorite_count">{{ t('explore.filters.sortMostFavorited') }}</option>
        </select>

        <button
          class="px-3 py-2 min-h-11 md:min-h-0 text-sm text-gray-700 hover:text-gray-900"
          @click="clearFilters"
        >
          {{ t('explore.filters.clear') }}
        </button>

        <!-- C6: list/map presentation toggle -->
        <div class="flex rounded-lg border border-gray-300 overflow-hidden bg-white" role="group" :aria-label="t('a11y.viewMode')">
          <button
            class="px-3 py-1.5 text-sm min-h-11 md:min-h-0"
            :aria-pressed="viewMode === 'list'"
            :class="viewMode === 'list' ? 'bg-primary-600 text-white' : 'text-gray-700 hover:bg-gray-50'"
            @click="setViewMode('list')"
          >
            {{ t('explore.view.list') }}
          </button>
          <button
            class="px-3 py-1.5 text-sm min-h-11 md:min-h-0"
            :aria-pressed="viewMode === 'map'"
            :class="viewMode === 'map' ? 'bg-primary-600 text-white' : 'text-gray-700 hover:bg-gray-50'"
            @click="setViewMode('map')"
          >
            {{ t('explore.view.map') }}
          </button>
        </div>

        <button
          class="px-3 py-2 min-h-11 md:min-h-0 text-sm rounded-lg border border-gray-300 bg-white text-gray-700 hover:bg-gray-50"
          :disabled="offlineDownloading"
          @click="downloadForOffline"
        >
          {{ offlineDownloading ? t('explore.offline.downloading') : t('explore.offline.download') }}
        </button>

        <span v-if="hasOfflineBundleForCurrentQuery" class="text-xs text-gray-600" role="status">
          {{ t('explore.offline.ready') }}
        </span>
      </div>

      <!-- B1: top free-form tags as filter chips (city-scoped, published only) -->
      <div v-if="topTags.length" class="flex flex-wrap items-center gap-2">
        <span class="text-xs font-medium text-gray-500">{{ t('explore.filters.tags') }}</span>
        <button
          v-for="tag in topTags.slice(0, 12)"
          :key="tag.slug"
          type="button"
          class="hit-area px-2.5 py-1 text-xs rounded-full border transition"
          :aria-pressed="selectedTag === tag.slug"
          :class="selectedTag === tag.slug
            ? 'bg-primary-600 text-white border-primary-600'
            : 'bg-white text-gray-700 border-gray-300 hover:bg-gray-50'"
          @click="toggleTag(tag.slug)"
        >
          #{{ tag.name }} <span class="opacity-70">({{ tag.count }})</span>
        </button>
      </div>

      <p v-if="offlineDownloadError" class="text-sm text-red-600" role="alert">
        {{ offlineDownloadError }}
      </p>
    </div>

    <ErrorBanner :message="error" @retry="fetchItems" />

    <div v-if="loading" class="flex justify-center items-center py-12">
      <BaseSpinner class="h-8 w-8 text-primary-600" />
    </div>

    <EmptyState
      v-else-if="!error && items.length === 0"
      :title="t('common.noResults')"
    />

    <!-- C6: map presentation of the same filtered results -->
    <div v-else-if="!error && viewMode === 'map'" class="h-[65dvh] min-h-[320px] max-h-[720px]">
      <MapContainer
        :markers="mapMarkers"
        :details-label="t('home.map.viewDetails')"
        fit-to-markers
        @view-details="(m) => router.push({ name: 'heritage-detail', params: { id: m.id } })"
      />
    </div>

    <div v-else-if="!error" class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-5">
      <div v-for="item in items" :key="item.id" class="bg-white rounded-lg shadow hover:shadow-lg transition-shadow">
        <!-- The link covers image + title; the tag chips below are buttons of
             their own (never nested inside the link). -->
        <router-link :to="{ name: 'heritage-detail', params: { id: item.id } }" class="block rounded-t-lg">
          <img
            v-if="item.primary_image || item.images.length > 0"
            :src="item.primary_image || item.images[0]?.file"
            :alt="primaryImageAlt(item, t('a11y.altText.imageOf', { title: item.title }))"
            class="w-full h-40 object-cover rounded-t-lg bg-gray-100"
            loading="lazy"
            data-testid="item-card-image"
          />
          <div v-else class="w-full h-40 bg-gray-200 flex items-center justify-center rounded-t-lg">
             <span class="text-gray-400 text-4xl" aria-hidden="true">🏛️</span>
          </div>
          <h2 class="px-4 pt-4 text-lg font-semibold text-gray-900 mb-2">{{ item.title }}</h2>
        </router-link>
          <div class="px-4 pb-4">
            <div class="flex flex-wrap gap-2 text-xs">
              <!-- C1: city badge — only meaningful in the unscoped all-cities mode -->
              <span
                v-if="cityStore.isAllCities && item.city"
                class="px-2 py-1 rounded-full bg-secondary-100 text-secondary-800 font-medium"
              >
                {{ item.city.name }}
              </span>
              <!-- Heritage Type -->
              <span class="px-2 py-1 rounded-full bg-primary-100 text-primary-800 font-medium">
                {{ item.heritage_type.name }}
              </span>
              <!-- Heritage Category -->
              <span class="px-2 py-1 rounded-full bg-green-100 text-green-800 font-medium">
                {{ item.heritage_category.name }}
              </span>
              <!-- Resource Type (if available) -->
              <span v-if="getResourceType(item)" class="px-2 py-1 rounded-full bg-purple-100 text-purple-800 font-medium capitalize">
                {{ te(`lom.resource_type.${getResourceType(item)}`) ? t(`lom.resource_type.${getResourceType(item)}`) : getResourceType(item)?.replace(/_/g, ' ') }}
              </span>
              <!-- B1: free-form tags; clicking filters instead of navigating -->
              <button
                v-for="tag in (item.tags || []).slice(0, 3)"
                :key="tag"
                type="button"
                class="hit-area px-2 py-1 rounded-full bg-gray-100 text-gray-700 font-medium hover:bg-gray-200"
                :aria-pressed="selectedTag === tag"
                @click.prevent.stop="toggleTag(tag)"
              >
                #{{ tag }}
              </button>
            </div>
          </div>
      </div>
    </div>
  </div>
</template>
