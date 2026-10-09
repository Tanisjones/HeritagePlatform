<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { studyService } from '@/services/research'
import { extractApiError } from '@/utils/apiError'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import SummaryTab from '@/components/research/team/SummaryTab.vue'
import ConsentTab from '@/components/research/team/ConsentTab.vue'
import InstrumentsTab from '@/components/research/team/InstrumentsTab.vue'
import CampaignsTab from '@/components/research/team/CampaignsTab.vue'
import TeamTab from '@/components/research/team/TeamTab.vue'
import LrsTab from '@/components/research/team/LrsTab.vue'
import ExportTab from '@/components/research/team/ExportTab.vue'
// V3 Fase 3: comparison arms + analysis panel.
import ConditionsTab from '@/components/research/team/ConditionsTab.vue'
import AnalysisTab from '@/components/research/team/AnalysisTab.vue'
import type { Study } from '@/types/research'

/** /investigar/estudios/:id — one study, in tabs (?tab=…, so links can target one). */
const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const TABS = ['summary', 'consent', 'instruments', 'campaigns', 'conditions', 'analysis', 'team', 'lrs', 'export'] as const
type Tab = (typeof TABS)[number]
/** Fase 3 tabs keep their labels in the studyAnalysis namespace. */
const tabLabel = (name: Tab) =>
  name === 'conditions' || name === 'analysis' ? `studyAnalysis.tabs.${name}` : `research.team.tabs.${name}`

const study = ref<Study | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const notFound = ref(false)

const id = computed(() => String(route.params.id || ''))
const tab = computed<Tab>(() => {
  const q = String(route.query.tab || '')
  return (TABS as readonly string[]).includes(q) ? (q as Tab) : 'summary'
})

function select(next: Tab) {
  router.replace({ query: { ...route.query, tab: next === 'summary' ? undefined : next } })
}

function onKey(event: KeyboardEvent, index: number) {
  const delta = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0
  if (!delta) return
  event.preventDefault()
  const next = TABS[(index + delta + TABS.length) % TABS.length]!
  select(next)
  document.getElementById(`tab-${next}`)?.focus()
}

async function load() {
  loading.value = true
  error.value = null
  notFound.value = false
  try {
    study.value = await studyService.get(id.value)
  } catch (e: unknown) {
    if ((e as { response?: { status?: number } })?.response?.status === 404) notFound.value = true
    else error.value = extractApiError(e, t('common.errorLoading'))
  } finally {
    loading.value = false
  }
}

const statusClass: Record<string, string> = {
  draft: 'bg-gray-100 text-gray-800',
  active: 'bg-green-100 text-green-800',
  closed: 'bg-red-100 text-red-800',
}

onMounted(load)
watch(id, load)
</script>

<template>
  <div class="mx-auto max-w-5xl px-4 py-6 sm:py-8">
    <router-link :to="{ name: 'research-home' }" class="inline-flex min-h-11 items-center text-sm text-primary-700 hover:text-primary-900">
      ← {{ t('research.team.home.title') }}
    </router-link>

    <div v-if="loading" class="flex justify-center py-12"><BaseSpinner class="h-10 w-10 text-primary-600" /></div>
    <ErrorBanner v-else-if="error" :message="error" @retry="load" />
    <div v-else-if="notFound" class="rounded-lg bg-white p-6 shadow-md">
      <p class="text-gray-700">{{ t('research.team.notFound') }}</p>
    </div>

    <template v-else-if="study">
      <header class="mb-4 space-y-1">
        <div class="flex flex-wrap items-center gap-2 text-xs">
          <span class="rounded-full px-2 py-0.5 font-medium" :class="statusClass[study.status]">{{ t(`research.team.status.${study.status}`) }}</span>
          <span v-if="study.my_role" class="rounded-full bg-primary-50 px-2 py-0.5 text-primary-800">{{ t('research.team.yourRole', { role: t(`research.team.roles.${study.my_role}`) }) }}</span>
        </div>
        <h1 class="text-2xl sm:text-3xl font-bold text-gray-900">{{ study.title }}</h1>
      </header>

      <div class="-mx-4 mb-5 overflow-x-auto px-4">
        <div role="tablist" :aria-label="t('research.team.tabsLabel')" class="flex min-w-max gap-1 border-b border-gray-200">
          <button
            v-for="(name, index) in TABS"
            :id="`tab-${name}`"
            :key="name"
            type="button"
            role="tab"
            :aria-selected="tab === name"
            :aria-controls="`panel-${name}`"
            :tabindex="tab === name ? 0 : -1"
            class="min-h-11 whitespace-nowrap border-b-2 px-4 text-sm font-medium"
            :class="tab === name ? 'border-primary-600 text-primary-700' : 'border-transparent text-gray-600 hover:text-gray-900'"
            @click="select(name)"
            @keydown="onKey($event, index)"
          >
            {{ t(tabLabel(name)) }}
          </button>
        </div>
      </div>

      <div :id="`panel-${tab}`" role="tabpanel" :aria-labelledby="`tab-${tab}`" tabindex="0">
        <SummaryTab v-if="tab === 'summary'" :study="study" @updated="(s) => (study = s)" />
        <ConsentTab v-else-if="tab === 'consent'" :study="study" />
        <InstrumentsTab v-else-if="tab === 'instruments'" :study="study" />
        <CampaignsTab v-else-if="tab === 'campaigns'" :study="study" />
        <ConditionsTab v-else-if="tab === 'conditions'" :study="study" />
        <AnalysisTab v-else-if="tab === 'analysis'" :study="study" />
        <TeamTab v-else-if="tab === 'team'" :study="study" />
        <LrsTab v-else-if="tab === 'lrs'" :study="study" />
        <ExportTab v-else-if="tab === 'export'" :study="study" />
      </div>
    </template>
  </div>
</template>
