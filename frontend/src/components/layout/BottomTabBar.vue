<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'
import NavIcon from './NavIcon.vue'
import { useNav } from './useNav'

/**
 * Mobile bottom tab bar (< md). Entries come from navItems.ts (`tabBar` +
 * the "Yo" hub), so it cannot drift from the desktop header. The `action`
 * entry (Aportar) renders as the raised centre button. App.vue decides when
 * the bar is shown (route meta `hideTabBar`) and reserves room for it.
 */
const { t } = useI18n()
const { tabs, isActive } = useNav()
</script>

<template>
  <nav
    class="md:hidden fixed inset-x-0 bottom-0 z-40 bg-white/95 backdrop-blur border-t border-gray-200 pb-[env(safe-area-inset-bottom)]"
    :aria-label="t('nav.tabBar')"
  >
    <ul class="flex items-stretch justify-around h-16">
      <li v-for="item in tabs" :key="item.id" class="flex-1 min-w-0">
        <RouterLink
          :to="item.to"
          class="h-full min-h-11 flex flex-col items-center justify-center gap-0.5 px-1 text-[11px] font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary-600"
          :class="isActive(item) ? 'text-primary-700' : 'text-gray-600 hover:text-gray-900'"
          :aria-current="isActive(item) ? 'page' : undefined"
        >
          <span
            v-if="item.action"
            class="flex h-11 w-11 -mt-5 items-center justify-center rounded-full bg-primary-600 text-white shadow-lg ring-4 ring-white"
          >
            <NavIcon :name="item.icon" class="h-6 w-6" />
          </span>
          <NavIcon v-else :name="item.icon" class="h-6 w-6" />
          <span class="truncate max-w-full">{{ t(item.labelKey) }}</span>
        </RouterLink>
      </li>
    </ul>
  </nav>
</template>
