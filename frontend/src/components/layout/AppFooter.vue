<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useCityStore } from '@/stores/city'
import { usePrivacyPolicy } from '@/services/privacy'
import { useNav } from './useNav'

/**
 * Site footer. On md+ the full footer (about, quick links from navItems.ts,
 * the city); on phones — where the bottom tab bar is the navigation — only
 * the legal row. The legal row (Privacidad · Licencias · Accesibilidad ·
 * Contacto) is on every page: the contact address comes from the privacy
 * policy's data controller (GET /legal/privacy/, fetched once and shared with
 * /privacidad); without it the "Contacto" link is simply not shown.
 */
const { t } = useI18n()
const cityStore = useCityStore()
const { primary, noCityContext } = useNav()
const { policy, load } = usePrivacyPolicy()
const currentYear = new Date().getFullYear()

onMounted(() => void load())

// "Riobamba, Chimborazo, Ecuador"-style line for the city being browsed.
const addressLine = computed(() => {
  const city = cityStore.activeCity
  if (noCityContext.value || !city) return null
  return [city.name, city.region, city.country_name].filter(Boolean).join(', ')
})

const contactHref = computed(() => {
  const email = policy.value?.controller?.contact_email
  return email ? `mailto:${email}` : null
})

const linkClass = 'inline-flex items-center min-h-11 text-gray-200 underline-offset-2 hover:text-white hover:underline'
</script>

<template>
  <footer class="hp-on-dark bg-gray-800 text-white mt-auto" data-testid="app-footer">
    <div class="container mx-auto px-4 py-6 md:py-8">
      <div class="hidden md:grid grid-cols-3 gap-8">
        <div>
          <h2 class="font-display font-bold text-lg mb-3">{{ t('common.brand') }}</h2>
          <p class="text-gray-300 text-sm">
            {{ t('footer.description') }}
          </p>
        </div>

        <nav :aria-label="t('footer.quickLinks')">
          <h2 class="font-semibold text-lg mb-3">{{ t('footer.quickLinks') }}</h2>
          <ul class="grid grid-cols-2 gap-x-6 text-sm">
            <li v-for="link in primary" :key="link.id">
              <RouterLink :to="link.to" :class="linkClass">
                {{ t(link.labelKey) }}
              </RouterLink>
            </li>
            <li>
              <RouterLink to="/" :class="linkClass">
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

      <div class="md:border-t md:border-gray-700 md:mt-8 md:pt-4 flex flex-col md:flex-row md:items-center md:justify-between gap-2 text-sm">
        <nav :aria-label="t('legal.footerNav')">
          <ul class="flex flex-wrap gap-x-5" data-testid="legal-links">
            <li><RouterLink to="/privacidad" :class="linkClass">{{ t('legal.privacy') }}</RouterLink></li>
            <li><RouterLink to="/licencias" :class="linkClass">{{ t('legal.licensesLink') }}</RouterLink></li>
            <li><RouterLink to="/accesibilidad" :class="linkClass">{{ t('legal.accessibilityLink') }}</RouterLink></li>
            <li v-if="contactHref"><a :href="contactHref" :class="linkClass">{{ t('legal.contact') }}</a></li>
          </ul>
        </nav>
        <p class="text-gray-300">{{ t('footer.copyright', { year: currentYear, brand: t('common.brand') }) }} {{ t('footer.rights') }}</p>
      </div>
    </div>
  </footer>
</template>
