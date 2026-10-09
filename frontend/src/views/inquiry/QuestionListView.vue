<script setup lang="ts">
/**
 * /:citySlug/preguntas — "Investigar": the city's research questions (public,
 * plus mine / my groups' when signed in), my own questions, and the published
 * data stories. Signed-in users in a concrete city can pose a new question.
 */
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { questionService, storyService } from '@/services/inquiry'
import { useAuthStore } from '@/stores/auth'
import { useCityStore } from '@/stores/city'
import { useCityPath } from '@/composables/useCityPath'
import { useResearchRole } from '@/composables/useResearchRole'
import { ALL_SEGMENT } from '@/router/cityContext'
import { extractApiError } from '@/utils/apiError'
import type { DataStory, ResearchQuestion } from '@/types/inquiry'
import QuestionForm from '@/components/inquiry/QuestionForm.vue'
import AppButton from '@/components/common/AppButton.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'

type Tab = 'all' | 'mine' | 'stories'

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const cityStore = useCityStore()
const { citySegment, cityPath, cityPathFor } = useCityPath()
const { canSeeTeamArea } = useResearchRole()

const tabs = computed<Tab[]>(() => (authStore.isAuthenticated ? ['all', 'mine', 'stories'] : ['all', 'stories']))
const initialTab = String(route.query.tab || 'all') as Tab
const tab = ref<Tab>(['all', 'mine', 'stories'].includes(initialTab) ? initialTab : 'all')

const questions = ref<ResearchQuestion[]>([])
const stories = ref<DataStory[]>([])
const count = ref(0)
const page = ref(1)
const loading = ref(false)
const loadingMore = ref(false)
const error = ref<string | null>(null)
/** "Load more" failed: the loaded list stays, with this note + retry. */
const moreError = ref<string | null>(null)
const creating = ref(false)

const concreteCity = computed(() => citySegment.value !== ALL_SEGMENT)
const cityName = computed(() => cityStore.activeCity?.name ?? '')
const hasMore = computed(() => (tab.value === 'stories' ? stories.value.length : questions.value.length) < count.value)

// Every request carries a token; switching tabs bumps it, so a late answer
// for the previous tab can't overwrite the list / shared `count`.
let requestSeq = 0

/** Fetch a page; false when a newer request superseded this one. */
async function fetchPage(p: number, seq: number): Promise<boolean> {
  const which = tab.value
  if (which === 'stories') {
    const res = await storyService.list({ page: p })
    if (seq !== requestSeq) return false
    stories.value = p === 1 ? res.results : [...stories.value, ...res.results]
    count.value = res.count
  } else {
    const res = await questionService.list({ mine: which === 'mine', page: p })
    if (seq !== requestSeq) return false
    questions.value = p === 1 ? res.results : [...questions.value, ...res.results]
    count.value = res.count
  }
  page.value = p
  return true
}

async function load() {
  const seq = ++requestSeq
  loading.value = true
  loadingMore.value = false
  error.value = null
  moreError.value = null
  try {
    await fetchPage(1, seq)
  } catch (err) {
    if (seq === requestSeq) error.value = extractApiError(err, t('inquiry.questions.loadError'))
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

async function more() {
  const seq = ++requestSeq
  loadingMore.value = true
  moreError.value = null
  try {
    await fetchPage(page.value + 1, seq)
  } catch (err) {
    if (seq === requestSeq) moreError.value = extractApiError(err, t('inquiry.questions.loadMoreError'))
  } finally {
    if (seq === requestSeq) loadingMore.value = false
  }
}

watch(tab, (value) => {
  void router.replace({ query: { ...route.query, tab: value === 'all' ? undefined : value } })
  void load()
})

function onCreated(q: ResearchQuestion) {
  creating.value = false
  void router.push(cityPathFor(q.city, `/preguntas/${q.id}`))
}

function startCreating() {
  if (!authStore.isAuthenticated) {
    void router.push({ path: '/login', query: { redirect: route.fullPath } })
    return
  }
  creating.value = true
}

const statusClass: Record<string, string> = {
  open: 'bg-green-100 text-green-800',
  answered: 'bg-blue-100 text-blue-800',
  archived: 'bg-gray-100 text-gray-700',
}

const formatDate = (iso?: string | null) => (iso ? new Date(iso).toLocaleDateString(locale.value, { dateStyle: 'medium' }) : '')

onMounted(load)
</script>

<template>
  <div class="mx-auto max-w-5xl px-4 py-6 sm:py-10 space-y-6">
    <header class="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 class="text-2xl sm:text-3xl font-bold text-gray-900">{{ t('inquiry.questions.title') }}</h1>
        <p class="text-gray-700">{{ cityName ? t('inquiry.questions.introCity', { city: cityName }) : t('inquiry.questions.intro') }}</p>
      </div>
      <AppButton v-if="!creating && concreteCity" class="min-h-11" @click="startCreating">{{ t('inquiry.questions.new') }}</AppButton>
    </header>

    <p v-if="!concreteCity" class="text-sm text-gray-600 bg-gray-50 border border-gray-200 rounded-lg px-3 py-2">
      {{ t('inquiry.questions.pickCity') }}
    </p>

    <section v-if="creating && concreteCity" class="rounded-lg bg-white p-4 sm:p-6 shadow-md" aria-labelledby="new-question-title">
      <h2 id="new-question-title" class="mb-1 text-xl font-semibold text-gray-900">{{ t('inquiry.questions.new') }}</h2>
      <p class="mb-4 text-sm text-gray-600">{{ t('inquiry.questions.newHelp') }}</p>
      <QuestionForm :city-slug="citySegment" @created="onCreated" @cancel="creating = false" />
    </section>

    <div class="flex flex-wrap gap-2" role="group" :aria-label="t('inquiry.questions.viewLabel')">
      <button
        v-for="key in tabs"
        :key="key"
        type="button"
        class="px-4 min-h-[44px] rounded-full text-sm font-medium border transition-colors"
        :class="tab === key ? 'bg-primary-600 text-white border-primary-600' : 'bg-white text-gray-700 border-gray-300 hover:bg-gray-50'"
        :aria-pressed="tab === key"
        @click="tab = key"
      >
        {{ t(`inquiry.questions.tabs.${key}`) }}
      </button>
    </div>

    <div v-if="loading" class="flex justify-center py-12" role="status">
      <BaseSpinner class="h-10 w-10 text-primary-600" />
      <span class="sr-only">{{ t('common.loading') }}</span>
    </div>
    <ErrorBanner v-else-if="error" :message="error" @retry="load" />

    <template v-else-if="tab === 'stories'">
      <EmptyState v-if="!stories.length" :title="t('inquiry.stories.emptyTitle')" :description="t('inquiry.stories.emptyHint')" />
      <ul v-else class="grid grid-cols-1 gap-4 md:grid-cols-2">
        <li v-for="s in stories" :key="s.id">
          <RouterLink :to="cityPathFor(s.city, `/historias/${s.id}`)" class="block h-full rounded-lg bg-white p-5 shadow-md hover:shadow-lg transition-shadow focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary-600">
            <div class="mb-2 flex flex-wrap gap-2 text-xs">
              <span class="rounded-full px-2 py-0.5" :class="s.status === 'published' ? 'bg-green-100 text-green-800' : 'bg-gray-100 text-gray-700'">{{ t(`inquiry.story.status.${s.status}`) }}</span>
              <span v-if="citySegment === 'all'" class="rounded-full bg-primary-50 px-2 py-0.5 text-primary-800">{{ s.city }}</span>
            </div>
            <h2 class="text-lg font-semibold text-gray-900">{{ s.title }}</h2>
            <p v-if="s.summary" class="mt-1 line-clamp-3 text-sm text-gray-600">{{ s.summary }}</p>
            <p class="mt-2 text-xs text-gray-500">{{ t('inquiry.byAuthor', { name: s.author.name }) }}<template v-if="s.published_at"> · {{ formatDate(s.published_at) }}</template></p>
          </RouterLink>
        </li>
      </ul>
    </template>

    <template v-else>
      <EmptyState
        v-if="!questions.length"
        :title="tab === 'mine' ? t('inquiry.questions.emptyMine') : t('inquiry.questions.emptyTitle')"
        :description="t('inquiry.questions.emptyHint')"
      />
      <ul v-else class="grid grid-cols-1 gap-4 md:grid-cols-2">
        <li v-for="q in questions" :key="q.id">
          <RouterLink :to="cityPathFor(q.city, `/preguntas/${q.id}`)" class="block h-full rounded-lg bg-white p-5 shadow-md hover:shadow-lg transition-shadow focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary-600">
            <div class="mb-2 flex flex-wrap gap-2 text-xs">
              <span class="rounded-full px-2 py-0.5 font-medium" :class="statusClass[q.status]">{{ t(`inquiry.questions.status.${q.status}`) }}</span>
              <span v-if="q.visibility !== 'public'" class="rounded-full bg-gray-100 px-2 py-0.5 text-gray-700">{{ t(`inquiry.visibility.${q.visibility}`) }}</span>
              <span v-if="q.compare_cities.length" class="rounded-full bg-secondary-50 px-2 py-0.5 text-secondary-800">{{ t('inquiry.questions.comparative') }}</span>
            </div>
            <h2 class="text-lg font-semibold text-gray-900">{{ q.title }}</h2>
            <p v-if="q.description" class="mt-1 line-clamp-2 text-sm text-gray-600">{{ q.description }}</p>
            <p class="mt-2 text-xs text-gray-500">
              {{ t('inquiry.questions.counts', { viz: q.visualization_count, stories: q.story_count }) }} · {{ t('inquiry.byAuthor', { name: q.author.name }) }}
            </p>
          </RouterLink>
        </li>
      </ul>
    </template>

    <div v-if="!loading && !error && hasMore" class="flex flex-col items-center gap-2">
      <p v-if="moreError" class="text-sm text-red-700" role="alert" data-testid="load-more-error">{{ moreError }}</p>
      <AppButton variant="ghost" :loading="loadingMore" @click="more">{{ moreError ? t('common.retry') : t('inquiry.loadMore') }}</AppButton>
    </div>

    <nav class="flex flex-wrap gap-x-6 gap-y-1 text-sm" :aria-label="t('inquiry.questions.related')">
      <RouterLink v-if="authStore.isAuthenticated && concreteCity" :to="cityPath('/historias/nueva')" class="inline-flex min-h-11 items-center text-primary-700 underline">
        {{ t('inquiry.stories.new') }}
      </RouterLink>
      <RouterLink to="/estudios" class="inline-flex min-h-11 items-center text-primary-700 underline">{{ t('inquiry.questions.myStudies') }}</RouterLink>
      <RouterLink v-if="canSeeTeamArea" to="/investigar" class="inline-flex min-h-11 items-center text-primary-700 underline">{{ t('inquiry.questions.teamArea') }}</RouterLink>
    </nav>
  </div>
</template>
