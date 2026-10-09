<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

/**
 * Connectivity banner for the app shell. The service worker keeps cached
 * pages, API reads and tiles working offline and queues contribution POSTs,
 * so this only tells people why things may be stale or pending.
 */
const { t } = useI18n()
const online = ref(typeof navigator === 'undefined' ? true : navigator.onLine !== false)
const update = () => {
  online.value = navigator.onLine !== false
}

onMounted(() => {
  update()
  window.addEventListener('online', update)
  window.addEventListener('offline', update)
})
onBeforeUnmount(() => {
  window.removeEventListener('online', update)
  window.removeEventListener('offline', update)
})
</script>

<template>
  <div
    v-if="!online"
    class="bg-amber-100 text-amber-900 border-b border-amber-200 text-sm"
    role="status"
    aria-live="polite"
  >
    <div class="container mx-auto px-4 py-2 flex items-center gap-2">
      <svg class="h-4 w-4 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true">
        <path stroke-linecap="round" stroke-linejoin="round" d="M3 3l18 18M8.5 16.5a5 5 0 017 0M5 13a10 10 0 015.17-2.83M10.71 5.05A16 16 0 0122.56 9M1.42 9a16 16 0 014.7-2.88M12 20h.01" />
      </svg>
      <span>{{ t('shell.offline') }}</span>
    </div>
  </div>
</template>
