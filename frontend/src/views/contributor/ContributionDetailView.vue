<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useAuthStore } from '@/stores/auth'
import { useContributionsStore } from '@/stores/contributions'
import ContributionFeedbackCard from '@/components/contributor/ContributionFeedbackCard.vue'
import TranscribePanel from '@/components/ai/TranscribePanel.vue'
import AiBadge from '@/components/ai/AiBadge.vue'
import { useAIAvailability } from '@/services/aiAvailability'
import { resolveMediaUrl } from '@/utils/apiUrl'
import type { MediaFile } from '@/types/heritage'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const id = computed(() => route.params.id as string)

const authStore = useAuthStore()
const contributionsStore = useContributionsStore()
const { refresh: refreshAi } = useAIAvailability()

// V3 Fase 2: the contributor's own recordings, each with "Transcribir".
const recordings = computed<MediaFile[]>(() => {
  const c = contributionsStore.currentContribution as { audio?: MediaFile[]; video?: MediaFile[] } | null
  return [...(c?.audio ?? []), ...(c?.video ?? [])]
})

onMounted(async () => {
  if (!authStore.isAuthenticated) return
  void refreshAi()
  await Promise.all([contributionsStore.fetchContribution(id.value), contributionsStore.fetchFeedback(id.value)])
})
</script>

<template>
  <div class="container mx-auto px-4 py-8 space-y-4">
    <div class="flex items-start justify-between gap-4">
      <div>
        <button class="text-sm text-gray-600 hover:text-gray-900" @click="router.push('/my-contributions')">
          ← {{ t('common.back') }}
        </button>
        <h1 class="text-3xl font-bold text-gray-900 mt-2">{{ t('myContributions.detailTitle') }}</h1>
      </div>
      <button
        class="px-4 py-2 rounded-lg bg-primary-600 text-white hover:bg-primary-700"
        @click="router.push(`/my-contributions/${id}/edit`)"
        :disabled="!authStore.isAuthenticated"
      >
        {{ t('myContributions.card.edit') }}
      </button>
    </div>

    <div v-if="!authStore.isAuthenticated" class="bg-white border border-gray-200 rounded-xl p-6">
      <h2 class="text-xl font-semibold text-gray-900">{{ t('myContributions.loginRequiredTitle') }}</h2>
      <p class="text-gray-600 mt-1">{{ t('myContributions.loginRequiredText') }}</p>
    </div>

    <template v-else>
      <ContributionFeedbackCard :feedback="contributionsStore.currentFeedback" />

      <section v-if="contributionsStore.currentContribution" class="bg-white border border-gray-200 rounded-xl p-5">
        <h2 class="text-lg font-semibold text-gray-900 mb-2">
          {{ (contributionsStore.currentContribution as any).title }}
        </h2>
        <div class="text-sm text-gray-700 whitespace-pre-wrap">
          {{ (contributionsStore.currentContribution as any).description }}
        </div>
        <AiBadge v-if="(contributionsStore.currentContribution as any).ai_assisted" class="mt-3" />
      </section>

      <section v-if="recordings.length" class="bg-white border border-gray-200 rounded-xl p-5 space-y-4">
        <h2 class="text-lg font-semibold text-gray-900">{{ t('ai.transcribe.recordings') }}</h2>
        <div v-for="m in recordings" :key="m.id" class="rounded-lg border border-gray-200 p-3 space-y-2">
          <audio v-if="m.file_type === 'audio'" controls class="w-full" :src="resolveMediaUrl(m.file)"></audio>
          <video v-else controls class="w-full max-h-64 bg-black rounded" :src="resolveMediaUrl(m.file)"></video>
          <TranscribePanel :media-id="m.id" :existing-text="m.text_content || null" />
        </div>
      </section>
    </template>
  </div>
</template>

