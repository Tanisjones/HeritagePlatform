<script setup lang="ts">
/**
 * V3 Fase 1B — "Unirme a un grupo" (route: /grupos/unirse, ?code= prefill).
 *
 * POST /learning/groups/join/ {code, adult_confirmed: true}. Adults only for
 * now (decision D-4), so the confirmation is required. When the group runs
 * inside a study, the learner is invited to that study's page (its consent
 * is separate from joining the group).
 */
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { learningGroupService } from '@/services/learning'
import { normalizeJoinCode, validateJoin, type JoinErrors } from '@/utils/learning'
import { extractApiError } from '@/utils/apiError'
import { useCityStore } from '@/stores/city'
import type { LearningGroup } from '@/types/learning'
import AppButton from '@/components/common/AppButton.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'

const route = useRoute()
const { t } = useI18n()
const cityStore = useCityStore()

const code = ref(typeof route.query.code === 'string' ? normalizeJoinCode(route.query.code) : '')
const adult = ref(false)
const errors = ref<JoinErrors>({})
const serverError = ref<string | null>(null)
const submitting = ref(false)
const joined = ref<LearningGroup | null>(null)

const cityName = computed(
  () => cityStore.cities.find((c) => c.slug === joined.value?.city)?.name ?? joined.value?.city ?? '',
)

async function submit() {
  serverError.value = null
  errors.value = validateJoin(code.value, adult.value)
  if (errors.value.code || errors.value.adult) return
  submitting.value = true
  try {
    joined.value = (await learningGroupService.join(normalizeJoinCode(code.value), true)).data
  } catch (e) {
    const data = (e as { response?: { data?: Record<string, unknown> } })?.response?.data
    serverError.value = data && 'code' in data ? t('learning.join.unknownCode') : extractApiError(e)
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="max-w-md mx-auto px-4 py-6 sm:py-10">
    <h1 class="text-2xl sm:text-3xl font-display font-bold text-gray-900">{{ t('learning.join.title') }}</h1>
    <p class="mt-1 text-gray-600">{{ t('learning.join.subtitle') }}</p>

    <section v-if="joined" class="mt-6 bg-white border border-green-200 rounded-2xl p-5 space-y-3" aria-live="polite" data-testid="join-success">
      <p class="text-green-800 font-semibold">{{ t('learning.join.joined', { title: joined.title }) }}</p>
      <p v-if="cityName" class="text-sm text-gray-600">{{ t('learning.join.city', { city: cityName }) }}</p>
      <div v-if="joined.study_join_code" class="bg-blue-50 border border-blue-100 rounded-xl p-4">
        <p class="text-sm text-blue-900">{{ t('learning.join.studyInvite') }}</p>
        <RouterLink
          :to="`/estudios/${joined.study_join_code}`"
          class="mt-3 inline-flex items-center justify-center px-4 rounded-lg bg-blue-700 text-white font-medium min-h-[44px]"
        >
          {{ t('learning.join.studyCta') }}
        </RouterLink>
      </div>
      <RouterLink
        to="/mis-tareas"
        class="inline-flex items-center justify-center w-full px-4 rounded-lg bg-primary-600 text-white font-medium min-h-[44px]"
      >
        {{ t('learning.join.toAssignments') }}
      </RouterLink>
    </section>

    <form v-else class="mt-6 bg-white border border-gray-200 rounded-2xl p-5 space-y-4" novalidate @submit.prevent="submit">
      <div>
        <label for="join-code" class="block text-sm font-medium text-gray-700 mb-1">{{ t('learning.join.code') }}</label>
        <input
          id="join-code"
          v-model="code"
          type="text"
          inputmode="text"
          autocomplete="off"
          autocapitalize="characters"
          spellcheck="false"
          maxlength="16"
          class="w-full px-3 py-3 border rounded-lg text-2xl tracking-[0.3em] font-mono uppercase text-center min-h-[52px]"
          :class="errors.code ? 'border-red-500' : 'border-gray-300'"
          :aria-invalid="!!errors.code"
          :aria-describedby="errors.code ? 'join-code-error' : 'join-code-help'"
        />
        <p v-if="errors.code" id="join-code-error" class="mt-1 text-sm text-red-600">
          {{ t(`learning.join.errors.code_${errors.code}`) }}
        </p>
        <p v-else id="join-code-help" class="mt-1 text-xs text-gray-500">{{ t('learning.join.codeHelp') }}</p>
      </div>

      <div>
        <label for="join-adult" class="flex items-start gap-3 min-h-[44px] cursor-pointer">
          <input
            id="join-adult"
            v-model="adult"
            type="checkbox"
            class="mt-1 h-5 w-5 rounded"
            :aria-invalid="!!errors.adult"
            :aria-describedby="errors.adult ? 'join-adult-error' : undefined"
            required
          />
          <span class="text-sm text-gray-800">
            <span class="font-medium">{{ t('learning.join.adult') }}</span>
            <span class="block text-xs text-gray-500">{{ t('learning.join.adultHelp') }}</span>
          </span>
        </label>
        <p v-if="errors.adult" id="join-adult-error" class="mt-1 text-sm text-red-600">
          {{ t('learning.join.errors.adult_required') }}
        </p>
      </div>

      <div aria-live="polite">
        <ErrorBanner :message="serverError" :retryable="false" dense />
      </div>

      <AppButton type="submit" class="w-full min-h-[48px]" :loading="submitting">{{ t('learning.join.submit') }}</AppButton>
    </form>
  </div>
</template>
