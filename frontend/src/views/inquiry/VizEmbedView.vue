<script setup lang="ts">
/**
 * /embed/viz/:id — a public visualization for third-party pages (iframe).
 * Outside the city shell and WITHOUT the app chrome (meta.bare): title,
 * the chart + its data table, and the source attribution linking back.
 * nginx allows framing only of /embed/viz/<uuid>; App.vue makes no app-level
 * calls here. A missing / non-public visualization reads "no disponible",
 * with no retry (retrying a 404 cannot help).
 */
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { questionService } from '@/services/inquiry'
import type { Visualization } from '@/types/inquiry'
import VizRenderer from '@/components/inquiry/VizRenderer.vue'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const id = computed(() => String(route.params.id))
const viz = ref<Visualization | null>(null)
const unavailable = ref(false)
/** The visualization's question, linked only once it is known to be public. */
const publicQuestion = ref<string | null>(null)

async function onLoaded(v: Visualization) {
  viz.value = v
  publicQuestion.value = null
  if (!v.question) return
  const questionId = v.question
  try {
    const q = await questionService.get(questionId)
    if (viz.value?.question === questionId && q.visibility === 'public') publicQuestion.value = questionId
  } catch {
    /* not visible to this viewer: link to the city instead */
  }
}

function onFailed(status: number | null) {
  if (status === 404 || status === 403) unavailable.value = true
}

const sourceHref = computed(() => {
  const v = viz.value
  if (!v) return window.location.origin
  const path = publicQuestion.value ? `/${v.city}/preguntas/${publicQuestion.value}` : `/${v.city}`
  return new URL(router.resolve(path).href, window.location.origin).toString()
})
</script>

<template>
  <div v-if="unavailable" class="min-h-dvh bg-white px-3 py-3 sm:px-4" data-testid="viz-embed-unavailable">
    <p class="text-sm text-gray-700">{{ t('inquiry.embed.unavailable') }}</p>
  </div>
  <div v-else class="min-h-dvh bg-white px-3 py-3 sm:px-4 space-y-3" data-testid="viz-embed">
    <h1 class="text-lg sm:text-xl font-semibold text-gray-900 font-sans">{{ viz?.title || t('inquiry.embed.title') }}</h1>
    <VizRenderer :visualization-id="id" new-tab @loaded="onLoaded" @failed="onFailed" />
    <p v-if="viz?.description" class="text-sm text-gray-700 whitespace-pre-line">{{ viz.description }}</p>
    <p class="text-xs text-gray-600 border-t border-gray-100 pt-2">
      {{ t('inquiry.embed.source') }}
      <a :href="sourceHref" target="_blank" rel="noopener" class="text-primary-700 underline" data-testid="viz-embed-source">{{ t('common.brand') }}</a>
      <template v-if="viz"> · {{ t('inquiry.byAuthor', { name: viz.author.name }) }}</template>
    </p>
  </div>
</template>
