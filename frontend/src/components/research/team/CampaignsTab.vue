<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { campaignService } from '@/services/research'
import { useConfirm, useToast } from '@/composables/useDialogs'
import { canWriteData } from '@/composables/useResearchRole'
import { extractApiError } from '@/utils/apiError'
import { normaliseObservationForm, validateObservationForm, type ValidationKey } from '@/utils/researchForms'
import AppButton from '@/components/common/AppButton.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import ObservationFormBuilder from './ObservationFormBuilder.vue'
import EvidenceReview from './EvidenceReview.vue'
import type { Campaign, CampaignStatus, CampaignWrite, ObservationField, Study } from '@/types/research'

const props = defineProps<{ study: Study }>()
const { t } = useI18n()
const { confirm } = useConfirm()
const toast = useToast()

const campaigns = ref<Campaign[]>([])
const loading = ref(true)
const error = ref<string | null>(null)
const editing = ref<Campaign | 'new' | null>(null)
const reviewing = ref<string | null>(null)
const saving = ref(false)
const saveError = ref<string | null>(null)
const builderErrors = ref<Record<string, ValidationKey>>({})
const STATUSES: CampaignStatus[] = ['draft', 'open', 'closed']

const draft = reactive({
  title: '',
  question: '',
  instructions: '',
  city: '',
  status: 'draft' as CampaignStatus,
  starts_at: '',
  ends_at: '',
  observation_form: [] as ObservationField[],
})

const canWrite = computed(() => canWriteData(props.study.my_role))

/** ISO → value for <input type="datetime-local"> (local time). */
function toLocalInput(iso: string | null): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function fromLocalInput(value: string): string | null {
  if (!value) return null
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? null : d.toISOString()
}

async function load() {
  loading.value = true
  error.value = null
  try {
    campaigns.value = await campaignService.list(props.study.id)
  } catch (e) {
    error.value = extractApiError(e, t('common.errorLoading'))
  } finally {
    loading.value = false
  }
}

function start(campaign: Campaign | 'new') {
  const c = campaign === 'new' ? null : campaign
  draft.title = c?.title ?? ''
  draft.question = c?.question ?? ''
  draft.instructions = c?.instructions ?? ''
  draft.city = c?.city ?? props.study.cities[0] ?? ''
  draft.status = c?.status ?? 'draft'
  draft.starts_at = toLocalInput(c?.starts_at ?? null)
  draft.ends_at = toLocalInput(c?.ends_at ?? null)
  draft.observation_form = (c?.observation_form ?? []).map((f) => ({ ...f, options: f.options?.map((o) => ({ ...o })) }))
  builderErrors.value = {}
  saveError.value = null
  editing.value = campaign
}

async function save() {
  saveError.value = null
  if (!draft.title.trim() || !draft.question.trim() || !draft.city) {
    saveError.value = t('research.team.campaigns.missing')
    return
  }
  builderErrors.value = validateObservationForm(draft.observation_form)
  if (Object.keys(builderErrors.value).length) {
    saveError.value = t('research.team.campaigns.fixForm')
    return
  }
  const payload: CampaignWrite = {
    study: props.study.id,
    city: draft.city,
    title: draft.title.trim(),
    question: draft.question.trim(),
    instructions: draft.instructions.trim(),
    status: draft.status,
    starts_at: fromLocalInput(draft.starts_at),
    ends_at: fromLocalInput(draft.ends_at),
    observation_form: normaliseObservationForm(draft.observation_form),
  }
  saving.value = true
  try {
    if (editing.value === 'new') await campaignService.create(payload)
    else if (editing.value) await campaignService.update(editing.value.id, payload)
    editing.value = null
    toast.success(t('common.saved'))
    await load()
  } catch (e) {
    saveError.value = extractApiError(e, t('common.errorSaving'))
  } finally {
    saving.value = false
  }
}

async function remove(campaign: Campaign) {
  const message = campaign.evidence_count
    ? t('research.team.campaigns.deleteWithEvidence', { n: campaign.evidence_count })
    : t('research.team.campaigns.deleteConfirm', { title: campaign.title })
  if (!(await confirm({ message, danger: true, confirmLabel: t('common.delete') }))) return
  try {
    await campaignService.remove(campaign.id)
    await load()
  } catch (e) {
    toast.error(extractApiError(e, t('common.errorSaving')))
  }
}

function cityName(slug: string) {
  return props.study.cities_detail.find((c) => c.slug === slug)?.name ?? slug
}

onMounted(load)
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
      <p class="text-sm text-gray-700">{{ t('research.team.campaigns.intro') }}</p>
      <AppButton v-if="canWrite && !editing" class="min-h-11" @click="start('new')">{{ t('research.team.campaigns.new') }}</AppButton>
    </div>

    <form v-if="editing" class="rounded-lg bg-white p-5 shadow-sm space-y-4" novalidate @submit.prevent="save">
      <h3 class="font-semibold text-gray-900">{{ editing === 'new' ? t('research.team.campaigns.new') : editing.title }}</h3>
      <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div class="sm:col-span-2">
          <label for="cp-title" class="block text-sm font-medium text-gray-900">{{ t('research.team.campaigns.titleField') }} *</label>
          <input id="cp-title" v-model="draft.title" type="text" maxlength="200" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3" />
        </div>
        <div class="sm:col-span-2">
          <label for="cp-question" class="block text-sm font-medium text-gray-900">{{ t('research.team.campaigns.question') }} *</label>
          <textarea id="cp-question" v-model="draft.question" rows="2" class="mt-1 block w-full rounded-lg border border-gray-300 px-3 py-2" />
        </div>
        <div class="sm:col-span-2">
          <label for="cp-instr" class="block text-sm font-medium text-gray-900">{{ t('research.team.campaigns.instructions') }}</label>
          <textarea id="cp-instr" v-model="draft.instructions" rows="3" class="mt-1 block w-full rounded-lg border border-gray-300 px-3 py-2" />
        </div>
        <div>
          <label for="cp-city" class="block text-sm font-medium text-gray-900">{{ t('research.team.campaigns.city') }} *</label>
          <select id="cp-city" v-model="draft.city" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3">
            <option v-for="c in study.cities_detail" :key="c.slug" :value="c.slug">{{ c.name }}</option>
          </select>
        </div>
        <div>
          <label for="cp-status" class="block text-sm font-medium text-gray-900">{{ t('common.status') }}</label>
          <select id="cp-status" v-model="draft.status" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3" aria-describedby="cp-status-help">
            <option v-for="s in STATUSES" :key="s" :value="s">{{ t(`research.team.campaigns.status.${s}`) }}</option>
          </select>
          <p id="cp-status-help" class="mt-1 text-xs text-gray-500">{{ t('research.team.campaigns.statusHelp') }}</p>
        </div>
        <div>
          <label for="cp-start" class="block text-sm font-medium text-gray-900">{{ t('research.team.campaigns.startsAt') }}</label>
          <input id="cp-start" v-model="draft.starts_at" type="datetime-local" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3" />
        </div>
        <div>
          <label for="cp-end" class="block text-sm font-medium text-gray-900">{{ t('research.team.campaigns.endsAt') }}</label>
          <input id="cp-end" v-model="draft.ends_at" type="datetime-local" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3" />
        </div>
      </div>
      <ObservationFormBuilder v-model="draft.observation_form" :errors="builderErrors" />
      <p v-if="editing !== 'new' && editing.evidence_count" class="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">{{ t('research.team.campaigns.formChangeWarning') }}</p>
      <p v-if="saveError" role="alert" class="text-sm text-red-700">{{ saveError }}</p>
      <div class="flex gap-2">
        <AppButton type="submit" class="min-h-11" :loading="saving">{{ t('common.save') }}</AppButton>
        <AppButton variant="ghost" class="min-h-11" @click="editing = null">{{ t('common.cancel') }}</AppButton>
      </div>
    </form>

    <div v-if="loading" class="flex justify-center py-6"><BaseSpinner class="h-8 w-8 text-primary-600" /></div>
    <ErrorBanner v-else-if="error" :message="error" @retry="load" />
    <p v-else-if="!campaigns.length" class="text-gray-600">{{ t('research.team.campaigns.none') }}</p>
    <ul v-else class="space-y-3">
      <li v-for="campaign in campaigns" :key="campaign.id" class="rounded-lg bg-white p-5 shadow-sm space-y-3">
        <div class="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <h3 class="font-semibold text-gray-900">{{ campaign.title }}</h3>
            <p class="text-sm text-gray-600">{{ campaign.question }}</p>
            <p class="mt-1 text-xs text-gray-500">
              {{ t(`research.team.campaigns.status.${campaign.status}`) }} · {{ cityName(campaign.city) }} ·
              {{ t('research.team.campaigns.fieldCount', { n: campaign.observation_form.length }) }} ·
              {{ t('research.team.campaigns.evidenceCount', { n: campaign.evidence_count }) }}
            </p>
          </div>
          <div class="flex flex-wrap gap-1">
            <AppButton variant="secondary" size="sm" class="min-h-11" :aria-expanded="reviewing === campaign.id" @click="reviewing = reviewing === campaign.id ? null : campaign.id">
              {{ reviewing === campaign.id ? t('research.team.campaigns.hideEvidence') : t('research.team.campaigns.reviewEvidence') }}
            </AppButton>
            <template v-if="canWrite">
              <AppButton variant="ghost" size="sm" class="min-h-11" @click="start(campaign)">{{ t('common.edit') }}</AppButton>
              <AppButton variant="ghost" size="sm" class="min-h-11 !text-red-700" @click="remove(campaign)">{{ t('common.delete') }}</AppButton>
            </template>
          </div>
        </div>
        <EvidenceReview v-if="reviewing === campaign.id" :campaign="campaign" :role="study.my_role" />
      </li>
    </ul>
  </div>
</template>
