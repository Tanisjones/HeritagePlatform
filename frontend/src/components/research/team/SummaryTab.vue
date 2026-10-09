<script setup lang="ts">
import { intlLocale } from '@/i18n/locale'
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { studyService } from '@/services/research'
import { useConfirm, useToast } from '@/composables/useDialogs'
import { isLead } from '@/composables/useResearchRole'
import { extractApiError } from '@/utils/apiError'
import { copyText } from '@/utils/clipboard'
import AppButton from '@/components/common/AppButton.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import StatementsChart from './StatementsChart.vue'
import StudySettingsForm from './StudySettingsForm.vue'
import type { Study, StudyDashboard, StudyStatus, StudyWrite } from '@/types/research'

const props = defineProps<{ study: Study }>()
const emit = defineEmits<{ updated: [study: Study] }>()
const { t, locale } = useI18n()
const router = useRouter()
const { confirm } = useConfirm()
const toast = useToast()

const dashboard = ref<StudyDashboard | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const editing = ref(false)
const saving = ref(false)
const saveError = ref<string | null>(null)
const statusSaving = ref(false)
const statusError = ref<string | null>(null)

const lead = computed(() => isLead(props.study.my_role))
const joinUrl = computed(() => {
  const base = (import.meta.env.BASE_URL || '/').replace(/\/+$/, '')
  return `${window.location.origin}${base}/estudios/${props.study.join_code}`
})

const NEXT_STATUS: Record<StudyStatus, StudyStatus[]> = {
  draft: ['active'],
  active: ['closed'],
  closed: ['active'],
}

async function load() {
  loading.value = true
  error.value = null
  try {
    dashboard.value = await studyService.dashboard(props.study.id)
  } catch (e) {
    error.value = extractApiError(e, t('common.errorLoading'))
  } finally {
    loading.value = false
  }
}

async function copyJoin() {
  if (await copyText(joinUrl.value)) toast.success(t('research.team.summary.copied'))
  else toast.error(t('research.team.summary.copyFailed'))
}

async function setStatus(next: StudyStatus) {
  statusError.value = null
  const ok = await confirm({
    title: t('research.team.summary.statusConfirmTitle'),
    message: t(`research.team.summary.statusConfirm.${next}`),
    confirmLabel: t(`research.team.summary.statusAction.${next}`),
    danger: next === 'closed',
  })
  if (!ok) return
  statusSaving.value = true
  try {
    const study = await studyService.update(props.study.id, { status: next })
    emit('updated', study)
  } catch (e: unknown) {
    const data = (e as { response?: { data?: { status?: unknown } } })?.response?.data
    // The API refuses activation without a consent form; say it in our words.
    statusError.value = next === 'active' && data?.status
      ? t('research.team.summary.activationNeedsConsent')
      : extractApiError(e, t('common.errorSaving'))
  } finally {
    statusSaving.value = false
  }
}

async function save(payload: StudyWrite) {
  saving.value = true
  saveError.value = null
  try {
    const study = await studyService.update(props.study.id, payload)
    emit('updated', study)
    editing.value = false
    toast.success(t('common.saved'))
  } catch (e) {
    saveError.value = extractApiError(e, t('common.errorSaving'))
  } finally {
    saving.value = false
  }
}

async function remove() {
  const ok = await confirm({ message: t('research.team.summary.deleteConfirm'), danger: true, confirmLabel: t('common.delete') })
  if (!ok) return
  try {
    await studyService.remove(props.study.id)
    toast.success(t('research.team.summary.deleted'))
    router.push({ name: 'research-home' })
  } catch (e) {
    toast.error(extractApiError(e, t('research.team.summary.deleteError')))
  }
}

function formatDateTime(value: string | null) {
  if (!value) return t('research.team.summary.never')
  try {
    return new Date(value).toLocaleString(intlLocale(locale.value), {
      year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
    })
  } catch {
    return value
  }
}

const bySource = computed(() => {
  const rows = dashboard.value?.participants.by_source || []
  return {
    platform: rows.find((r) => r.source === 'platform')?.n ?? 0,
    package: rows.find((r) => r.source === 'package')?.n ?? 0,
  }
})

onMounted(load)
</script>

<template>
  <div class="space-y-6">
    <!-- Invitation -->
    <section class="rounded-lg bg-white p-5 shadow-sm space-y-2" aria-labelledby="inv-title">
      <h3 id="inv-title" class="font-semibold text-gray-900">{{ t('research.team.summary.invite') }}</h3>
      <p class="text-sm text-gray-600">{{ t('research.team.summary.inviteHelp') }}</p>
      <div class="flex flex-col gap-2 sm:flex-row sm:items-center">
        <code class="rounded bg-gray-100 px-3 py-2 text-lg tracking-widest">{{ study.join_code }}</code>
        <label for="join-url" class="sr-only">{{ t('research.team.summary.joinLink') }}</label>
        <input id="join-url" :value="joinUrl" readonly class="min-h-11 flex-grow rounded-lg border border-gray-300 bg-gray-50 px-3 text-sm" @focus="($event.target as HTMLInputElement).select()" />
        <AppButton variant="secondary" class="min-h-11" @click="copyJoin">{{ t('research.team.summary.copy') }}</AppButton>
      </div>
      <p v-if="study.status !== 'active'" class="text-sm text-amber-800">{{ t('research.team.summary.inviteInactive') }}</p>
    </section>

    <!-- Status -->
    <section class="rounded-lg bg-white p-5 shadow-sm space-y-2" aria-labelledby="status-title">
      <h3 id="status-title" class="font-semibold text-gray-900">{{ t('research.team.summary.statusTitle') }}</h3>
      <p class="text-gray-800">
        {{ t(`research.team.status.${study.status}`) }} — <span class="text-sm text-gray-600">{{ t(`research.team.statusHelp.${study.status}`) }}</span>
      </p>
      <div v-if="lead" class="flex flex-wrap gap-2">
        <AppButton
          v-for="next in NEXT_STATUS[study.status]"
          :key="next"
          :variant="next === 'closed' ? 'danger' : 'primary'"
          class="min-h-11"
          :loading="statusSaving"
          @click="setStatus(next)"
        >
          {{ t(`research.team.summary.statusAction.${next}`) }}
        </AppButton>
      </div>
      <p v-else class="text-sm text-gray-500">{{ t('research.team.leadOnly') }}</p>
      <p v-if="statusError" role="alert" class="text-sm text-red-700">{{ statusError }}</p>
    </section>

    <!-- Numbers -->
    <div v-if="loading" class="flex justify-center py-6"><BaseSpinner class="h-8 w-8 text-primary-600" /></div>
    <ErrorBanner v-else-if="error" :message="error" @retry="load" />
    <template v-else-if="dashboard">
      <dl class="grid grid-cols-2 gap-4 md:grid-cols-4">
        <div class="rounded-lg bg-white p-4 shadow-sm">
          <dt class="text-sm text-gray-600">{{ t('research.team.summary.participants') }}</dt>
          <dd class="text-3xl font-bold text-gray-900">{{ dashboard.participants.active }}</dd>
          <dd class="text-xs text-gray-500">{{ t('research.team.summary.bySource', bySource) }}</dd>
        </div>
        <div class="rounded-lg bg-white p-4 shadow-sm">
          <dt class="text-sm text-gray-600">{{ t('research.team.summary.revoked') }}</dt>
          <dd class="text-3xl font-bold text-gray-900">{{ dashboard.participants.revoked }}</dd>
        </div>
        <div class="rounded-lg bg-white p-4 shadow-sm">
          <dt class="text-sm text-gray-600">{{ t('research.team.summary.statements') }}</dt>
          <dd class="text-3xl font-bold text-gray-900">{{ dashboard.statements.total }}</dd>
          <dd class="text-xs text-gray-500">{{ t('research.team.summary.lastStatement', { when: formatDateTime(dashboard.statements.last) }) }}</dd>
        </div>
        <div class="rounded-lg bg-white p-4 shadow-sm">
          <dt class="text-sm text-gray-600">{{ t('research.team.summary.pendingReview') }}</dt>
          <dd class="text-3xl font-bold text-gray-900">{{ dashboard.campaigns.reduce((s, c) => s + c.pending_review, 0) }}</dd>
        </div>
      </dl>

      <section class="rounded-lg bg-white p-5 shadow-sm space-y-2" aria-labelledby="chart-title">
        <h3 id="chart-title" class="font-semibold text-gray-900">{{ t('research.team.summary.perDay') }}</h3>
        <p class="text-xs text-gray-500">{{ t('research.team.summary.perDayHelp') }}</p>
        <StatementsChart :per-day="dashboard.statements.per_day" />
      </section>

      <div class="grid grid-cols-1 gap-4 md:grid-cols-2">
        <section class="rounded-lg bg-white p-5 shadow-sm" aria-labelledby="sum-instr">
          <h3 id="sum-instr" class="mb-2 font-semibold text-gray-900">{{ t('research.team.tabs.instruments') }}</h3>
          <p v-if="!dashboard.instruments.length" class="text-sm text-gray-500">{{ t('research.team.summary.none') }}</p>
          <ul v-else class="space-y-1 text-sm">
            <li v-for="i in dashboard.instruments" :key="i.id" class="flex justify-between gap-2">
              <span>{{ i.title }} <span class="text-gray-500">({{ i.is_open ? t('research.team.instruments.open') : t('research.team.instruments.closed') }})</span></span>
              <span class="font-medium">{{ t('research.team.summary.responses', { n: i.responses }) }}</span>
            </li>
          </ul>
        </section>
        <section class="rounded-lg bg-white p-5 shadow-sm" aria-labelledby="sum-camp">
          <h3 id="sum-camp" class="mb-2 font-semibold text-gray-900">{{ t('research.team.tabs.campaigns') }}</h3>
          <p v-if="!dashboard.campaigns.length" class="text-sm text-gray-500">{{ t('research.team.summary.none') }}</p>
          <ul v-else class="space-y-1 text-sm">
            <li v-for="c in dashboard.campaigns" :key="c.id" class="flex justify-between gap-2">
              <span>{{ c.title }} <span class="text-gray-500">({{ t(`research.team.campaigns.status.${c.status}`) }})</span></span>
              <span class="font-medium">{{ t('research.team.summary.evidence', { n: c.evidence, pending: c.pending_review }) }}</span>
            </li>
          </ul>
        </section>
      </div>
    </template>

    <!-- Settings -->
    <section class="rounded-lg bg-white p-5 shadow-sm space-y-3" aria-labelledby="settings-title">
      <div class="flex items-center justify-between gap-2">
        <h3 id="settings-title" class="font-semibold text-gray-900">{{ t('research.team.summary.settings') }}</h3>
        <AppButton v-if="lead && !editing" variant="ghost" class="min-h-11" @click="editing = true">{{ t('common.edit') }}</AppButton>
      </div>
      <StudySettingsForm
        v-if="editing"
        :initial="study"
        :submitting="saving"
        :error="saveError"
        :submit-label="t('common.save')"
        @submit="save"
        @cancel="editing = false"
      />
      <dl v-else class="grid grid-cols-1 gap-3 text-sm sm:grid-cols-2">
        <div class="sm:col-span-2"><dt class="font-medium text-gray-900">{{ t('research.team.settings.question') }}</dt><dd class="text-gray-700">{{ study.research_question }}</dd></div>
        <div v-if="study.description" class="sm:col-span-2"><dt class="font-medium text-gray-900">{{ t('research.team.settings.description') }}</dt><dd class="whitespace-pre-line text-gray-700">{{ study.description }}</dd></div>
        <div><dt class="font-medium text-gray-900">{{ t('research.team.settings.cities') }}</dt><dd class="text-gray-700">{{ study.cities_detail.map((c) => c.name).join(' · ') }}</dd></div>
        <div><dt class="font-medium text-gray-900">{{ t('research.team.settings.ethics') }}</dt><dd class="text-gray-700">{{ study.ethics_reference || '—' }}</dd></div>
        <div><dt class="font-medium text-gray-900">{{ t('research.team.settings.startsAt') }}</dt><dd class="text-gray-700">{{ study.starts_at || '—' }}</dd></div>
        <div><dt class="font-medium text-gray-900">{{ t('research.team.settings.endsAt') }}</dt><dd class="text-gray-700">{{ study.ends_at || '—' }}</dd></div>
      </dl>
      <div v-if="lead && !editing" class="border-t border-gray-100 pt-3">
        <AppButton variant="ghost" class="min-h-11 !text-red-700" @click="remove">{{ t('research.team.summary.delete') }}</AppButton>
        <p class="text-xs text-gray-500">{{ t('research.team.summary.deleteHelp') }}</p>
      </div>
    </section>
  </div>
</template>
