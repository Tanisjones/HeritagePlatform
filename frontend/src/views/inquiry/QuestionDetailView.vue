<script setup lang="ts">
/**
 * /:citySlug/preguntas/:id — a research question with its visualizations
 * (rendered live) and published stories. The author can add visualizations
 * (builder), ask the research assistant (AI, when allowed and available) and
 * start a data story.
 */
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { questionService, storyService, visualizationService } from '@/services/inquiry'
import { useAuthStore } from '@/stores/auth'
import { useCityStore } from '@/stores/city'
import { useCityPath } from '@/composables/useCityPath'
import { useInquiryAi } from '@/composables/useInquiryAi'
import { extractApiError } from '@/utils/apiError'
import type { DataStory, InquirySpec, QuestionStatus, ResearchQuestion, Visualization } from '@/types/inquiry'
import VizBuilder from '@/components/inquiry/VizBuilder.vue'
import VizCard from '@/components/inquiry/VizCard.vue'
import ResearchAssistBox from '@/components/inquiry/ResearchAssistBox.vue'
import AppButton from '@/components/common/AppButton.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'

const route = useRoute()
const { t } = useI18n()
const authStore = useAuthStore()
const cityStore = useCityStore()
const { cityPathFor } = useCityPath()
const ai = useInquiryAi()

const id = computed(() => String(route.params.id))
const question = ref<ResearchQuestion | null>(null)
const visualizations = ref<Visualization[]>([])
const stories = ref<DataStory[]>([])
const loading = ref(true)
const error = ref<string | null>(null)
const notFound = ref(false)
const vizError = ref<string | null>(null)

const builderOpen = ref(false)
const builderKey = ref(0)
const proposal = ref<{ spec: InquirySpec; title: string; rationale: string; aiToken?: string | null } | null>(null)
const statusSaving = ref(false)
const statusError = ref<string | null>(null)

const mine = computed(() => !!question.value?.is_mine)
const cityName = (slug: string) => cityStore.cities.find((c) => c.slug === slug)?.name ?? slug

async function loadRelated() {
  vizError.value = null
  // The question's OWN city (`?city=` wins over X-City): a cross-city deep
  // link (/otra-ciudad/preguntas/<id>) would otherwise filter them all out.
  const city = question.value?.city ?? null
  try {
    const [v, s] = await Promise.all([
      visualizationService.listAll({ question: id.value, city }),
      storyService.list({ question: id.value, city }),
    ])
    visualizations.value = v
    stories.value = s.results
  } catch (err) {
    vizError.value = extractApiError(err, t('inquiry.questions.relatedError'))
  }
}

async function load() {
  loading.value = true
  error.value = null
  notFound.value = false
  try {
    question.value = await questionService.get(id.value)
    await loadRelated()
  } catch (err) {
    const status = (err as { response?: { status?: number } })?.response?.status
    if (status === 404) notFound.value = true
    else error.value = extractApiError(err, t('inquiry.questions.loadOneError'))
  } finally {
    loading.value = false
  }
}

function openBuilder(p: typeof proposal.value = null) {
  proposal.value = p
  builderKey.value++
  builderOpen.value = true
}

function onSaved(viz: Visualization) {
  builderOpen.value = false
  proposal.value = null
  visualizations.value = [viz, ...visualizations.value]
  if (question.value) question.value.visualization_count++
}

function onChanged(viz: Visualization) {
  visualizations.value = visualizations.value.map((v) => (v.id === viz.id ? viz : v))
}

function onRemoved(vizId: string) {
  visualizations.value = visualizations.value.filter((v) => v.id !== vizId)
}

async function setStatus(status: QuestionStatus) {
  if (!question.value) return
  statusSaving.value = true
  statusError.value = null
  try {
    question.value = await questionService.update(question.value.id, { status })
  } catch (err) {
    statusError.value = extractApiError(err, t('inquiry.questions.updateError'))
  } finally {
    statusSaving.value = false
  }
}

onMounted(() => {
  void load()
  void ai.refresh()
})
</script>

<template>
  <div class="mx-auto max-w-4xl px-4 py-6 sm:py-10 space-y-6">
    <RouterLink :to="cityPathFor(question?.city ?? null, '/preguntas')" class="inline-flex items-center text-sm text-primary-700 hover:underline min-h-[44px]">
      ← {{ t('inquiry.questions.back') }}
    </RouterLink>

    <div v-if="loading" class="flex justify-center py-12" role="status">
      <BaseSpinner class="h-10 w-10 text-primary-600" />
      <span class="sr-only">{{ t('common.loading') }}</span>
    </div>
    <EmptyState v-else-if="notFound" :title="t('inquiry.questions.notFound')" :description="t('inquiry.questions.notFoundHint')" />
    <ErrorBanner v-else-if="error" :message="error" @retry="load" />

    <template v-else-if="question">
      <header class="space-y-2">
        <div class="flex flex-wrap gap-2 text-xs">
          <span class="rounded-full bg-gray-100 px-2 py-0.5 text-gray-700">{{ t(`inquiry.questions.status.${question.status}`) }}</span>
          <span class="rounded-full bg-gray-100 px-2 py-0.5 text-gray-700">{{ t(`inquiry.visibility.${question.visibility}`) }}</span>
        </div>
        <h1 class="text-2xl sm:text-3xl font-bold text-gray-900">{{ question.title }}</h1>
        <p v-if="question.description" class="text-gray-700 whitespace-pre-line">{{ question.description }}</p>
        <p class="text-sm text-gray-500">
          {{ t('inquiry.byAuthor', { name: question.author.name }) }} · {{ cityName(question.city) }}
          <template v-if="question.compare_cities.length">
            · {{ t('inquiry.questions.comparedWith', { cities: question.compare_cities.map(cityName).join(', ') }) }}
          </template>
        </p>
        <div v-if="mine" class="flex flex-wrap items-center gap-2 pt-1">
          <label for="question-status" class="text-sm text-gray-700">{{ t('inquiry.questions.statusLabel') }}</label>
          <select
            id="question-status"
            :value="question.status"
            :disabled="statusSaving"
            class="px-3 py-1.5 border border-gray-300 rounded-lg min-h-[44px] bg-white text-sm"
            @change="setStatus(($event.target as HTMLSelectElement).value as QuestionStatus)"
          >
            <option v-for="s in ['open', 'answered', 'archived']" :key="s" :value="s">{{ t(`inquiry.questions.status.${s}`) }}</option>
          </select>
          <ErrorBanner :message="statusError" :retryable="false" dense />
        </div>
      </header>

      <!-- author tools -->
      <section v-if="mine" class="space-y-4" :aria-label="t('inquiry.questions.tools')">
        <ResearchAssistBox
          v-if="ai.show.value && !builderOpen"
          :question="question.title"
          :city-slug="question.city"
          @use="openBuilder"
        />
        <div v-if="!builderOpen" class="flex flex-wrap gap-2">
          <AppButton @click="openBuilder()">{{ t('inquiry.questions.addViz') }}</AppButton>
          <RouterLink
            :to="{ path: cityPathFor(question.city, '/historias/nueva'), query: { question: question.id } }"
            class="inline-flex items-center justify-center px-4 rounded-lg border border-gray-300 text-gray-800 font-medium min-h-[40px] hover:bg-gray-50"
          >
            {{ t('inquiry.stories.new') }}
          </RouterLink>
        </div>
        <VizBuilder
          v-else
          :key="builderKey"
          :city-slug="question.city"
          :question="question"
          :initial-spec="proposal?.spec ?? null"
          :initial-title="proposal?.title ?? ''"
          :initial-description="proposal?.rationale ?? ''"
          :ai-token="proposal?.aiToken ?? null"
          @saved="onSaved"
          @cancel="builderOpen = false"
        />
      </section>
      <p v-else-if="!authStore.isAuthenticated" class="text-sm text-gray-600">
        <RouterLink :to="{ path: '/login', query: { redirect: route.fullPath } }" class="inline-flex items-center min-h-11 text-primary-700 underline">{{ t('inquiry.questions.loginToContribute') }}</RouterLink>
      </p>
      <p v-else class="text-sm">
        <RouterLink
          :to="{ path: cityPathFor(question.city, '/historias/nueva'), query: question.visibility === 'public' ? { question: question.id } : {} }"
          class="inline-flex items-center min-h-11 text-primary-700 underline"
        >
          {{ t('inquiry.stories.newFromQuestion') }}
        </RouterLink>
      </p>

      <ErrorBanner :message="vizError" @retry="loadRelated" />

      <section class="space-y-4" aria-labelledby="q-viz-h">
        <h2 id="q-viz-h" class="text-xl font-semibold text-gray-900">{{ t('inquiry.questions.visualizations') }}</h2>
        <EmptyState v-if="!visualizations.length" compact :title="t('inquiry.questions.noViz')" :description="mine ? t('inquiry.questions.noVizMine') : undefined" />
        <VizCard v-for="v in visualizations" :key="v.id" :visualization="v" @changed="onChanged" @removed="onRemoved" />
      </section>

      <section class="space-y-3" aria-labelledby="q-stories-h">
        <h2 id="q-stories-h" class="text-xl font-semibold text-gray-900">{{ t('inquiry.questions.stories') }}</h2>
        <p v-if="!stories.length" class="text-sm text-gray-600">{{ t('inquiry.questions.noStories') }}</p>
        <ul v-else class="space-y-2">
          <li v-for="s in stories" :key="s.id">
            <RouterLink :to="cityPathFor(s.city, `/historias/${s.id}`)" class="block rounded-lg bg-white border border-gray-200 p-4 hover:shadow-md transition-shadow">
              <span class="font-semibold text-gray-900">{{ s.title }}</span>
              <span v-if="s.status !== 'published'" class="ml-2 rounded-full bg-gray-100 px-2 py-0.5 text-xs text-gray-700">{{ t(`inquiry.story.status.${s.status}`) }}</span>
              <p v-if="s.summary" class="mt-1 line-clamp-2 text-sm text-gray-600">{{ s.summary }}</p>
            </RouterLink>
          </li>
        </ul>
      </section>
    </template>
  </div>
</template>
