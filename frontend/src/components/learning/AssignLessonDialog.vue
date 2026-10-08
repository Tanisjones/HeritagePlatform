<script setup lang="ts">
/**
 * V3 Fase 1B — assign a lesson plan to one of my groups
 * (POST /learning/assignments/ {group, lesson, opens_at, due_at, max_attempts}).
 * The server only accepts lessons the teacher can see and groups they own.
 */
import { computed, nextTick, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { assignmentService, fetchAllPages, learningGroupService } from '@/services/learning'
import { extractApiError } from '@/utils/apiError'
import { fromDatetimeLocal, toDatetimeLocal } from '@/utils/learning'
import { useToast } from '@/composables/useDialogs'
import type { Assignment, LearningGroup } from '@/types/learning'
import AppButton from '@/components/common/AppButton.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'

const props = defineProps<{ open: boolean; lessonId: string; lessonTitle?: string }>()
const emit = defineEmits<{ close: []; assigned: [assignment: Assignment] }>()

const { t } = useI18n()
const toast = useToast()
const uid = useId()

const groups = ref<LearningGroup[]>([])
const loading = ref(false)
const loadError = ref<string | null>(null)
const groupId = ref('')
const opensAt = ref('')
const dueAt = ref('')
const maxAttempts = ref<number | string>(1)
const errors = ref<{ group?: boolean; due?: boolean; attempts?: boolean }>({})
const saving = ref(false)
const saveError = ref<string | null>(null)
const dialogRef = ref<HTMLElement | null>(null)

async function loadGroups() {
  loading.value = true
  loadError.value = null
  try {
    groups.value = await fetchAllPages<LearningGroup>((page) => learningGroupService.list({ page }))
    if (!groupId.value) groupId.value = groups.value[0]?.id ?? ''
  } catch (e) {
    loadError.value = extractApiError(e)
  } finally {
    loading.value = false
  }
}

watch(
  () => props.open,
  async (isOpen) => {
    if (!isOpen) return
    opensAt.value = toDatetimeLocal(new Date())
    dueAt.value = ''
    maxAttempts.value = 1
    errors.value = {}
    saveError.value = null
    void loadGroups()
    await nextTick()
    dialogRef.value?.querySelector<HTMLElement>('select, input, button')?.focus()
  },
  { immediate: true },
)

const hasGroups = computed(() => groups.value.length > 0)

function validate(): boolean {
  const e: typeof errors.value = {}
  if (!groupId.value) e.group = true
  const opens = fromDatetimeLocal(opensAt.value)
  const due = fromDatetimeLocal(dueAt.value)
  if (opens && due && new Date(due) <= new Date(opens)) e.due = true
  const attempts = Number(maxAttempts.value)
  if (!Number.isInteger(attempts) || attempts < 0) e.attempts = true
  errors.value = e
  return !Object.keys(e).length
}

async function submit() {
  if (!validate()) return
  saving.value = true
  saveError.value = null
  try {
    const opens = fromDatetimeLocal(opensAt.value)
    const created = (
      await assignmentService.create({
        group: groupId.value,
        lesson: props.lessonId,
        ...(opens ? { opens_at: opens } : {}),
        due_at: fromDatetimeLocal(dueAt.value),
        max_attempts: Number(maxAttempts.value),
      })
    ).data
    toast.success(t('learning.assign.done', { group: created.group_title }))
    emit('assigned', created)
    emit('close')
  } catch (e) {
    saveError.value = extractApiError(e, t('common.errorSaving'))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div
    v-if="open"
    class="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/40 sm:p-4"
    @click.self="emit('close')"
    @keydown.esc="emit('close')"
  >
    <div
      ref="dialogRef"
      class="bg-white w-full sm:max-w-md rounded-t-2xl sm:rounded-xl shadow-xl p-5 max-h-[92vh] overflow-y-auto"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="`${uid}-title`"
    >
      <h2 :id="`${uid}-title`" class="text-lg font-semibold text-gray-900">{{ t('learning.assign.title') }}</h2>
      <p v-if="lessonTitle" class="text-sm text-gray-600">{{ lessonTitle }}</p>

      <div v-if="loading" class="flex justify-center py-6"><BaseSpinner class="h-6 w-6 text-primary-600" /></div>
      <ErrorBanner v-else-if="loadError" :message="loadError" dense @retry="loadGroups" />
      <div v-else-if="!hasGroups" class="mt-4 text-sm text-gray-700 bg-gray-50 rounded-lg p-3">
        {{ t('learning.assign.noGroups') }}
        <RouterLink to="/teach/grupos" class="ml-1 font-medium text-primary-700 underline">{{ t('learning.groups.create') }}</RouterLink>
      </div>

      <form v-else class="mt-4 space-y-4" novalidate @submit.prevent="submit">
        <div>
          <label :for="`${uid}-group`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('learning.assign.group') }}</label>
          <select
            :id="`${uid}-group`"
            v-model="groupId"
            class="w-full px-3 py-2 border rounded-lg min-h-[44px]"
            :class="errors.group ? 'border-red-500' : 'border-gray-300'"
            :aria-invalid="!!errors.group"
          >
            <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.title }}</option>
          </select>
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label :for="`${uid}-opens`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('learning.assign.opensAt') }}</label>
            <input :id="`${uid}-opens`" v-model="opensAt" type="datetime-local" class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px]" />
          </div>
          <div>
            <label :for="`${uid}-due`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('learning.assign.dueAt') }}</label>
            <input
              :id="`${uid}-due`"
              v-model="dueAt"
              type="datetime-local"
              class="w-full px-3 py-2 border rounded-lg min-h-[44px]"
              :class="errors.due ? 'border-red-500' : 'border-gray-300'"
              :aria-invalid="!!errors.due"
              :aria-describedby="`${uid}-due-help`"
            />
            <p :id="`${uid}-due-help`" class="mt-1 text-xs" :class="errors.due ? 'text-red-600' : 'text-gray-500'">
              {{ errors.due ? t('learning.assign.dueAfterOpens') : t('learning.assign.dueHelp') }}
            </p>
          </div>
        </div>
        <div>
          <label :for="`${uid}-attempts`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('learning.assign.maxAttempts') }}</label>
          <input
            :id="`${uid}-attempts`"
            v-model.number="maxAttempts"
            type="number"
            min="0"
            step="1"
            class="w-28 px-3 py-2 border rounded-lg min-h-[44px]"
            :class="errors.attempts ? 'border-red-500' : 'border-gray-300'"
            :aria-invalid="!!errors.attempts"
            :aria-describedby="`${uid}-attempts-help`"
          />
          <p :id="`${uid}-attempts-help`" class="mt-1 text-xs text-gray-500">{{ t('learning.assign.maxAttemptsHelp') }}</p>
        </div>
        <ErrorBanner :message="saveError" :retryable="false" dense />
        <div class="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
          <AppButton variant="ghost" class="min-h-[44px]" @click="emit('close')">{{ t('common.cancel') }}</AppButton>
          <AppButton type="submit" class="min-h-[44px]" :loading="saving">{{ t('learning.assign.submit') }}</AppButton>
        </div>
      </form>
      <div v-if="loading || loadError || !hasGroups" class="mt-4 flex justify-end">
        <AppButton variant="ghost" class="min-h-[44px]" @click="emit('close')">{{ t('learning.common.close') }}</AppButton>
      </div>
    </div>
  </div>
</template>
