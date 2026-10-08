<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { studyService } from '@/services/research'
import { useConfirm, useToast } from '@/composables/useDialogs'
import { isLead } from '@/composables/useResearchRole'
import { extractApiError } from '@/utils/apiError'
import AppButton from '@/components/common/AppButton.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import type { Study, StudyMember, StudyRole } from '@/types/research'

const props = defineProps<{ study: Study }>()
const { t } = useI18n()
const { confirm } = useConfirm()
const toast = useToast()

const ROLES: StudyRole[] = ['lead', 'researcher', 'assistant']
const members = ref<StudyMember[]>([])
const loading = ref(true)
const error = ref<string | null>(null)
const email = ref('')
const role = ref<StudyRole>('researcher')
const adding = ref(false)
const addError = ref<string | null>(null)

const lead = computed(() => isLead(props.study.my_role))

async function load() {
  loading.value = true
  error.value = null
  try {
    members.value = await studyService.members(props.study.id)
  } catch (e) {
    error.value = extractApiError(e, t('common.errorLoading'))
  } finally {
    loading.value = false
  }
}

async function add() {
  addError.value = null
  if (!email.value.trim()) {
    addError.value = t('research.team.members.emailRequired')
    return
  }
  adding.value = true
  try {
    await studyService.addMember(props.study.id, email.value.trim(), role.value)
    email.value = ''
    toast.success(t('research.team.members.added'))
    await load()
  } catch (e) {
    const status = (e as { response?: { status?: number; data?: { email?: unknown } } })?.response
    addError.value = status?.status === 400 && status.data?.email
      ? t('research.team.members.noSuchUser')
      : extractApiError(e, t('common.errorSaving'))
  } finally {
    adding.value = false
  }
}

async function changeRole(member: StudyMember, next: StudyRole) {
  try {
    // POST with an existing e-mail updates the role (update_or_create).
    await studyService.addMember(props.study.id, member.email, next)
    await load()
  } catch (e) {
    toast.error(extractApiError(e, t('common.errorSaving')))
    await load()
  }
}

async function remove(member: StudyMember) {
  if (member.user_id === undefined) return
  if (!(await confirm({ message: t('research.team.members.removeConfirm', { email: member.email }), danger: true, confirmLabel: t('research.team.members.remove') }))) return
  try {
    await studyService.removeMember(props.study.id, member.user_id)
    await load()
  } catch (e) {
    toast.error(extractApiError(e, t('common.errorSaving')))
  }
}

onMounted(load)
</script>

<template>
  <div class="space-y-4">
    <p class="text-sm text-gray-700">{{ t('research.team.members.intro') }}</p>
    <ul class="grid grid-cols-1 gap-2 text-sm sm:grid-cols-3">
      <li v-for="r in ROLES" :key="r" class="rounded-lg bg-white p-3 shadow-sm">
        <span class="font-medium text-gray-900">{{ t(`research.team.roles.${r}`) }}</span>
        <span class="block text-gray-600">{{ t(`research.team.roleHelp.${r}`) }}</span>
      </li>
    </ul>

    <form v-if="lead" class="rounded-lg bg-white p-5 shadow-sm space-y-3" novalidate @submit.prevent="add">
      <h3 class="font-semibold text-gray-900">{{ t('research.team.members.add') }}</h3>
      <div class="grid grid-cols-1 gap-3 sm:grid-cols-[2fr_1fr_auto] sm:items-end">
        <div>
          <label for="mb-email" class="block text-sm font-medium text-gray-900">{{ t('research.team.members.email') }}</label>
          <input id="mb-email" v-model="email" type="email" autocomplete="off" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3" />
        </div>
        <div>
          <label for="mb-role" class="block text-sm font-medium text-gray-900">{{ t('research.team.members.role') }}</label>
          <select id="mb-role" v-model="role" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3">
            <option v-for="r in ROLES" :key="r" :value="r">{{ t(`research.team.roles.${r}`) }}</option>
          </select>
        </div>
        <AppButton type="submit" class="min-h-11" :loading="adding">{{ t('research.team.members.addButton') }}</AppButton>
      </div>
      <p class="text-xs text-gray-500">{{ t('research.team.members.addHelp') }}</p>
      <p v-if="addError" role="alert" class="text-sm text-red-700">{{ addError }}</p>
    </form>
    <p v-else class="text-sm text-gray-500">{{ t('research.team.leadOnly') }}</p>

    <div v-if="loading" class="flex justify-center py-6"><BaseSpinner class="h-8 w-8 text-primary-600" /></div>
    <ErrorBanner v-else-if="error" :message="error" @retry="load" />
    <ul v-else class="divide-y divide-gray-100 rounded-lg bg-white shadow-sm">
      <li v-for="member in members" :key="member.id" class="flex flex-col gap-2 p-4 sm:flex-row sm:items-center sm:justify-between">
        <span class="break-all text-gray-900">{{ member.email }}</span>
        <div class="flex flex-wrap items-center gap-2">
          <template v-if="lead">
            <label :for="`mb-role-${member.id}`" class="sr-only">{{ t('research.team.members.roleOf', { email: member.email }) }}</label>
            <select
              :id="`mb-role-${member.id}`"
              :value="member.role"
              class="min-h-11 rounded-lg border border-gray-300 px-3 text-sm"
              @change="changeRole(member, ($event.target as HTMLSelectElement).value as StudyRole)"
            >
              <option v-for="r in ROLES" :key="r" :value="r">{{ t(`research.team.roles.${r}`) }}</option>
            </select>
            <AppButton
              variant="ghost"
              size="sm"
              class="min-h-11 !text-red-700"
              :disabled="member.user_id === undefined"
              :title="member.user_id === undefined ? t('research.team.members.removeUnavailable') : undefined"
              @click="remove(member)"
            >
              {{ t('research.team.members.remove') }}
            </AppButton>
          </template>
          <span v-else class="rounded-full bg-primary-50 px-2 py-0.5 text-sm text-primary-800">{{ t(`research.team.roles.${member.role}`) }}</span>
        </div>
      </li>
    </ul>
  </div>
</template>
