<script lang="ts">
import { researchMediaService, type MediaFileRef } from '@/services/research'

// Shared across instances: a review list re-renders often.
const cache = new Map<string, Promise<MediaFileRef | null>>()

function fetchMedia(id: string): Promise<MediaFileRef | null> {
  let hit = cache.get(id)
  if (!hit) {
    hit = researchMediaService.get(id).catch(() => null)
    cache.set(id, hit)
  }
  return hit
}
</script>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { resolveMediaUrl } from '@/utils/apiUrl'

/**
 * Thumbnail of an evidence photo. Evidence rows only carry MediaFile ids, so
 * the file URL is resolved through GET /media/{id}/ (cached per id).
 */
const props = defineProps<{ mediaId: string; alt?: string }>()
const { t } = useI18n()
const url = ref<string | null>(null)
const failed = ref(false)

onMounted(async () => {
  const media = await fetchMedia(props.mediaId)
  if (media?.file && (media.file_type === 'image' || !media.file_type)) url.value = resolveMediaUrl(media.file)
  else failed.value = true
})
</script>

<template>
  <a v-if="url" :href="url" target="_blank" rel="noopener" class="block h-20 w-20 overflow-hidden rounded-lg bg-gray-100">
    <img :src="url" :alt="alt || t('research.evidence.photoAlt')" loading="lazy" class="h-full w-full object-cover" />
  </a>
  <div v-else class="flex h-20 w-20 items-center justify-center rounded-lg bg-gray-100 text-xs text-gray-500">
    {{ failed ? t('research.evidence.photoUnavailable') : '…' }}
  </div>
</template>
