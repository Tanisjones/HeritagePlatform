<script setup lang="ts">
/**
 * /embed/viz/:id — a public visualization for third-party pages (iframe).
 * Outside the city shell and WITHOUT the app chrome (meta.bare): title,
 * the chart + its data table, and the source attribution linking back.
 * nginx allows framing only under /embed/.
 */
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import type { Visualization } from '@/types/inquiry'
import VizRenderer from '@/components/inquiry/VizRenderer.vue'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const id = computed(() => String(route.params.id))
const viz = ref<Visualization | null>(null)

const sourceHref = computed(() => {
  const v = viz.value
  if (!v) return window.location.origin
  const path = v.question ? `/${v.city}/preguntas/${v.question}` : `/${v.city}`
  return new URL(router.resolve(path).href, window.location.origin).toString()
})
</script>

<template>
  <div class="min-h-dvh bg-white px-3 py-3 sm:px-4 space-y-3" data-testid="viz-embed">
    <h1 class="text-lg sm:text-xl font-semibold text-gray-900 font-sans">{{ viz?.title || t('inquiry.embed.title') }}</h1>
    <VizRenderer :visualization-id="id" new-tab @loaded="(v) => (viz = v)" />
    <p v-if="viz?.description" class="text-sm text-gray-700 whitespace-pre-line">{{ viz.description }}</p>
    <p class="text-xs text-gray-600 border-t border-gray-100 pt-2">
      {{ t('inquiry.embed.source') }}
      <a :href="sourceHref" target="_blank" rel="noopener" class="text-primary-700 underline">{{ t('common.brand') }}</a>
      <template v-if="viz"> · {{ t('inquiry.byAuthor', { name: viz.author.name }) }}</template>
    </p>
  </div>
</template>
