<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { resolveMediaUrl } from '@/utils/apiUrl'

/**
 * Thumbnail of an evidence photo, from the evidence row's `media_files[].url`
 * (team list AND the participant's own ?mine=1 list). Those URLs are signed
 * and short-lived (~15 min) — never resolved through GET /media/{id}/, which
 * 404s for evidence media. When the image stops loading (typically: the URL
 * expired while the page sat open) the thumb emits `expired` once so the
 * parent can re-read the list for fresh URLs; if it still fails, a "Recargar"
 * button lets the user ask again.
 */
const props = defineProps<{ url?: string | null; fileType?: string; alt?: string }>()
const emit = defineEmits<{ expired: [] }>()
const { t } = useI18n()

const broken = ref(false)
let autoRefreshAsked = false

const src = computed(() => {
  if (!props.url) return ''
  if (props.fileType && props.fileType !== 'image') return ''
  return resolveMediaUrl(props.url)
})

// A fresh (re-signed) URL from the parent: try again.
watch(src, () => {
  broken.value = false
})

function onError() {
  broken.value = true
  if (!autoRefreshAsked) {
    autoRefreshAsked = true
    emit('expired')
  }
}

function reload() {
  broken.value = false
  emit('expired')
}
</script>

<template>
  <a
    v-if="src && !broken"
    :href="src"
    target="_blank"
    rel="noopener"
    class="block h-20 w-20 overflow-hidden rounded-lg bg-gray-100"
  >
    <img
      :src="src"
      :alt="alt || t('research.evidence.photoAlt')"
      loading="lazy"
      class="h-full w-full object-cover"
      @error="onError"
    />
  </a>
  <div
    v-else
    class="flex h-20 w-20 flex-col items-center justify-center gap-1 rounded-lg bg-gray-100 p-1 text-center text-xs text-gray-500"
  >
    <span>{{ t('research.evidence.photoUnavailable') }}</span>
    <button
      v-if="src && broken"
      type="button"
      class="min-h-8 rounded px-2 font-medium text-primary-700 underline hover:text-primary-900"
      data-test="thumb-reload"
      @click="reload"
    >
      {{ t('research.evidence.reload') }}
    </button>
  </div>
</template>
