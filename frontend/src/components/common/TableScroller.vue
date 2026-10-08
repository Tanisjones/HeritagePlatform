<script setup lang="ts">
import { useI18n } from 'vue-i18n'

/**
 * Horizontal-scroll container for data tables. On a phone a wide table
 * scrolls inside this box instead of being clipped (or widening the page).
 * Focusable so keyboard users can scroll it too.
 */
withDefaults(defineProps<{ label?: string }>(), { label: undefined })
const { t } = useI18n()
</script>

<template>
  <div
    class="overflow-x-auto overscroll-x-contain max-w-full focus:outline-none focus-visible:ring-2 focus-visible:ring-primary-500 rounded"
    role="region"
    tabindex="0"
    :aria-label="label || t('shell.scrollableTable')"
  >
    <slot />
  </div>
</template>
