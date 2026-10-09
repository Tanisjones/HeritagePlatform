<script setup lang="ts">
import { intlLocale } from '@/i18n/locale'
import { computed, onMounted, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { consentFormService } from '@/services/research'
import { useConfirm, useToast } from '@/composables/useDialogs'
import { canWriteData } from '@/composables/useResearchRole'
import { extractApiError } from '@/utils/apiError'
import AppButton from '@/components/common/AppButton.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import type { ConsentForm, Study } from '@/types/research'

/**
 * Consent versions. A version is immutable once anyone accepted it; changes
 * then go into a new version, and participants are asked to accept again.
 */
const props = defineProps<{ study: Study }>()
const { t, locale } = useI18n()
const { confirm } = useConfirm()
const toast = useToast()

const forms = ref<ConsentForm[]>([])
const loading = ref(true)
const error = ref<string | null>(null)
/** null = closed; 'new' = new version; number = editing that id. */
const editing = ref<'new' | number | null>(null)
const saving = ref(false)
const formError = ref<string | null>(null)
const draft = reactive({ title: '', body: '', data_uses: [] as string[], allows_ai_processing: false })

const canWrite = computed(() => canWriteData(props.study.my_role))
const sorted = computed(() => [...forms.value].sort((a, b) => b.version - a.version))
const current = computed(() => sorted.value[0] ?? null)

async function load() {
  loading.value = true
  error.value = null
  try {
    forms.value = await consentFormService.list(props.study.id)
  } catch (e) {
    error.value = extractApiError(e, t('common.errorLoading'))
  } finally {
    loading.value = false
  }
}

function startNew() {
  const base = current.value
  draft.title = base?.title ?? t('research.team.consent.defaultTitle')
  draft.body = base?.body ?? ''
  draft.data_uses = [...(base?.data_uses ?? [])]
  draft.allows_ai_processing = base?.allows_ai_processing ?? false
  formError.value = null
  editing.value = 'new'
}

function startEdit(form: ConsentForm) {
  draft.title = form.title
  draft.body = form.body
  draft.data_uses = [...form.data_uses]
  draft.allows_ai_processing = form.allows_ai_processing
  formError.value = null
  editing.value = form.id
}

function addUse() {
  draft.data_uses.push('')
}

async function save() {
  formError.value = null
  const payload = {
    study: props.study.id,
    title: draft.title.trim(),
    body: draft.body.trim(),
    data_uses: draft.data_uses.map((u) => u.trim()).filter(Boolean),
    allows_ai_processing: draft.allows_ai_processing,
  }
  if (!payload.title || !payload.body) {
    formError.value = t('research.team.consent.missing')
    return
  }
  saving.value = true
  try {
    if (editing.value === 'new') await consentFormService.create(payload)
    else if (typeof editing.value === 'number') await consentFormService.update(editing.value, payload)
    editing.value = null
    toast.success(t('common.saved'))
    await load()
  } catch (e) {
    formError.value = extractApiError(e, t('common.errorSaving'))
  } finally {
    saving.value = false
  }
}

async function remove(form: ConsentForm) {
  if (!(await confirm({ message: t('research.team.consent.deleteConfirm', { version: form.version }), danger: true, confirmLabel: t('common.delete') }))) return
  try {
    await consentFormService.remove(form.id)
    await load()
  } catch (e) {
    toast.error(extractApiError(e, t('common.errorSaving')))
  }
}

function formatDate(value: string) {
  try {
    return new Date(value).toLocaleDateString(intlLocale(locale.value))
  } catch {
    return value
  }
}

onMounted(load)
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
      <p class="text-sm text-gray-700">{{ t('research.team.consent.intro') }}</p>
      <AppButton v-if="canWrite && editing === null" class="min-h-11" @click="startNew">{{ t('research.team.consent.newVersion') }}</AppButton>
    </div>

    <form v-if="editing !== null" class="rounded-lg bg-white p-5 shadow-sm space-y-4" novalidate @submit.prevent="save">
      <h3 class="font-semibold text-gray-900">
        {{ editing === 'new' ? t('research.team.consent.newVersion') : t('research.team.consent.editVersion') }}
      </h3>
      <p v-if="editing === 'new' && current?.is_locked" class="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">{{ t('research.team.consent.reconsentWarning') }}</p>
      <div>
        <label for="cf-title" class="block text-sm font-medium text-gray-900">{{ t('research.team.consent.title') }} *</label>
        <input id="cf-title" v-model="draft.title" type="text" maxlength="200" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3" />
      </div>
      <div>
        <label for="cf-body" class="block text-sm font-medium text-gray-900">{{ t('research.team.consent.body') }} *</label>
        <textarea id="cf-body" v-model="draft.body" rows="10" class="mt-1 block w-full rounded-lg border border-gray-300 px-3 py-2" />
        <p class="mt-1 text-xs text-gray-500">{{ t('research.team.consent.bodyHelp') }}</p>
      </div>
      <fieldset class="space-y-2">
        <legend class="text-sm font-medium text-gray-900">{{ t('research.team.consent.dataUses') }}</legend>
        <div v-for="(_, i) in draft.data_uses" :key="i" class="flex gap-2">
          <label :for="`cf-use-${i}`" class="sr-only">{{ t('research.team.consent.dataUseN', { n: i + 1 }) }}</label>
          <input :id="`cf-use-${i}`" v-model="draft.data_uses[i]" type="text" class="min-h-11 flex-grow rounded-lg border border-gray-300 px-3" />
          <AppButton variant="ghost" class="min-h-11" :aria-label="t('research.team.consent.removeUse', { n: i + 1 })" @click="draft.data_uses.splice(i, 1)">×</AppButton>
        </div>
        <AppButton variant="ghost" size="sm" class="min-h-11" @click="addUse">+ {{ t('research.team.consent.addUse') }}</AppButton>
      </fieldset>
      <div class="flex items-start gap-3">
        <input id="cf-ai" v-model="draft.allows_ai_processing" type="checkbox" class="mt-1 h-5 w-5" />
        <label for="cf-ai" class="text-sm text-gray-900">{{ t('research.team.consent.allowsAi') }}</label>
      </div>
      <p v-if="formError" role="alert" class="text-sm text-red-700">{{ formError }}</p>
      <div class="flex gap-2">
        <AppButton type="submit" class="min-h-11" :loading="saving">{{ t('common.save') }}</AppButton>
        <AppButton variant="ghost" class="min-h-11" @click="editing = null">{{ t('common.cancel') }}</AppButton>
      </div>
    </form>

    <div v-if="loading" class="flex justify-center py-6"><BaseSpinner class="h-8 w-8 text-primary-600" /></div>
    <ErrorBanner v-else-if="error" :message="error" @retry="load" />
    <p v-else-if="!forms.length" class="rounded-lg bg-amber-50 p-4 text-amber-900">{{ t('research.team.consent.none') }}</p>
    <ul v-else class="space-y-3">
      <li v-for="form in sorted" :key="form.id" class="rounded-lg bg-white p-5 shadow-sm space-y-2">
        <div class="flex flex-wrap items-center gap-2">
          <h3 class="font-semibold text-gray-900">v{{ form.version }} · {{ form.title }}</h3>
          <span v-if="form.id === current?.id" class="rounded-full bg-primary-100 px-2 py-0.5 text-xs text-primary-900">{{ t('research.team.consent.current') }}</span>
          <span v-if="form.is_locked" class="rounded-full bg-gray-200 px-2 py-0.5 text-xs text-gray-800">🔒 {{ t('research.team.consent.locked') }}</span>
          <span class="text-xs text-gray-500">{{ formatDate(form.created_at) }}</span>
        </div>
        <details>
          <summary class="min-h-11 cursor-pointer py-2 text-sm text-primary-700">{{ t('research.team.consent.showText') }}</summary>
          <p class="whitespace-pre-line text-sm text-gray-800">{{ form.body }}</p>
          <ul v-if="form.data_uses.length" class="mt-2 list-disc pl-6 text-sm text-gray-700">
            <li v-for="(use, i) in form.data_uses" :key="i">{{ use }}</li>
          </ul>
          <p class="mt-2 text-xs text-gray-600">{{ form.allows_ai_processing ? t('research.team.consent.aiYes') : t('research.team.consent.aiNo') }}</p>
        </details>
        <div v-if="canWrite && !form.is_locked && editing === null" class="flex gap-2">
          <AppButton variant="ghost" size="sm" class="min-h-11" @click="startEdit(form)">{{ t('common.edit') }}</AppButton>
          <AppButton variant="ghost" size="sm" class="min-h-11 !text-red-700" @click="remove(form)">{{ t('common.delete') }}</AppButton>
        </div>
        <p v-else-if="form.is_locked" class="text-xs text-gray-500">{{ t('research.team.consent.lockedHelp') }}</p>
      </li>
    </ul>
  </div>
</template>
