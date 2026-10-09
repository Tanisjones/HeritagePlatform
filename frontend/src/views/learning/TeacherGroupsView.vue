<script setup lang="ts">
/**
 * V3 Fase 1B — teacher "Grupos" (route: /teach/grupos).
 *
 * Create a learning group (title, kind, city, optional study), share its
 * join code / link, see members, open/close it, delete it, and reach the
 * results of each assignment. Backed by /learning/groups/ (owner-scoped)
 * and /learning/assignments/.
 */
import { computed, onMounted, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  assignmentService,
  fetchAllPages,
  learningGroupService,
  learningLookupService,
} from '@/services/learning'
import { useCityStore } from '@/stores/city'
import { useConfirm, useToast } from '@/composables/useDialogs'
import { extractApiError } from '@/utils/apiError'
import { formatDateTime } from '@/utils/learning'
import type {
  Assignment,
  GroupMember,
  LearningGroup,
  LearningGroupKind,
  StudySummary,
} from '@/types/learning'
import AppButton from '@/components/common/AppButton.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import EmptyState from '@/components/common/EmptyState.vue'

const { t, locale } = useI18n()
const cityStore = useCityStore()
const toast = useToast()
const { confirm } = useConfirm()

const KINDS: LearningGroupKind[] = ['course', 'teacher_training', 'workshop', 'visitors']

const loading = ref(false)
const error = ref<string | null>(null)
const groups = ref<LearningGroup[]>([])
const assignments = ref<Assignment[]>([])
const studies = ref<StudySummary[]>([])

async function load() {
  loading.value = true
  error.value = null
  try {
    const [g, a] = await Promise.all([
      fetchAllPages<LearningGroup>((page) => learningGroupService.list({ page })),
      fetchAllPages<Assignment>((page) => assignmentService.list({ page })),
    ])
    groups.value = g
    assignments.value = a
  } catch (e) {
    error.value = extractApiError(e)
  } finally {
    loading.value = false
  }
  // Studies are optional (research may not involve this teacher at all).
  try {
    studies.value = await learningLookupService.myStudies()
  } catch {
    studies.value = []
  }
}

const assignmentsByGroup = computed(() => {
  const map: Record<string, Assignment[]> = {}
  for (const a of assignments.value) (map[a.group] ||= []).push(a)
  return map
})

function cityName(slug: string): string {
  return cityStore.cities.find((c) => c.slug === slug)?.name ?? slug
}
function studyTitle(id: string | null): string {
  if (!id) return ''
  return studies.value.find((s) => s.id === id)?.title ?? t('learning.groups.linkedStudy')
}

// --- create ---------------------------------------------------------------
const showCreate = ref(false)
const creating = ref(false)
const createError = ref<string | null>(null)
const form = reactive<{ title: string; kind: LearningGroupKind; city: string; study: string }>({
  title: '',
  kind: 'course',
  city: '',
  study: '',
})
const titleError = ref(false)

function openCreate() {
  form.title = ''
  form.kind = 'course'
  form.city = cityStore.activeCity?.slug ?? cityStore.cities[0]?.slug ?? ''
  form.study = ''
  titleError.value = false
  createError.value = null
  showCreate.value = true
}

async function create() {
  titleError.value = !form.title.trim()
  if (titleError.value || !form.city) return
  creating.value = true
  createError.value = null
  try {
    const group = (
      await learningGroupService.create({
        title: form.title.trim(),
        kind: form.kind,
        city: form.city,
        study: form.study || null,
      })
    ).data
    groups.value = [group, ...groups.value]
    showCreate.value = false
    toast.success(t('learning.groups.created'))
  } catch (e) {
    createError.value = extractApiError(e, t('common.errorSaving'))
  } finally {
    creating.value = false
  }
}

// --- share -----------------------------------------------------------------
function joinLink(code?: string): string {
  return `${window.location.origin}/grupos/unirse?code=${encodeURIComponent(code ?? '')}`
}
async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    toast.success(t('learning.groups.copied'))
  } catch {
    toast.info(t('learning.groups.copyManually'))
  }
}

// --- manage ----------------------------------------------------------------
const busyId = ref<string | null>(null)
async function toggleOpen(group: LearningGroup) {
  busyId.value = group.id
  try {
    const updated = (await learningGroupService.update(group.id, { is_open: !group.is_open })).data
    Object.assign(group, updated)
  } catch (e) {
    toast.error(extractApiError(e))
  } finally {
    busyId.value = null
  }
}

async function remove(group: LearningGroup) {
  const ok = await confirm({
    message: t('learning.groups.confirmDelete', { title: group.title }),
    danger: true,
    confirmLabel: t('common.delete'),
  })
  if (!ok) return
  try {
    await learningGroupService.delete(group.id)
    groups.value = groups.value.filter((g) => g.id !== group.id)
    assignments.value = assignments.value.filter((a) => a.group !== group.id)
  } catch (e) {
    toast.error(extractApiError(e))
  }
}

async function removeAssignment(a: Assignment) {
  if (!(await confirm({ message: t('learning.assign.confirmDelete', { title: a.lesson_title }), danger: true }))) return
  try {
    await assignmentService.delete(a.id)
    assignments.value = assignments.value.filter((x) => x.id !== a.id)
  } catch (e) {
    toast.error(extractApiError(e))
  }
}

const members = reactive<Record<string, GroupMember[] | 'loading' | 'error'>>({})
const expanded = reactive<Record<string, boolean>>({})
async function toggleMembers(group: LearningGroup) {
  expanded[group.id] = !expanded[group.id]
  if (!expanded[group.id] || Array.isArray(members[group.id])) return
  members[group.id] = 'loading'
  try {
    members[group.id] = (await learningGroupService.members(group.id)).data
  } catch {
    members[group.id] = 'error'
  }
}

onMounted(() => {
  void cityStore.load()
  void load()
})
</script>

<template>
  <div class="max-w-5xl mx-auto px-4 py-6 space-y-5">
    <div class="flex items-start justify-between gap-3 flex-wrap">
      <div>
        <RouterLink to="/teach" class="text-sm text-primary-600 hover:underline">← {{ t('learning.groups.backToTeach') }}</RouterLink>
        <h1 class="text-2xl sm:text-3xl font-display font-bold text-gray-900">{{ t('learning.groups.title') }}</h1>
        <p class="mt-1 text-gray-600">{{ t('learning.groups.subtitle') }}</p>
      </div>
      <AppButton class="min-h-[44px]" @click="openCreate">{{ t('learning.groups.create') }}</AppButton>
    </div>

    <!-- create form -->
    <form
      v-if="showCreate"
      class="bg-white border border-gray-200 rounded-xl p-5 space-y-4"
      novalidate
      @submit.prevent="create"
    >
      <h2 class="text-lg font-semibold text-gray-900">{{ t('learning.groups.create') }}</h2>
      <div>
        <label for="group-title" class="block text-sm font-medium text-gray-700 mb-1">{{ t('learning.groups.fields.title') }}</label>
        <input
          id="group-title"
          v-model="form.title"
          type="text"
          maxlength="200"
          class="w-full px-3 py-2 border rounded-lg min-h-[44px]"
          :class="titleError ? 'border-red-500' : 'border-gray-300'"
          :aria-invalid="titleError"
          :aria-describedby="titleError ? 'group-title-error' : undefined"
        />
        <p v-if="titleError" id="group-title-error" class="mt-1 text-sm text-red-600">{{ t('learning.groups.titleRequired') }}</p>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div>
          <label for="group-kind" class="block text-sm font-medium text-gray-700 mb-1">{{ t('learning.groups.fields.kind') }}</label>
          <select id="group-kind" v-model="form.kind" class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px]">
            <option v-for="k in KINDS" :key="k" :value="k">{{ t(`learning.groups.kinds.${k}`) }}</option>
          </select>
        </div>
        <div>
          <label for="group-city" class="block text-sm font-medium text-gray-700 mb-1">{{ t('learning.groups.fields.city') }}</label>
          <select id="group-city" v-model="form.city" class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px]">
            <option v-for="c in cityStore.cities" :key="c.slug" :value="c.slug">{{ c.name }}</option>
          </select>
        </div>
      </div>
      <div>
        <label for="group-study" class="block text-sm font-medium text-gray-700 mb-1">{{ t('learning.groups.fields.study') }}</label>
        <select
          id="group-study"
          v-model="form.study"
          class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px]"
          aria-describedby="group-study-help"
        >
          <option value="">{{ t('learning.groups.noStudy') }}</option>
          <option v-for="s in studies" :key="s.id" :value="s.id">{{ s.title }}</option>
        </select>
        <p id="group-study-help" class="mt-1 text-xs text-gray-500">{{ t('learning.groups.studyHelp') }}</p>
      </div>
      <ErrorBanner :message="createError" :retryable="false" dense />
      <div class="flex justify-end gap-2">
        <AppButton variant="ghost" class="min-h-[44px]" @click="showCreate = false">{{ t('common.cancel') }}</AppButton>
        <AppButton type="submit" class="min-h-[44px]" :loading="creating">{{ t('learning.groups.createSubmit') }}</AppButton>
      </div>
    </form>

    <ErrorBanner :message="error" @retry="load" />
    <div v-if="loading" class="flex justify-center py-12"><BaseSpinner class="h-8 w-8 text-primary-600" /></div>

    <EmptyState
      v-else-if="!error && !groups.length"
      :title="t('learning.groups.emptyTitle')"
      :description="t('learning.groups.emptyHelp')"
    />

    <ul v-else class="space-y-4">
      <li v-for="group in groups" :key="group.id" class="bg-white border border-gray-200 rounded-xl p-4 sm:p-5">
        <div class="flex items-start justify-between gap-3 flex-wrap">
          <div class="min-w-0">
            <h2 class="text-lg font-semibold text-gray-900">{{ group.title }}</h2>
            <p class="text-sm text-gray-500">
              {{ t(`learning.groups.kinds.${group.kind}`) }} · {{ cityName(group.city) }} ·
              {{ t('learning.groups.memberCount', group.member_count) }}
            </p>
            <p v-if="group.study" class="text-sm text-blue-800">{{ t('learning.groups.inStudy', { title: studyTitle(group.study) }) }}</p>
          </div>
          <span
            class="px-2 py-0.5 rounded-full text-xs font-medium"
            :class="group.is_open ? 'bg-green-100 text-green-800' : 'bg-gray-100 text-gray-600'"
          >
            {{ group.is_open ? t('learning.groups.open') : t('learning.groups.closed') }}
          </span>
        </div>

        <!-- share: the code, big, and a copyable link -->
        <div class="mt-4 grid grid-cols-1 md:grid-cols-[auto_1fr] gap-4 items-center bg-gray-50 rounded-xl p-4">
          <div class="text-center md:text-left">
            <p class="text-xs uppercase tracking-wide text-gray-500">{{ t('learning.groups.joinCode') }}</p>
            <p class="font-mono text-4xl font-bold tracking-[0.25em] text-gray-900 select-all" data-testid="join-code">{{ group.join_code }}</p>
          </div>
          <div class="min-w-0">
            <label :for="`link-${group.id}`" class="block text-xs text-gray-500 mb-1">{{ t('learning.groups.joinLink') }}</label>
            <div class="flex gap-2">
              <input
                :id="`link-${group.id}`"
                :value="joinLink(group.join_code)"
                readonly
                class="flex-grow min-w-0 px-3 py-2 border border-gray-300 rounded-lg text-sm bg-white min-h-[44px]"
                @focus="($event.target as HTMLInputElement).select()"
              />
              <AppButton size="sm" variant="secondary" class="min-h-[44px]" @click="copy(joinLink(group.join_code))">
                {{ t('learning.groups.copy') }}
              </AppButton>
            </div>
          </div>
        </div>

        <div class="mt-3 flex flex-wrap gap-2">
          <AppButton size="sm" variant="ghost" class="min-h-[44px]" :aria-expanded="!!expanded[group.id]" :aria-controls="`group-members-${group.id}`" @click="toggleMembers(group)">
            {{ expanded[group.id] ? t('learning.groups.hideMembers') : t('learning.groups.showMembers') }}
          </AppButton>
          <AppButton size="sm" variant="ghost" class="min-h-[44px]" :loading="busyId === group.id" @click="toggleOpen(group)">
            {{ group.is_open ? t('learning.groups.close') : t('learning.groups.reopen') }}
          </AppButton>
          <RouterLink
            to="/teach/plans"
            class="inline-flex items-center px-3 rounded-lg text-sm text-gray-700 hover:bg-gray-100 min-h-[44px]"
          >
            {{ t('learning.groups.assignFromPlans') }}
          </RouterLink>
          <AppButton size="sm" variant="ghost" class="min-h-[44px] !text-red-600" @click="remove(group)">
            {{ t('common.delete') }}
          </AppButton>
        </div>

        <div v-if="expanded[group.id]" :id="`group-members-${group.id}`" class="mt-3">
          <div v-if="members[group.id] === 'loading'" class="py-3"><BaseSpinner class="h-5 w-5 text-primary-600" /></div>
          <p v-else-if="members[group.id] === 'error'" class="text-sm text-red-600">{{ t('common.errorGeneric') }}</p>
          <template v-else-if="Array.isArray(members[group.id])">
            <p v-if="!(members[group.id] as GroupMember[]).length" class="text-sm text-gray-500">{{ t('learning.groups.noMembers') }}</p>
            <ul v-else class="divide-y divide-gray-100 text-sm">
              <li v-for="m in members[group.id] as GroupMember[]" :key="m.user_id" class="py-2 flex justify-between gap-2 flex-wrap">
                <span class="text-gray-900">{{ m.name }}<span v-if="m.name !== m.email" class="text-gray-500"> · {{ m.email }}</span></span>
                <span class="text-gray-500">{{ formatDateTime(m.joined_at, locale) }}</span>
              </li>
            </ul>
          </template>
        </div>

        <div class="mt-4">
          <h3 class="text-sm font-semibold text-gray-700 mb-2">{{ t('learning.groups.assignments') }}</h3>
          <p v-if="!assignmentsByGroup[group.id]?.length" class="text-sm text-gray-500">{{ t('learning.groups.noAssignments') }}</p>
          <ul v-else class="space-y-2">
            <li
              v-for="a in assignmentsByGroup[group.id]"
              :key="a.id"
              class="flex items-center justify-between gap-2 flex-wrap border border-gray-100 rounded-lg px-3 py-2"
            >
              <div class="min-w-0">
                <p class="font-medium text-gray-900">{{ a.lesson_title }}</p>
                <p class="text-xs text-gray-500">
                  <template v-if="a.due_at">{{ t('learning.player.dueAt', { date: formatDateTime(a.due_at, locale) }) }} · </template>
                  {{ a.is_open ? t('learning.groups.open') : t('learning.groups.closed') }}
                </p>
              </div>
              <div class="flex gap-1">
                <RouterLink
                  :to="`/teach/tareas/${a.id}/resultados`"
                  class="inline-flex items-center px-3 rounded-lg bg-primary-600 text-white text-sm font-medium min-h-[44px]"
                >
                  {{ t('learning.results.open') }}
                </RouterLink>
                <button
                  type="button"
                  class="px-3 text-sm text-red-600 hover:underline min-h-[44px]"
                  @click="removeAssignment(a)"
                >
                  {{ t('common.delete') }}
                </button>
              </div>
            </li>
          </ul>
        </div>
      </li>
    </ul>
  </div>
</template>
