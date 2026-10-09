<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useResearchRole } from '@/composables/useResearchRole'
import { useCityPath } from '@/composables/useCityPath'
import { campaignService } from '@/services/research'
import AppButton from '@/components/common/AppButton.vue'
import MyStudiesCard from '@/components/research/MyStudiesCard.vue'
import type { OpenCampaign } from '@/types/research'

/**
 * /estudios — my participations, join by invitation code, and what is being
 * collected in my city right now.
 */
const router = useRouter()
const { t } = useI18n()
const { canSeeTeamArea } = useResearchRole()
// V3 Fase 3: the city-scoped research questions / data stories.
const { cityPath } = useCityPath()

const code = ref('')
const codeError = ref<string | null>(null)
const open = ref<OpenCampaign[]>([])

const normalised = computed(() => code.value.replace(/[^A-Za-z0-9]/g, '').toUpperCase())

function join() {
  codeError.value = null
  if (normalised.value.length < 4) {
    codeError.value = t('research.myStudies.codeInvalid')
    return
  }
  router.push(`/estudios/${normalised.value}`)
}

onMounted(async () => {
  try {
    open.value = await campaignService.open()
  } catch {
    open.value = []
  }
})
</script>

<template>
  <div class="mx-auto max-w-3xl px-4 py-6 sm:py-10 space-y-6">
    <h1 class="text-2xl sm:text-3xl font-bold text-gray-900">{{ t('research.myStudies.pageTitle') }}</h1>
    <p class="text-gray-700">{{ t('research.myStudies.intro') }}</p>

    <form class="rounded-lg bg-white p-6 shadow-md space-y-3" novalidate @submit.prevent="join">
      <label for="join-code" class="block font-medium text-gray-900">{{ t('research.myStudies.codeLabel') }}</label>
      <div class="flex flex-col gap-2 sm:flex-row">
        <input
          id="join-code"
          v-model="code"
          type="text"
          autocomplete="off"
          autocapitalize="characters"
          spellcheck="false"
          class="min-h-11 flex-grow rounded-lg border border-gray-300 px-3 uppercase tracking-widest"
          :aria-invalid="codeError ? 'true' : undefined"
          :aria-describedby="codeError ? 'join-code-error' : 'join-code-help'"
        />
        <AppButton type="submit" class="min-h-11">{{ t('research.myStudies.codeSubmit') }}</AppButton>
      </div>
      <p v-if="codeError" id="join-code-error" class="text-sm text-red-700">{{ codeError }}</p>
      <p v-else id="join-code-help" class="text-sm text-gray-600">{{ t('research.myStudies.codeHelp') }}</p>
    </form>

    <MyStudiesCard :show-join-link="false" />

    <section v-if="open.length" class="rounded-lg bg-white p-6 shadow-md space-y-3" aria-labelledby="open-title">
      <h2 id="open-title" class="text-xl font-bold text-gray-900">{{ t('research.myStudies.openNearby') }}</h2>
      <ul class="divide-y divide-gray-100">
        <li v-for="campaign in open" :key="campaign.id" class="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p class="font-medium text-gray-900">{{ campaign.title }}</p>
            <p class="text-sm text-gray-600">{{ campaign.study_title }}</p>
          </div>
          <router-link :to="`/estudios/${campaign.join_code}`" class="inline-flex min-h-11 items-center text-primary-700 underline">
            {{ t('research.myStudies.learnMore') }}
          </router-link>
        </li>
      </ul>
    </section>

    <p class="text-sm flex flex-wrap gap-x-6">
      <router-link :to="cityPath('/preguntas')" class="inline-flex min-h-11 items-center text-primary-700 underline">
        {{ t('inquiry.links.questions') }}
      </router-link>
      <router-link v-if="canSeeTeamArea" :to="{ name: 'research-home' }" class="inline-flex min-h-11 items-center text-primary-700 underline">
        {{ t('research.myStudies.teamArea') }}
      </router-link>
    </p>
  </div>
</template>
