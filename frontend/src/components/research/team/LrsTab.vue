<script setup lang="ts">
import { intlLocale } from '@/i18n/locale'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { lrsCredentialService } from '@/services/research'
import { useConfirm, useToast } from '@/composables/useDialogs'
import { canWriteData } from '@/composables/useResearchRole'
import { extractApiError } from '@/utils/apiError'
import { apiBaseUrl } from '@/utils/apiUrl'
import { copyText } from '@/utils/clipboard'
import AppButton from '@/components/common/AppButton.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import type { LRSCredential, LRSCredentialCreated, Study } from '@/types/research'

/**
 * LRS credentials: write-only HTTP Basic key/secret pairs that exported
 * SCORM/cmi5 packages use to report xAPI statements for this study.
 */
const props = defineProps<{ study: Study }>()
const { t, locale } = useI18n()
const { confirm } = useConfirm()
const toast = useToast()

const credentials = ref<LRSCredential[]>([])
const loading = ref(true)
const error = ref<string | null>(null)
const label = ref('')
const expiresAt = ref('')
const creating = ref(false)
const createError = ref<string | null>(null)
/** The freshly created credential — the only time its secret is visible. */
const created = ref<LRSCredentialCreated | null>(null)

const canManage = computed(() => canWriteData(props.study.my_role))
const endpoint = computed(() => {
  const base = apiBaseUrl().replace(/\/+$/, '')
  try {
    return new URL(`${base}/xapi/`, window.location.origin).toString()
  } catch {
    return `${base}/xapi/`
  }
})

async function load() {
  loading.value = true
  error.value = null
  try {
    credentials.value = await lrsCredentialService.list(props.study.id)
  } catch (e) {
    error.value = extractApiError(e, t('common.errorLoading'))
  } finally {
    loading.value = false
  }
}

async function create() {
  createError.value = null
  if (!label.value.trim()) {
    createError.value = t('research.team.lrs.labelRequired')
    return
  }
  creating.value = true
  try {
    created.value = await lrsCredentialService.create({
      study: props.study.id,
      label: label.value.trim(),
      expires_at: expiresAt.value ? new Date(`${expiresAt.value}T23:59:59`).toISOString() : null,
    })
    label.value = ''
    expiresAt.value = ''
    await load()
  } catch (e) {
    createError.value = extractApiError(e, t('common.errorSaving'))
  } finally {
    creating.value = false
  }
}

async function copy(text: string) {
  if (await copyText(text)) toast.success(t('research.team.summary.copied'))
  else toast.error(t('research.team.summary.copyFailed'))
}

async function revoke(credential: LRSCredential) {
  if (!(await confirm({ message: t('research.team.lrs.revokeConfirm', { label: credential.label }), danger: true, confirmLabel: t('research.team.lrs.revoke') }))) return
  try {
    await lrsCredentialService.revoke(credential.id)
    await load()
  } catch (e) {
    toast.error(extractApiError(e, t('common.errorSaving')))
  }
}

function formatDate(value: string | null) {
  if (!value) return '—'
  try {
    return new Date(value).toLocaleString(intlLocale(locale.value), { year: 'numeric', month: 'short', day: 'numeric' })
  } catch {
    return value
  }
}

function state(c: LRSCredential) {
  if (c.revoked_at) return 'revoked'
  if (c.expires_at && new Date(c.expires_at) < new Date()) return 'expired'
  return 'active'
}

onMounted(load)
</script>

<template>
  <div class="space-y-4">
    <div class="rounded-lg bg-white p-5 shadow-sm space-y-2 text-sm text-gray-700">
      <p>{{ t('research.team.lrs.intro') }}</p>
      <p>
        <span class="font-medium text-gray-900">{{ t('research.team.lrs.endpoint') }}:</span>
        <code class="break-all rounded bg-gray-100 px-1">{{ endpoint }}</code>
        <button type="button" class="ml-2 min-h-11 text-primary-700 underline" @click="copy(endpoint)">{{ t('research.team.summary.copy') }}</button>
      </p>
      <p class="text-xs text-gray-500">{{ t('research.team.lrs.privacy') }}</p>
    </div>

    <!-- Shown once -->
    <div v-if="created" role="alert" class="rounded-lg border-2 border-amber-400 bg-amber-50 p-5 space-y-3">
      <p class="font-semibold text-amber-900">{{ t('research.team.lrs.secretWarning') }}</p>
      <dl class="space-y-2 text-sm">
        <div>
          <dt class="font-medium text-gray-900">{{ t('research.team.lrs.key') }}</dt>
          <dd class="flex flex-wrap items-center gap-2"><code class="break-all rounded bg-white px-2 py-1">{{ created.key }}</code>
            <AppButton variant="secondary" size="sm" class="min-h-11" @click="copy(created.key)">{{ t('research.team.summary.copy') }}</AppButton></dd>
        </div>
        <div>
          <dt class="font-medium text-gray-900">{{ t('research.team.lrs.secret') }}</dt>
          <dd class="flex flex-wrap items-center gap-2"><code class="break-all rounded bg-white px-2 py-1">{{ created.secret }}</code>
            <AppButton variant="secondary" size="sm" class="min-h-11" @click="copy(created.secret)">{{ t('research.team.summary.copy') }}</AppButton></dd>
        </div>
      </dl>
      <AppButton class="min-h-11" @click="created = null">{{ t('research.team.lrs.savedIt') }}</AppButton>
    </div>

    <form v-if="canManage" class="rounded-lg bg-white p-5 shadow-sm space-y-3" novalidate @submit.prevent="create">
      <h3 class="font-semibold text-gray-900">{{ t('research.team.lrs.new') }}</h3>
      <div class="grid grid-cols-1 gap-3 sm:grid-cols-[2fr_1fr_auto] sm:items-end">
        <div>
          <label for="lrs-label" class="block text-sm font-medium text-gray-900">{{ t('research.team.lrs.label') }}</label>
          <input id="lrs-label" v-model="label" type="text" maxlength="200" :placeholder="t('research.team.lrs.labelPlaceholder')" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3" />
        </div>
        <div>
          <label for="lrs-exp" class="block text-sm font-medium text-gray-900">{{ t('research.team.lrs.expires') }}</label>
          <input id="lrs-exp" v-model="expiresAt" type="date" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3" />
        </div>
        <AppButton type="submit" class="min-h-11" :loading="creating">{{ t('research.team.lrs.create') }}</AppButton>
      </div>
      <p v-if="createError" role="alert" class="text-sm text-red-700">{{ createError }}</p>
    </form>
    <p v-else class="text-sm text-gray-500">{{ t('research.team.lrs.assistantNote') }}</p>

    <div v-if="loading" class="flex justify-center py-6"><BaseSpinner class="h-8 w-8 text-primary-600" /></div>
    <ErrorBanner v-else-if="error" :message="error" @retry="load" />
    <p v-else-if="!credentials.length" class="text-gray-600">{{ t('research.team.lrs.none') }}</p>
    <ul v-else class="divide-y divide-gray-100 rounded-lg bg-white shadow-sm">
      <li v-for="c in credentials" :key="c.id" class="flex flex-col gap-2 p-4 sm:flex-row sm:items-center sm:justify-between">
        <div class="text-sm">
          <p class="font-medium text-gray-900">{{ c.label }} <code class="text-xs text-gray-500">{{ c.key }}</code></p>
          <p class="text-gray-600">
            {{ t(`research.team.lrs.state.${state(c)}`) }} ·
            {{ t('research.team.lrs.createdAt', { date: formatDate(c.created_at) }) }} ·
            {{ t('research.team.lrs.lastUsed', { date: formatDate(c.last_used_at) }) }}
            <template v-if="c.expires_at"> · {{ t('research.team.lrs.expiresAt', { date: formatDate(c.expires_at) }) }}</template>
          </p>
        </div>
        <AppButton v-if="canManage && state(c) === 'active'" variant="danger" size="sm" class="min-h-11" @click="revoke(c)">{{ t('research.team.lrs.revoke') }}</AppButton>
      </li>
    </ul>
  </div>
</template>
