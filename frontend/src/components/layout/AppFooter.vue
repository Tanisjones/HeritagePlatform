<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useCityStore } from '@/stores/city'
import { useNav } from './useNav'

/**
 * Desktop footer (md+; phones get the bottom tab bar instead). Links come
 * from navItems.ts, so it only ever points at routes that exist.
 */
const { t } = useI18n()
const cityStore = useCityStore()
const { primary, noCityContext } = useNav()
const currentYear = new Date().getFullYear()

// "Riobamba, Chimborazo, Ecuador"-style line for the city being browsed.
const addressLine = computed(() => {
  const city = cityStore.activeCity
  if (noCityContext.value || !city) return null
  return [city.name, city.region, city.country_name].filter(Boolean).join(', ')
})
</script>

<template>
  <footer class="hidden md:block bg-gray-800 text-white mt-auto">
    <div class="container mx-auto px-4 py-8">
      <div class="grid grid-cols-3 gap-8">
        <div>
          <h2 class="font-display font-bold text-lg mb-3">{{ t('common.brand') }}</h2>
          <p class="text-gray-300 text-sm">
            {{ t('footer.description') }}
          </p>
        </div>

        <nav :aria-label="t('footer.quickLinks')">
          <h2 class="font-semibold text-lg mb-3">{{ t('footer.quickLinks') }}</h2>
          <ul class="grid grid-cols-2 gap-x-6 gap-y-2 text-sm">
            <li v-for="link in primary" :key="link.id">
              <RouterLink :to="link.to" class="text-gray-300 hover:text-white transition-colors">
                {{ t(link.labelKey) }}
              </RouterLink>
            </li>
            <li>
              <RouterLink to="/" class="text-gray-300 hover:text-white transition-colors">
                {{ t('footer.allCities') }}
              </RouterLink>
            </li>
          </ul>
        </nav>

        <div v-if="addressLine">
          <h2 class="font-semibold text-lg mb-3">{{ t('footer.cityTitle') }}</h2>
          <p class="text-gray-300 text-sm">{{ addressLine }}</p>
        </div>
      </div>

      <div class="border-t border-gray-700 mt-8 pt-6 text-center text-sm text-gray-400">
        <p>{{ t('footer.copyright', { year: currentYear, brand: t('common.brand') }) }} {{ t('footer.rights') }}</p>
      </div>
    </div>
  </footer>
</template>
