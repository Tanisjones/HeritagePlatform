<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { instrumentService } from '@/services/research'
import { useConfirm, useToast } from '@/composables/useDialogs'
import { canWriteData } from '@/composables/useResearchRole'
import { extractApiError } from '@/utils/apiError'
import AppButton from '@/components/common/AppButton.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import InstrumentEditor from './InstrumentEditor.vue'
import type { Instrument, InstrumentWrite, Study } from '@/types/research'

const props = defineProps<{ study: Study }>()
const { t } = useI18n()
const { confirm } = useConfirm()
const toast = useToast()

const instruments = ref<Instrument[]>([])
const loading = ref(true)
const error = ref<string | null>(null)
const editing = ref<Instrument | 'new' | null>(null)
const saving = ref(false)
const saveError = ref<string | null>(null)

const canWrite = computed(() => canWriteData(props.study.my_role))

async function load() {
  loading.value = true
  error.value = null
  try {
    instruments.value = await instrumentService.list(props.study.id)
  } catch (e) {
    error.value = extractApiError(e, t('common.errorLoading'))
  } finally {
    loading.value = false
  }
}

async function save(payload: InstrumentWrite) {
  saving.value = true
  saveError.value = null
  try {
    if (editing.value === 'new') await instrumentService.create(payload)
    else if (editing.value) await instrumentService.update(editing.value.id, payload)
    editing.value = null
    toast.success(t('common.saved'))
    await load()
  } catch (e) {
    saveError.value = extractApiError(e, t('common.errorSaving'))
  } finally {
    saving.value = false
  }
}

async function toggleOpen(instrument: Instrument) {
  try {
    await instrumentService.update(instrument.id, { is_open: !instrument.is_open })
    await load()
  } catch (e) {
    toast.error(extractApiError(e, t('common.errorSaving')))
  }
}

async function remove(instrument: Instrument) {
  if (!(await confirm({ message: t('research.team.instruments.deleteConfirm', { title: instrument.title }), danger: true, confirmLabel: t('common.delete') }))) return
  try {
    await instrumentService.remove(instrument.id)
    await load()
  } catch (e) {
    toast.error(extractApiError(e, t('common.errorSaving')))
  }
}

onMounted(load)
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
      <p class="text-sm text-gray-700">{{ t('research.team.instruments.intro') }}</p>
      <AppButton v-if="canWrite && !editing" class="min-h-11" @click="editing = 'new'; saveError = null">{{ t('research.team.instruments.new') }}</AppButton>
    </div>

    <section v-if="editing" class="rounded-lg bg-white p-5 shadow-sm">
      <h3 class="mb-4 font-semibold text-gray-900">{{ editing === 'new' ? t('research.team.instruments.new') : editing.title }}</h3>
      <InstrumentEditor
        :key="editing === 'new' ? 'new' : editing.id"
        :study-id="study.id"
        :instrument="editing === 'new' ? null : editing"
        :saving="saving"
        :error="saveError"
        @save="save"
        @cancel="editing = null"
      />
    </section>

    <div v-if="loading" class="flex justify-center py-6"><BaseSpinner class="h-8 w-8 text-primary-600" /></div>
    <ErrorBanner v-else-if="error" :message="error" @retry="load" />
    <p v-else-if="!instruments.length" class="text-gray-600">{{ t('research.team.instruments.none') }}</p>
    <ul v-else class="space-y-3">
      <li v-for="instrument in instruments" :key="instrument.id" class="rounded-lg bg-white p-5 shadow-sm">
        <div class="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <h3 class="font-semibold text-gray-900">{{ instrument.title }} <code class="text-xs text-gray-500">{{ instrument.code }}</code></h3>
            <p class="text-sm text-gray-600">
              {{ t(`research.team.instruments.kinds.${instrument.kind}`) }} ·
              {{ t('research.team.instruments.itemCount', { n: instrument.items.length }) }} ·
              {{ t('research.team.summary.responses', { n: instrument.response_count }) }}
            </p>
            <div class="mt-1 flex flex-wrap gap-2 text-xs">
              <span class="rounded-full px-2 py-0.5" :class="instrument.is_open ? 'bg-green-100 text-green-800' : 'bg-gray-100 text-gray-700'">
                {{ instrument.is_open ? t('research.team.instruments.open') : t('research.team.instruments.closed') }}
              </span>
              <span v-if="instrument.is_locked" class="rounded-full bg-gray-200 px-2 py-0.5 text-gray-800">🔒 {{ t('research.team.instruments.locked') }}</span>
            </div>
          </div>
          <div v-if="canWrite" class="flex flex-wrap gap-1">
            <AppButton variant="ghost" size="sm" class="min-h-11" @click="toggleOpen(instrument)">
              {{ instrument.is_open ? t('research.team.instruments.close') : t('research.team.instruments.openAction') }}
            </AppButton>
            <AppButton variant="ghost" size="sm" class="min-h-11" @click="editing = instrument; saveError = null">{{ t('common.edit') }}</AppButton>
            <AppButton v-if="!instrument.is_locked" variant="ghost" size="sm" class="min-h-11 !text-red-700" @click="remove(instrument)">{{ t('common.delete') }}</AppButton>
          </div>
        </div>
        <details v-if="instrument.items.length" class="mt-2">
          <summary class="min-h-11 cursor-pointer py-2 text-sm text-primary-700">{{ t('research.team.instruments.showItems') }}</summary>
          <ol class="list-decimal space-y-1 pl-6 text-sm text-gray-800">
            <li v-for="item in instrument.items" :key="item.code">
              <code class="text-xs text-gray-500">{{ item.code }}</code> {{ item.prompt }}
              <span class="text-xs text-gray-500">({{ t(`research.team.itemTypes.${item.item_type}`) }}{{ item.required ? '' : ', ' + t('research.team.instruments.optional') }})</span>
            </li>
          </ol>
        </details>
      </li>
    </ul>
  </div>
</template>
