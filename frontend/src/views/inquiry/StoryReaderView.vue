<script setup lang="ts">
/**
 * /:citySlug/historias/:id — the data-story reader. Text blocks are the
 * server's sanitized HTML (the ONLY v-html here); visualization blocks render
 * live through VizRenderer. The author also gets edit / publish / "convertir
 * en unidad".
 */
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { storyService } from '@/services/inquiry'
import { useCityPath } from '@/composables/useCityPath'
import { extractApiError } from '@/utils/apiError'
import type { DataStory } from '@/types/inquiry'
import VizRenderer from '@/components/inquiry/VizRenderer.vue'
import StoryActions from '@/components/inquiry/StoryActions.vue'
import AiBadge from '@/components/ai/AiBadge.vue'
import LicenseBadge from '@/components/common/LicenseBadge.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'

const route = useRoute()
const { t, locale } = useI18n()
const { cityPathFor } = useCityPath()

const story = ref<DataStory | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const notFound = ref(false)

const id = computed(() => String(route.params.id))
const publishedAt = computed(() =>
  story.value?.published_at ? new Date(story.value.published_at).toLocaleDateString(locale.value, { dateStyle: 'long' }) : '',
)

async function load() {
  loading.value = true
  error.value = null
  notFound.value = false
  try {
    story.value = await storyService.get(id.value)
  } catch (err) {
    if ((err as { response?: { status?: number } })?.response?.status === 404) notFound.value = true
    else error.value = extractApiError(err, t('inquiry.story.loadError'))
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="mx-auto max-w-3xl px-4 py-6 sm:py-10">
    <div v-if="loading" class="flex justify-center py-12" role="status">
      <BaseSpinner class="h-10 w-10 text-primary-600" />
      <span class="sr-only">{{ t('common.loading') }}</span>
    </div>
    <EmptyState v-else-if="notFound" :title="t('inquiry.story.notFound')" :description="t('inquiry.story.notFoundHint')" />
    <ErrorBanner v-else-if="error" :message="error" @retry="load" />

    <article v-else-if="story" class="space-y-6" aria-labelledby="story-title">
      <header class="space-y-3">
        <RouterLink
          v-if="story.question"
          :to="cityPathFor(story.city, `/preguntas/${story.question}`)"
          class="inline-flex items-center text-sm text-primary-700 hover:underline min-h-[44px]"
        >
          ← {{ t('inquiry.story.toQuestion') }}
        </RouterLink>
        <p v-if="story.status !== 'published'" class="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900" role="status">
          {{ t('inquiry.story.draftNotice') }}
        </p>
        <h1 id="story-title" class="text-3xl sm:text-4xl font-display font-bold text-gray-900">{{ story.title }}</h1>
        <p v-if="story.summary" class="text-lg text-gray-700">{{ story.summary }}</p>
        <p class="text-sm text-gray-500">
          {{ t('inquiry.byAuthor', { name: story.author.name }) }}<template v-if="publishedAt"> · {{ publishedAt }}</template>
        </p>
        <div v-if="story.is_mine" class="space-y-3 rounded-lg border border-gray-200 bg-white p-3">
          <RouterLink :to="cityPathFor(story.city, `/historias/${story.id}/editar`)" class="inline-flex items-center text-sm font-medium text-primary-700 underline min-h-[44px]">
            {{ t('inquiry.story.edit') }}
          </RouterLink>
          <StoryActions :story="story" @updated="(s) => (story = s)" />
          <RouterLink v-if="story.lesson" :to="{ name: 'lesson-plan-edit', params: { id: story.lesson } }" class="inline-flex items-center text-sm text-primary-700 underline min-h-[44px]">
            {{ t('inquiry.story.openUnit') }}
          </RouterLink>
        </div>
      </header>

      <template v-for="(block, i) in story.blocks" :key="i">
        <!-- sanitized server-side (nh3) — the ONLY v-html in this view -->
        <div v-if="block.type === 'text'" class="prose max-w-none text-gray-800 space-y-3 leading-relaxed" v-html="block.html"></div>
        <figure v-else class="space-y-2 rounded-xl border border-gray-200 bg-white p-4">
          <template v-if="story.visualizations?.[block.visualization]">
            <div class="flex flex-wrap items-center gap-2">
              <h2 class="text-lg font-semibold text-gray-900">{{ story.visualizations[block.visualization]!.title }}</h2>
              <AiBadge v-if="story.visualizations[block.visualization]!.ai_assisted" size="xs" />
            </div>
            <VizRenderer
              :visualization-id="block.visualization"
              :title="story.visualizations[block.visualization]!.title"
              :city-slug="story.visualizations[block.visualization]!.city"
            />
          </template>
          <p v-else class="text-sm text-gray-600">{{ t('inquiry.story.vizUnavailable') }}</p>
          <figcaption v-if="block.caption" class="text-sm text-gray-700">{{ block.caption }}</figcaption>
        </figure>
      </template>

      <footer class="border-t border-gray-200 pt-4 text-sm text-gray-600 space-y-1">
        <LicenseBadge :license="story.license" :attribution="story.author.name" />
      </footer>
    </article>
  </div>
</template>
