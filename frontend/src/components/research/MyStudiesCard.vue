<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useAuthStore } from '@/stores/auth'
import { participationService } from '@/services/research'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import type { PublicStudy } from '@/types/research'

/**
 * "Mis estudios" — the studies the signed-in user takes part in, with what
 * is waiting for them (unanswered questionnaires, a changed consent).
 * CLOSED studies where the consent is still active are listed too, marked
 * "Cerrado": nothing to do there but withdraw / erase my data (its page).
 * Self-contained so it can be dropped into the dashboard/account hub.
 */
withDefaults(defineProps<{ showJoinLink?: boolean }>(), { showJoinLink: true })
const { t } = useI18n()
const authStore = useAuthStore()

const studies = ref<PublicStudy[]>([])
const loading = ref(false)
const failed = ref(false)

async function load() {
  if (!authStore.isAuthenticated) return
  loading.value = true
  failed.value = false
  try {
    studies.value = await participationService.mine()
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
}

const isClosed = (study: PublicStudy) => study.status === 'closed'

function pending(study: PublicStudy) {
  if (isClosed(study)) return 0
  return (study.instruments ?? []).filter((i) => !i.answered).length
}

defineExpose({ reload: load })
onMounted(load)
</script>

<template>
  <section v-if="authStore.isAuthenticated" class="rounded-lg bg-white p-6 shadow-md" aria-labelledby="my-studies-title">
    <div class="mb-3 flex items-center justify-between gap-3">
      <h3 id="my-studies-title" class="text-xl font-bold text-gray-900">{{ t('research.myStudies.title') }}</h3>
      <router-link v-if="showJoinLink" to="/estudios" class="inline-flex min-h-11 items-center text-sm font-medium text-primary-700 hover:text-primary-900">
        {{ t('research.myStudies.joinWithCode') }}
      </router-link>
    </div>

    <div v-if="loading" class="py-4"><BaseSpinner class="h-6 w-6 text-primary-600" /></div>
    <p v-else-if="failed" class="text-sm text-red-700">
      {{ t('research.myStudies.loadError') }}
      <button type="button" class="ml-2 min-h-11 underline" @click="load">{{ t('common.retry') }}</button>
    </p>
    <p v-else-if="!studies.length" class="text-gray-600">{{ t('research.myStudies.empty') }}</p>
    <ul v-else class="divide-y divide-gray-100">
      <li v-for="study in studies" :key="study.id">
        <router-link :to="`/estudios/${study.id}`" class="flex min-h-11 flex-col gap-1 py-3 hover:bg-gray-50 sm:flex-row sm:items-center sm:justify-between">
          <span class="font-medium text-gray-900">{{ study.title }}</span>
          <span class="flex flex-wrap gap-2 text-xs">
            <!-- Closed: read-only; the participant can still withdraw / erase from its page. -->
            <template v-if="isClosed(study)">
              <span class="rounded-full bg-gray-200 px-2 py-0.5 text-gray-800" data-test="closed-badge">{{ t('research.myStudies.closed') }}</span>
              <span class="rounded-full px-2 py-0.5 text-gray-600">{{ t('research.myStudies.closedManage') }}</span>
            </template>
            <template v-else>
              <span v-if="study.needs_reconsent" class="rounded-full bg-amber-100 px-2 py-0.5 text-amber-900">{{ t('research.myStudies.reconsent') }}</span>
              <span v-if="pending(study)" class="rounded-full bg-primary-100 px-2 py-0.5 text-primary-900">
                {{ t('research.myStudies.pendingQuestionnaires', { n: pending(study) }, pending(study)) }}
              </span>
              <span v-if="(study.campaigns ?? []).some((c) => c.accepting)" class="rounded-full bg-green-100 px-2 py-0.5 text-green-900">
                {{ t('research.myStudies.openCampaigns') }}
              </span>
            </template>
          </span>
        </router-link>
      </li>
    </ul>
  </section>
</template>
