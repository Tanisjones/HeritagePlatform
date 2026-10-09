<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, RouterView } from 'vue-router'
import { useI18n } from 'vue-i18n'
import NavIcon from '@/components/layout/NavIcon.vue'
import { useNav } from '@/components/layout/useNav'

/**
 * "Yo" — the account hub. One page with three tabs that used to be three
 * overlapping pages: Actividad (/dashboard), Logros (/dashboard/achievements,
 * was /progress) and Perfil (/dashboard/profile, was /profile). Each tab is a
 * child route rendering the original view, so the route names other code
 * links to ('dashboard', 'my-progress', 'profile') keep working, and the old
 * paths redirect here (router/index.ts).
 *
 * On phones, where there is no account dropdown, the hub also lists the other
 * account/management entries from navItems.ts.
 */
const { t } = useI18n()
const { account, isActive } = useNav()

const tabs = computed(() => account.value.filter((item) => item.group === 'personal'))
const shortcutGroups = computed(() => {
  const groups: Record<string, typeof account.value> = {}
  for (const item of account.value) {
    if (item.group === 'personal') continue
    ;(groups[item.group ?? 'content'] ??= []).push(item)
  }
  return Object.values(groups)
})
</script>

<template>
  <div class="container mx-auto px-4 py-6 md:py-8 max-w-6xl">
    <h1 class="text-2xl md:text-3xl font-display font-bold text-gray-900">{{ t('account.title') }}</h1>

    <nav class="mt-4 mb-6 border-b border-gray-200 -mx-4 px-4 overflow-x-auto" :aria-label="t('account.tabsLabel')">
      <ul class="flex gap-1 min-w-max">
        <li v-for="tab in tabs" :key="tab.id">
          <RouterLink
            :to="tab.to"
            class="inline-flex items-center gap-1.5 sm:gap-2 min-h-11 px-2 sm:px-3 md:px-4 border-b-2 -mb-px font-medium whitespace-nowrap transition-colors"
            :class="isActive(tab)
              ? 'border-primary-600 text-primary-700'
              : 'border-transparent text-gray-600 hover:text-gray-900 hover:border-gray-300'"
            :aria-current="isActive(tab) ? 'page' : undefined"
          >
            <NavIcon :name="tab.icon" class="h-5 w-5" />
            {{ t(tab.labelKey) }}
          </RouterLink>
        </li>
      </ul>
    </nav>

    <RouterView />

    <!-- Phones: the rest of the account menu (desktop has the header dropdown) -->
    <section v-if="shortcutGroups.length" class="md:hidden mt-8">
      <h2 class="text-lg font-bold text-gray-900 mb-3">{{ t('account.shortcuts') }}</h2>
      <div class="space-y-3">
        <ul
          v-for="(group, gi) in shortcutGroups"
          :key="gi"
          class="bg-white rounded-xl border border-gray-200 divide-y divide-gray-100 overflow-hidden"
        >
          <li v-for="link in group" :key="link.id">
            <RouterLink
              :to="link.to"
              class="flex items-center gap-3 px-4 min-h-12 text-gray-800 font-medium hover:bg-gray-50"
            >
              <NavIcon :name="link.icon" class="h-5 w-5 text-gray-400" />
              <span class="flex-1">{{ t(link.labelKey) }}</span>
              <svg class="h-4 w-4 text-gray-400" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true">
                <path stroke-linecap="round" stroke-linejoin="round" d="M9 5l7 7-7 7" />
              </svg>
            </RouterLink>
          </li>
        </ul>
      </div>
    </section>
  </div>
</template>
