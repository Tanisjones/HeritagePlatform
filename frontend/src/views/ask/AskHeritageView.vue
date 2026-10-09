<script setup lang="ts">
/**
 * /<city>/preguntale — "Pregúntale al patrimonio" as a full page (V3 Fase 3).
 * A child of the city shell (meta.cityScope 'generic'; the /all mode is
 * refused by the router: the guide needs one city's catalogue).
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useCityStore } from '@/stores/city'
import { useCityPath } from '@/composables/useCityPath'
import AskHeritageChat from '@/components/ask/AskHeritageChat.vue'
import AiBadge from '@/components/ai/AiBadge.vue'

const { t } = useI18n()
const cityStore = useCityStore()
const { citySegment, cityPath } = useCityPath()

const cityName = computed(
  () => cityStore.cities.find((c) => c.slug === citySegment.value)?.name ?? citySegment.value,
)
</script>

<template>
  <div class="mx-auto flex max-w-3xl flex-col px-4 py-6 sm:py-8">
    <RouterLink :to="cityPath()" class="inline-flex min-h-11 items-center text-sm text-primary-700 hover:underline">
      ← {{ t('ask.backToCity', { city: cityName }) }}
    </RouterLink>
    <header class="mb-4">
      <h1 class="flex flex-wrap items-center gap-2 font-display text-2xl font-bold text-gray-900 sm:text-3xl">
        {{ t('ask.title') }} <AiBadge />
      </h1>
      <p class="mt-1 max-w-2xl text-gray-600">{{ t('ask.subtitle', { city: cityName }) }}</p>
    </header>
    <!-- Keyed by city: a city switch is a new conversation (and aborts the old stream). -->
    <AskHeritageChat :key="citySegment" :city-slug="citySegment" :city-name="cityName" />
  </div>
</template>
