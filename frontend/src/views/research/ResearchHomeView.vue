<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { studyService } from '@/services/research'
import { useResearchRole } from '@/composables/useResearchRole'
import { useCityPath } from '@/composables/useCityPath'
import { extractApiError } from '@/utils/apiError'
import AppButton from '@/components/common/AppButton.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import StudySettingsForm from '@/components/research/team/StudySettingsForm.vue'
import type { Study, StudyWrite } from '@/types/research'

/** /investigar — the research team's home: my studies and "Nuevo estudio". */
const router = useRouter()
const { t } = useI18n()
const { canCreateStudy } = useResearchRole()
// V3 Fase 3: the city-scoped research questions / data stories.
const { cityPath } = useCityPath()

const studies = ref<Study[]>([])
const loading = ref(true)
const error = ref<string | null>(null)
const creating = ref(false)
const saving = ref(false)
const createError = ref<string | null>(null)

async function load() {
  loading.value = true
  error.value = null
  try {
    studies.value = await studyService.list()
  } catch (e) {
    error.value = extractApiError(e, t('research.team.home.loadError'))
  } finally {
    loading.value = false
  }
}

async function create(payload: StudyWrite) {
  saving.value = true
  createError.value = null
  try {
    const study = await studyService.create(payload)
    router.push({ name: 'research-study', params: { id: study.id } })
  } catch (e) {
    createError.value = extractApiError(e, t('research.team.home.createError'))
  } finally {
    saving.value = false
  }
}

const statusClass: Record<string, string> = {
  draft: 'bg-gray-100 text-gray-800',
  active: 'bg-green-100 text-green-800',
  closed: 'bg-red-100 text-red-800',
}

onMounted(load)
</script>

<template>
  <div class="mx-auto max-w-5xl px-4 py-6 sm:py-10 space-y-6">
    <div class="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 class="text-2xl sm:text-3xl font-bold text-gray-900">{{ t('research.team.home.title') }}</h1>
        <p class="text-gray-700">{{ t('research.team.home.intro') }}</p>
      </div>
      <AppButton v-if="canCreateStudy && !creating" class="min-h-11" @click="creating = true">
        {{ t('research.team.home.newStudy') }}
      </AppButton>
    </div>

    <section v-if="creating" class="rounded-lg bg-white p-6 shadow-md" aria-labelledby="new-study-title">
      <h2 id="new-study-title" class="mb-4 text-xl font-semibold text-gray-900">{{ t('research.team.home.newStudy') }}</h2>
      <p class="mb-4 text-sm text-gray-600">{{ t('research.team.home.newStudyHelp') }}</p>
      <StudySettingsForm
        :submitting="saving"
        :error="createError"
        :submit-label="t('research.team.home.create')"
        @submit="create"
        @cancel="creating = false"
      />
    </section>

    <div v-if="loading" class="flex justify-center py-12"><BaseSpinner class="h-10 w-10 text-primary-600" /></div>
    <ErrorBanner v-else-if="error" :message="error" @retry="load" />
    <EmptyState
      v-else-if="!studies.length"
      :title="t('research.team.home.emptyTitle')"
      :description="canCreateStudy ? t('research.team.home.emptyResearcher') : t('research.team.home.emptyOther')"
    />
    <ul v-else class="grid grid-cols-1 gap-4 md:grid-cols-2">
      <li v-for="study in studies" :key="study.id">
        <router-link
          :to="{ name: 'research-study', params: { id: study.id } }"
          class="block h-full rounded-lg bg-white p-5 shadow-md hover:shadow-lg transition-shadow"
        >
          <div class="mb-2 flex flex-wrap items-center gap-2 text-xs">
            <span class="rounded-full px-2 py-0.5 font-medium" :class="statusClass[study.status]">{{ t(`research.team.status.${study.status}`) }}</span>
            <span v-if="study.my_role" class="rounded-full bg-primary-50 px-2 py-0.5 text-primary-800">{{ t(`research.team.roles.${study.my_role}`) }}</span>
          </div>
          <h2 class="text-lg font-semibold text-gray-900">{{ study.title }}</h2>
          <p class="mt-1 line-clamp-2 text-sm text-gray-600">{{ study.research_question }}</p>
          <p class="mt-2 text-xs text-gray-500">{{ study.cities_detail.map((c) => c.name).join(' · ') }}</p>
        </router-link>
      </li>
    </ul>

    <p class="text-sm flex flex-wrap gap-x-6">
      <router-link to="/estudios" class="inline-flex min-h-11 items-center text-primary-700 underline">
        {{ t('research.team.home.myParticipations') }}
      </router-link>
      <router-link :to="cityPath('/preguntas')" class="inline-flex min-h-11 items-center text-primary-700 underline">
        {{ t('inquiry.links.questions') }}
      </router-link>
    </p>
  </div>
</template>
