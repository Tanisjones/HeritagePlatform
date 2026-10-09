<script setup lang="ts">
import { intlLocale } from '@/i18n/locale'
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useAuthStore } from '@/stores/auth'
import { useCityStore } from '@/stores/city'
import { useCityPath } from '@/composables/useCityPath'
import { useConfirm, useToast } from '@/composables/useDialogs'
import { useLearningTracker } from '@/composables/useLearningTracker'
import { participationService } from '@/services/research'
import { extractApiError } from '@/utils/apiError'
import AppButton from '@/components/common/AppButton.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import ConsentPanel from '@/components/research/ConsentPanel.vue'
import type { ConsentPayload, PublicStudy } from '@/types/research'

/**
 * /estudios/:code (alias /join/:code) — a participant's door into a study:
 * what it is about, the informed consent, and once inside the open
 * questionnaires/campaigns and the way out (keep or erase my data).
 */
const route = useRoute()
const { t, locale } = useI18n()
const authStore = useAuthStore()
const cityStore = useCityStore()
const { cityPathFor } = useCityPath()
const { confirm } = useConfirm()
const toast = useToast()

const rawParam = computed(() => String(route.params.code || ''))
/**
 * The participant payload carries no join code, so "Mis estudios" links here
 * by study id instead; ids are UUIDs, codes never contain a hyphen.
 */
const byId = computed(() => /^[0-9a-f]{8}-[0-9a-f]{4}-/i.test(rawParam.value))
const code = computed(() => (byId.value ? rawParam.value : rawParam.value.toUpperCase()))
const leftStudy = ref(false)
const study = ref<PublicStudy | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const notFound = ref(false)
const needsLogin = ref(false)
const consenting = ref(false)
const consentError = ref<string | null>(null)
const revoking = ref(false)
const deleteData = ref<'keep' | 'delete'>('keep')

const loginLink = computed(() => ({ path: '/login', query: { redirect: route.fullPath } }))
const registerLink = computed(() => ({ path: '/register', query: { redirect: route.fullPath } }))

const participating = computed(() => !!study.value?.my_consent)
/**
 * A closed study is read-only: no consent, questionnaires or campaigns — but a
 * participant whose consent is still active can always withdraw and erase
 * their data (the revoke endpoint keeps working for closed studies).
 */
const isClosed = computed(() => study.value?.status === 'closed')
const showConsent = computed(
  () =>
    !isClosed.value &&
    !!study.value?.consent_form &&
    authStore.isAuthenticated &&
    (!participating.value || study.value.needs_reconsent),
)

function cityName(slug: string) {
  return cityStore.cities.find((c) => c.slug === slug)?.name ?? slug
}

function formatDate(value: string | null | undefined) {
  if (!value) return ''
  try {
    return new Date(value).toLocaleDateString(intlLocale(locale.value), {
      year: 'numeric', month: 'long', day: 'numeric',
    })
  } catch {
    return value
  }
}

async function load() {
  loading.value = true
  error.value = null
  notFound.value = false
  needsLogin.value = false
  leftStudy.value = false
  try {
    if (byId.value) {
      const mine = await participationService.mine()
      study.value = mine.find((s) => s.id === code.value) ?? null
      if (!study.value) leftStudy.value = true
    } else {
      study.value = await participationService.join(code.value)
    }
  } catch (e: unknown) {
    const status = (e as { response?: { status?: number } })?.response?.status
    study.value = null
    if (status === 401 || status === 403) needsLogin.value = true
    else if (status === 404) notFound.value = true
    else error.value = extractApiError(e, t('research.join.loadError'))
  } finally {
    loading.value = false
  }
}

async function onAccept(payload: ConsentPayload) {
  if (!study.value) return
  consenting.value = true
  consentError.value = null
  try {
    study.value = await participationService.consent(study.value.id, payload)
    toast.success(t('research.join.welcome'))
    void useLearningTracker().refreshParticipation(true)
  } catch (e) {
    consentError.value = extractApiError(e, t('research.consent.acceptError'))
  } finally {
    consenting.value = false
  }
}

async function onRevoke() {
  if (!study.value) return
  const erase = deleteData.value === 'delete'
  const ok = await confirm({
    title: t('research.leave.confirmTitle'),
    message: erase ? t('research.leave.confirmDelete') : t('research.leave.confirmKeep'),
    confirmLabel: t('research.leave.confirmButton'),
    danger: true,
  })
  if (!ok) return
  revoking.value = true
  try {
    await participationService.revoke(study.value.id, erase)
    toast.success(erase ? t('research.leave.doneDeleted') : t('research.leave.doneKept'))
    await useLearningTracker().refreshParticipation(true)
    await load()
  } catch (e) {
    toast.error(extractApiError(e, t('research.leave.error')))
  } finally {
    revoking.value = false
  }
}

onMounted(() => {
  void cityStore.load()
  if (!authStore.isAuthenticated) {
    // The join endpoint needs a session; try anyway (harmless) so the study
    // shows up if the API ever serves it publicly.
    needsLogin.value = true
  }
  void load()
})

watch(code, () => void load())
</script>

<template>
  <div class="mx-auto max-w-3xl px-4 py-6 sm:py-10">
    <div v-if="loading" class="flex justify-center py-12">
      <BaseSpinner class="h-10 w-10 text-primary-600" />
    </div>

    <ErrorBanner v-else-if="error" :message="error" @retry="load" />

    <div v-else-if="leftStudy" class="rounded-lg bg-white p-6 shadow-md space-y-2">
      <h1 class="text-2xl font-bold text-gray-900">{{ t('research.join.notInStudyTitle') }}</h1>
      <p class="text-gray-700">{{ t('research.join.notInStudyBody') }}</p>
      <router-link to="/estudios" class="inline-flex min-h-11 items-center text-primary-700 underline">
        {{ t('research.myStudies.title') }}
      </router-link>
    </div>

    <div v-else-if="notFound" class="rounded-lg bg-white p-6 shadow-md space-y-2">
      <h1 class="text-2xl font-bold text-gray-900">{{ t('research.join.notFoundTitle') }}</h1>
      <p class="text-gray-700">{{ t('research.join.notFoundBody', { code }) }}</p>
      <router-link to="/estudios" class="inline-flex min-h-11 items-center text-primary-700 underline">
        {{ t('research.join.enterAnotherCode') }}
      </router-link>
    </div>

    <template v-else>
      <article v-if="study" class="space-y-6">
        <header class="space-y-3">
          <p class="text-sm font-medium uppercase tracking-wide text-primary-700">{{ t('research.join.eyebrow') }}</p>
          <h1 class="text-2xl sm:text-3xl font-bold text-gray-900">
            {{ study.title }}
            <span
              v-if="isClosed"
              class="ml-2 inline-block rounded-full bg-gray-200 px-2 py-0.5 align-middle text-sm font-medium text-gray-800"
              data-test="closed-badge"
            >{{ t('research.myStudies.closed') }}</span>
          </h1>
          <div class="rounded-lg bg-primary-50 p-4">
            <h2 class="text-sm font-semibold text-primary-900">{{ t('research.join.question') }}</h2>
            <p class="mt-1 text-primary-900">{{ study.research_question }}</p>
          </div>
          <p v-if="study.description" class="whitespace-pre-line text-gray-700">{{ study.description }}</p>
          <dl class="grid grid-cols-1 gap-2 text-sm sm:grid-cols-2">
            <div v-if="study.cities.length">
              <dt class="font-medium text-gray-900">{{ t('research.join.cities') }}</dt>
              <dd class="text-gray-700">{{ study.cities.map(cityName).join(' · ') }}</dd>
            </div>
            <div v-if="study.ethics_reference">
              <dt class="font-medium text-gray-900">{{ t('research.join.ethics') }}</dt>
              <dd class="text-gray-700">{{ study.ethics_reference }}</dd>
            </div>
          </dl>
        </header>

        <!-- Closed: read-only -->
        <div v-if="isClosed" role="status" class="rounded-lg border border-gray-300 bg-gray-50 p-4 text-gray-900" data-test="closed-notice">
          <p class="font-semibold">{{ t('research.join.closedTitle') }}</p>
          <p class="text-sm">{{ participating ? t('research.join.closedParticipantBody') : t('research.join.closedBody') }}</p>
        </div>

        <!-- Already in -->
        <div v-if="participating && !study.needs_reconsent" class="rounded-lg border border-green-200 bg-green-50 p-4 text-green-900">
          {{ t('research.join.participatingSince', { date: formatDate(study.my_consent?.accepted_at) }) }}
        </div>

        <div v-if="study.needs_reconsent && !isClosed" role="status" class="rounded-lg border border-amber-200 bg-amber-50 p-4 text-amber-900">
          <p class="font-semibold">{{ t('research.join.reconsentTitle') }}</p>
          <p class="text-sm">{{ t('research.join.reconsentBody') }}</p>
        </div>

        <!-- Consent -->
        <div v-if="showConsent && study.consent_form" class="rounded-lg bg-white p-4 sm:p-6 shadow-md">
          <ConsentPanel :form="study.consent_form" :submitting="consenting" :error="consentError" @accept="onAccept" />
        </div>
        <details v-else-if="participating && study.consent_form" class="rounded-lg bg-white p-4 shadow-sm">
          <summary class="min-h-11 cursor-pointer py-2 text-primary-700">{{ t('research.join.reviewConsent') }}</summary>
          <p class="whitespace-pre-line text-sm text-gray-800">{{ study.consent_form.body }}</p>
          <ul v-if="study.consent_form.data_uses.length" class="mt-2 list-disc pl-6 text-sm text-gray-700">
            <li v-for="(use, i) in study.consent_form.data_uses" :key="i">{{ use }}</li>
          </ul>
        </details>
        <p v-else-if="!study.consent_form && !isClosed" class="text-gray-700">{{ t('research.join.noConsentForm') }}</p>

        <div v-if="!authStore.isAuthenticated && !isClosed" class="rounded-lg bg-white p-6 shadow-md space-y-3">
          <p class="text-gray-800">{{ t('research.join.loginToJoin') }}</p>
          <div class="flex flex-wrap gap-3">
            <router-link :to="loginLink" class="inline-flex min-h-11 items-center rounded-lg bg-primary-600 px-5 text-white hover:bg-primary-700">
              {{ t('research.join.login') }}
            </router-link>
            <router-link :to="registerLink" class="inline-flex min-h-11 items-center rounded-lg border border-gray-300 px-5 text-gray-800 hover:bg-gray-50">
              {{ t('research.join.register') }}
            </router-link>
          </div>
        </div>

        <!-- Inside the study -->
        <template v-if="participating">
          <section v-if="!isClosed" class="rounded-lg bg-white p-4 sm:p-6 shadow-md space-y-3" aria-labelledby="q-title">
            <h2 id="q-title" class="text-lg font-semibold text-gray-900">{{ t('research.join.questionnaires') }}</h2>
            <p v-if="!study.instruments.length" class="text-gray-600">{{ t('research.join.noQuestionnaires') }}</p>
            <ul v-else class="divide-y divide-gray-100">
              <li v-for="instrument in study.instruments" :key="instrument.id" class="flex items-center justify-between gap-3 py-2">
                <span class="text-gray-900">{{ instrument.title }}</span>
                <span v-if="instrument.answered" class="inline-flex min-h-11 items-center text-sm text-green-700">
                  ✓ {{ t('research.join.answered') }}
                </span>
                <router-link
                  v-else
                  :to="`/estudios/cuestionarios/${instrument.id}`"
                  class="inline-flex min-h-11 items-center rounded-lg bg-primary-600 px-4 text-white hover:bg-primary-700"
                >
                  {{ t('research.join.answer') }}
                </router-link>
              </li>
            </ul>
          </section>

          <section v-if="!isClosed" class="rounded-lg bg-white p-4 sm:p-6 shadow-md space-y-3" aria-labelledby="c-title">
            <h2 id="c-title" class="text-lg font-semibold text-gray-900">{{ t('research.join.campaigns') }}</h2>
            <p v-if="!study.campaigns.length" class="text-gray-600">{{ t('research.join.noCampaigns') }}</p>
            <ul v-else class="divide-y divide-gray-100">
              <li v-for="campaign in study.campaigns" :key="campaign.id" class="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <p class="font-medium text-gray-900">{{ campaign.title }}</p>
                  <p class="text-sm text-gray-600">{{ campaign.question }} · {{ cityName(campaign.city) }}</p>
                </div>
                <router-link
                  v-if="campaign.accepting"
                  :to="cityPathFor(campaign.city, `/campaigns/${campaign.id}`)"
                  class="inline-flex min-h-11 items-center justify-center rounded-lg bg-primary-600 px-4 text-white hover:bg-primary-700"
                >
                  {{ t('research.join.contribute') }}
                </router-link>
                <span v-else class="text-sm text-gray-500">{{ t('research.join.notAccepting') }}</span>
              </li>
            </ul>
          </section>

          <section class="rounded-lg border border-red-200 bg-white p-4 sm:p-6 space-y-3" aria-labelledby="leave-title" data-test="leave-section">
            <h2 id="leave-title" class="text-lg font-semibold text-gray-900">{{ t('research.leave.title') }}</h2>
            <p class="text-sm text-gray-700">{{ t('research.leave.intro') }}</p>
            <fieldset class="space-y-1">
              <legend class="sr-only">{{ t('research.leave.choiceLegend') }}</legend>
              <label for="leave-keep" class="flex min-h-11 items-start gap-3 py-1 cursor-pointer">
                <input id="leave-keep" v-model="deleteData" type="radio" value="keep" name="leave-choice" class="mt-1 h-5 w-5" />
                <span>
                  <span class="font-medium text-gray-900">{{ t('research.leave.keep') }}</span>
                  <span class="block text-sm text-gray-600">{{ t('research.leave.keepHelp') }}</span>
                </span>
              </label>
              <label for="leave-delete" class="flex min-h-11 items-start gap-3 py-1 cursor-pointer">
                <input id="leave-delete" v-model="deleteData" type="radio" value="delete" name="leave-choice" class="mt-1 h-5 w-5" />
                <span>
                  <span class="font-medium text-gray-900">{{ t('research.leave.delete') }}</span>
                  <span class="block text-sm text-gray-600">{{ t('research.leave.deleteHelp') }}</span>
                </span>
              </label>
            </fieldset>
            <AppButton variant="danger" class="min-h-11" :loading="revoking" @click="onRevoke">
              {{ t('research.leave.button') }}
            </AppButton>
          </section>
        </template>
      </article>

      <!-- No study info (signed out and the API needs a session) -->
      <div v-else-if="needsLogin" class="rounded-lg bg-white p-6 shadow-md space-y-3">
        <h1 class="text-2xl font-bold text-gray-900">{{ t('research.join.invitedTitle') }}</h1>
        <p class="text-gray-700">{{ t('research.join.loginToSee', { code }) }}</p>
        <div class="flex flex-wrap gap-3">
          <router-link :to="loginLink" class="inline-flex min-h-11 items-center rounded-lg bg-primary-600 px-5 text-white hover:bg-primary-700">
            {{ t('research.join.login') }}
          </router-link>
          <router-link :to="registerLink" class="inline-flex min-h-11 items-center rounded-lg border border-gray-300 px-5 text-gray-800 hover:bg-gray-50">
            {{ t('research.join.register') }}
          </router-link>
        </div>
      </div>
    </template>
  </div>
</template>
