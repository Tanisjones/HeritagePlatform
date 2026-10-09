<script setup lang="ts">
/**
 * Study conditions (comparison arms, V3 Fase 3): each arm has a code, a
 * label, an optional unit (a PUBLISHED lesson plan of one of the study's
 * cities) and the learning groups that work with it. "Asignar unidad a los
 * grupos" creates the arm's assignment in each of its groups. Every team
 * member reads; data roles (lead, researcher) write — the server enforces it.
 */
import { computed, onMounted, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { studyArmSourcesService, studyConditionService } from '@/services/research'
import { useConfirm, useToast } from '@/composables/useDialogs'
import { canWriteData } from '@/composables/useResearchRole'
import { extractApiError } from '@/utils/apiError'
import AppButton from '@/components/common/AppButton.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import type { Study } from '@/types/research'
import type { StudyCondition, StudyLearningGroup, StudyUnitOption } from '@/types/studyAnalysis'

const props = defineProps<{ study: Study }>()
const { t } = useI18n()
const { confirm } = useConfirm()
const toast = useToast()

const canWrite = computed(() => canWriteData(props.study.my_role))

const conditions = ref<StudyCondition[]>([])
const groups = ref<StudyLearningGroup[]>([])
const groupsVisible = ref(true)
const units = ref<StudyUnitOption[]>([])
const unitsError = ref(false)
const loading = ref(true)
const error = ref<string | null>(null)

const editing = ref<StudyCondition | 'new' | null>(null)
const saving = ref(false)
const saveError = ref<string | null>(null)
const draft = reactive({ code: '', label: '', description: '', lesson: '' })

/** Per-arm UI state: the group picked to add, busy flags and messages. */
const pick = reactive<Record<string, string>>({})
const busy = reactive<Record<string, boolean>>({})
const armMessage = reactive<Record<string, { kind: 'ok' | 'error'; text: string } | undefined>>({})

async function load() {
  loading.value = true
  error.value = null
  try {
    const [conds, groupResult] = await Promise.all([
      studyConditionService.list(props.study.id),
      studyArmSourcesService.groups(props.study.id),
    ])
    conditions.value = conds
    groups.value = groupResult.groups
    groupsVisible.value = groupResult.visible
  } catch (e) {
    error.value = extractApiError(e, t('common.errorLoading'))
  } finally {
    loading.value = false
  }
  if (canWrite.value && !units.value.length) void loadUnits()
}

async function loadUnits() {
  unitsError.value = false
  try {
    units.value = await studyArmSourcesService.units(props.study.cities)
  } catch {
    unitsError.value = true
  }
}

/** Which arm a group is in (from the arms themselves: they list every group, owned or not). */
const armOfGroup = computed(() => {
  const map = new Map<string, StudyCondition>()
  for (const c of conditions.value) for (const g of c.groups) map.set(g.id, c)
  return map
})

function candidates(condition: StudyCondition): StudyLearningGroup[] {
  return groups.value.filter((g) => armOfGroup.value.get(g.id)?.id !== condition.id)
}

function groupOptionLabel(g: StudyLearningGroup): string {
  const arm = armOfGroup.value.get(g.id)
  const base = `${g.title} (${t('studyAnalysis.conditions.members', { n: g.member_count })})`
  return arm ? `${base} — ${t('studyAnalysis.conditions.inArm', { arm: arm.label })}` : base
}

function cityName(slug: string | null) {
  if (!slug) return ''
  return props.study.cities_detail.find((c) => c.slug === slug)?.name ?? slug
}

const unitOptions = computed(() => {
  const list = [...units.value]
  const current = editing.value && editing.value !== 'new' ? editing.value : null
  if (current?.lesson && !list.some((u) => u.id === current.lesson)) {
    list.unshift({ id: current.lesson, title: current.lesson_title ?? current.lesson, city: null })
  }
  return list
})

function start(condition: StudyCondition | 'new') {
  const c = condition === 'new' ? null : condition
  draft.code = c?.code ?? ''
  draft.label = c?.label ?? ''
  draft.description = c?.description ?? ''
  draft.lesson = c?.lesson ?? ''
  saveError.value = null
  editing.value = condition
}

async function save() {
  saveError.value = null
  if (!draft.code.trim() || !draft.label.trim()) {
    saveError.value = t('studyAnalysis.conditions.missing')
    return
  }
  const payload = {
    study: props.study.id,
    code: draft.code.trim(),
    label: draft.label.trim(),
    description: draft.description.trim(),
    lesson: draft.lesson || null,
  }
  saving.value = true
  try {
    if (editing.value === 'new') await studyConditionService.create(payload)
    else if (editing.value) await studyConditionService.update(editing.value.id, payload)
    editing.value = null
    toast.success(t('common.saved'))
    await load()
  } catch (e) {
    saveError.value = extractApiError(e, t('common.errorSaving'))
  } finally {
    saving.value = false
  }
}

async function remove(condition: StudyCondition) {
  const ok = await confirm({
    message: t('studyAnalysis.conditions.deleteConfirm', { label: condition.label }),
    danger: true,
    confirmLabel: t('common.delete'),
  })
  if (!ok) return
  try {
    await studyConditionService.remove(condition.id)
    await load()
  } catch (e) {
    toast.error(extractApiError(e, t('common.errorSaving')))
  }
}

function replace(updated: StudyCondition) {
  conditions.value = conditions.value.map((c) => (c.id === updated.id ? updated : c))
}

async function addGroup(condition: StudyCondition) {
  const groupId = pick[condition.id]
  if (!groupId) return
  busy[condition.id] = true
  armMessage[condition.id] = undefined
  const previousArm = armOfGroup.value.get(groupId)
  try {
    replace(await studyConditionService.setGroup(condition.id, groupId))
    // The group left its previous arm server-side: refresh that one too.
    if (previousArm && previousArm.id !== condition.id) {
      replace({ ...previousArm, groups: previousArm.groups.filter((g) => g.id !== groupId) })
    }
    pick[condition.id] = ''
  } catch (e) {
    armMessage[condition.id] = { kind: 'error', text: extractApiError(e, t('common.errorSaving')) }
  } finally {
    busy[condition.id] = false
  }
}

async function removeGroup(condition: StudyCondition, groupId: string) {
  busy[condition.id] = true
  armMessage[condition.id] = undefined
  try {
    replace(await studyConditionService.setGroup(condition.id, groupId, true))
  } catch (e) {
    armMessage[condition.id] = { kind: 'error', text: extractApiError(e, t('common.errorSaving')) }
  } finally {
    busy[condition.id] = false
  }
}

async function assign(condition: StudyCondition) {
  busy[condition.id] = true
  armMessage[condition.id] = undefined
  try {
    const { created } = await studyConditionService.assign(condition.id)
    armMessage[condition.id] = {
      kind: 'ok',
      text: created
        ? t('studyAnalysis.conditions.assigned', { n: created })
        : t('studyAnalysis.conditions.assignedNone'),
    }
  } catch (e) {
    armMessage[condition.id] = { kind: 'error', text: extractApiError(e, t('studyAnalysis.conditions.assignError')) }
  } finally {
    busy[condition.id] = false
  }
}

onMounted(load)
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
      <p class="max-w-2xl text-sm text-gray-700">{{ t('studyAnalysis.conditions.intro') }}</p>
      <AppButton v-if="canWrite && !editing" class="min-h-11 shrink-0" @click="start('new')">{{ t('studyAnalysis.conditions.new') }}</AppButton>
    </div>
    <p v-if="!canWrite" class="rounded-lg bg-gray-50 p-3 text-sm text-gray-600">{{ t('studyAnalysis.conditions.readOnly') }}</p>

    <form v-if="editing" class="space-y-4 rounded-lg bg-white p-5 shadow-sm" novalidate @submit.prevent="save">
      <h3 class="font-semibold text-gray-900">{{ editing === 'new' ? t('studyAnalysis.conditions.new') : editing.label }}</h3>
      <div class="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <div>
          <label for="cond-code" class="block text-sm font-medium text-gray-900">{{ t('studyAnalysis.conditions.code') }} *</label>
          <input id="cond-code" v-model="draft.code" type="text" maxlength="40" autocomplete="off" class="mt-1 block min-h-11 w-full rounded-lg border border-gray-300 px-3 font-mono" aria-describedby="cond-code-help" />
          <p id="cond-code-help" class="mt-1 text-xs text-gray-500">{{ t('studyAnalysis.conditions.codeHelp') }}</p>
        </div>
        <div class="sm:col-span-2">
          <label for="cond-label" class="block text-sm font-medium text-gray-900">{{ t('studyAnalysis.conditions.label') }} *</label>
          <input id="cond-label" v-model="draft.label" type="text" maxlength="200" class="mt-1 block min-h-11 w-full rounded-lg border border-gray-300 px-3" />
        </div>
        <div class="sm:col-span-3">
          <label for="cond-desc" class="block text-sm font-medium text-gray-900">{{ t('studyAnalysis.conditions.description') }}</label>
          <textarea id="cond-desc" v-model="draft.description" rows="2" class="mt-1 block w-full rounded-lg border border-gray-300 px-3 py-2" />
        </div>
        <div class="sm:col-span-3">
          <label for="cond-unit" class="block text-sm font-medium text-gray-900">{{ t('studyAnalysis.conditions.unit') }}</label>
          <select id="cond-unit" v-model="draft.lesson" class="mt-1 block min-h-11 w-full max-w-full rounded-lg border border-gray-300 px-3" aria-describedby="cond-unit-help">
            <option value="">{{ t('studyAnalysis.conditions.noUnit') }}</option>
            <option v-for="u in unitOptions" :key="u.id" :value="u.id">{{ u.title }}{{ u.city ? ` · ${cityName(u.city)}` : '' }}</option>
          </select>
          <p id="cond-unit-help" class="mt-1 text-xs" :class="unitsError ? 'text-red-700' : 'text-gray-500'">
            {{ unitsError ? t('studyAnalysis.conditions.unitsError') : t('studyAnalysis.conditions.unitHelp') }}
          </p>
        </div>
      </div>
      <p v-if="saveError" role="alert" class="text-sm text-red-700">{{ saveError }}</p>
      <div class="flex gap-2">
        <AppButton type="submit" class="min-h-11" :loading="saving">{{ t('common.save') }}</AppButton>
        <AppButton variant="ghost" class="min-h-11" @click="editing = null">{{ t('common.cancel') }}</AppButton>
      </div>
    </form>

    <div v-if="loading" class="flex justify-center py-6"><BaseSpinner class="h-8 w-8 text-primary-600" /></div>
    <ErrorBanner v-else-if="error" :message="error" @retry="load" />
    <template v-else>
      <p v-if="canWrite && !groupsVisible" class="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">{{ t('studyAnalysis.conditions.groupsHidden') }}</p>
      <p v-else-if="canWrite && !groups.length" class="rounded-lg bg-gray-50 p-3 text-sm text-gray-700">{{ t('studyAnalysis.conditions.noGroups') }}</p>

      <p v-if="!conditions.length" class="text-gray-600">{{ t('studyAnalysis.conditions.none') }}</p>
      <ul v-else class="space-y-3">
        <li v-for="c in conditions" :key="c.id" class="space-y-3 rounded-lg bg-white p-5 shadow-sm" :data-testid="`condition-${c.id}`">
          <div class="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
            <div class="min-w-0">
              <h3 class="font-semibold text-gray-900">
                <span class="mr-2 rounded bg-gray-100 px-1.5 py-0.5 font-mono text-xs text-gray-700">{{ c.code }}</span>{{ c.label }}
              </h3>
              <p v-if="c.description" class="mt-1 text-sm text-gray-700">{{ c.description }}</p>
              <p class="mt-1 text-sm text-gray-600">
                {{ t('studyAnalysis.conditions.unit') }}:
                <strong v-if="c.lesson_title" class="text-gray-900">{{ c.lesson_title }}</strong>
                <span v-else class="italic">{{ t('studyAnalysis.conditions.noUnit') }}</span>
              </p>
            </div>
            <div v-if="canWrite" class="flex shrink-0 gap-2">
              <AppButton size="sm" variant="ghost" class="min-h-11" @click="start(c)">{{ t('common.edit') }}</AppButton>
              <AppButton size="sm" variant="ghost" class="min-h-11 !text-red-700" @click="remove(c)">{{ t('common.delete') }}</AppButton>
            </div>
          </div>

          <div>
            <h4 class="text-sm font-medium text-gray-900">{{ t('studyAnalysis.conditions.groups') }}</h4>
            <p v-if="!c.groups.length" class="text-sm text-gray-500">{{ t('studyAnalysis.conditions.noGroupsInArm') }}</p>
            <ul v-else class="mt-1 flex flex-wrap gap-2">
              <li v-for="g in c.groups" :key="g.id" class="inline-flex items-center gap-1 rounded-full bg-primary-50 py-1 pl-3 pr-1 text-sm text-primary-900">
                {{ g.title }} <span class="text-xs text-primary-700">({{ t('studyAnalysis.conditions.members', { n: g.members }) }})</span>
                <button
                  v-if="canWrite"
                  type="button"
                  class="inline-flex h-8 w-8 items-center justify-center rounded-full hover:bg-primary-100 disabled:opacity-50"
                  :aria-label="t('studyAnalysis.conditions.removeGroup', { group: g.title })"
                  :disabled="busy[c.id]"
                  :data-testid="`remove-group-${g.id}`"
                  @click="removeGroup(c, g.id)"
                >
                  <span aria-hidden="true">×</span>
                </button>
              </li>
            </ul>
          </div>

          <div v-if="canWrite" class="flex flex-col gap-2 sm:flex-row sm:items-end">
            <div v-if="candidates(c).length" class="min-w-0 flex-1">
              <label :for="`arm-group-${c.id}`" class="block text-sm font-medium text-gray-900">{{ t('studyAnalysis.conditions.addGroup') }}</label>
              <select :id="`arm-group-${c.id}`" v-model="pick[c.id]" class="mt-1 block min-h-11 w-full max-w-full rounded-lg border border-gray-300 px-3">
                <option value="">{{ t('studyAnalysis.conditions.pickGroup') }}</option>
                <option v-for="g in candidates(c)" :key="g.id" :value="g.id">{{ groupOptionLabel(g) }}</option>
              </select>
            </div>
            <AppButton
              v-if="candidates(c).length"
              size="sm"
              variant="ghost"
              class="min-h-11 border border-gray-300"
              :disabled="!pick[c.id] || busy[c.id]"
              :data-testid="`add-group-${c.id}`"
              @click="addGroup(c)"
            >
              {{ t('studyAnalysis.conditions.addToArm') }}
            </AppButton>
            <AppButton
              size="sm"
              class="min-h-11"
              :disabled="!c.lesson || !c.groups.length || busy[c.id]"
              :data-testid="`assign-${c.id}`"
              @click="assign(c)"
            >
              {{ t('studyAnalysis.conditions.assign') }}
            </AppButton>
          </div>
          <p v-if="canWrite && (!c.lesson || !c.groups.length)" class="text-xs text-gray-500">{{ t('studyAnalysis.conditions.assignHelp') }}</p>
          <p
            v-if="armMessage[c.id]"
            :role="armMessage[c.id]!.kind === 'error' ? 'alert' : 'status'"
            class="text-sm"
            :class="armMessage[c.id]!.kind === 'error' ? 'text-red-700' : 'text-green-800'"
          >
            {{ armMessage[c.id]!.text }}
          </p>
        </li>
      </ul>
    </template>
  </div>
</template>
