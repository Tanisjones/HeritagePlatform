<script setup lang="ts">
/**
 * V3 Fase 1B — "Mis tareas": assignments of the groups I belong to
 * (GET /learning/assignments/?mine=1) with my attempt status for each
 * (GET /learning/attempts/), plus my groups (GET /learning/groups/mine/).
 * Self-contained so the account hub can mount it too.
 */
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { assignmentService, attemptService, fetchAllPages, learningGroupService } from '@/services/learning'
import { useCityPath } from '@/composables/useCityPath'
import { extractApiError } from '@/utils/apiError'
import { formatDateTime, scoreText } from '@/utils/learning'
import type { Assignment, Attempt, LearningGroup } from '@/types/learning'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'

withDefaults(defineProps<{ compact?: boolean }>(), { compact: false })

const { t, locale } = useI18n()
const { cityPathFor } = useCityPath()

const loading = ref(false)
const error = ref<string | null>(null)
const assignments = ref<Assignment[]>([])
const attempts = ref<Attempt[]>([])
const groups = ref<LearningGroup[]>([])

async function load() {
  loading.value = true
  error.value = null
  try {
    const [a, at, g] = await Promise.all([
      fetchAllPages<Assignment>((page) => assignmentService.mine({ page })),
      fetchAllPages<Attempt>((page) => attemptService.list({ page })),
      learningGroupService.mine().then((r) => r.data),
    ])
    assignments.value = a
    attempts.value = at
    groups.value = g
  } catch (e) {
    error.value = extractApiError(e)
  } finally {
    loading.value = false
  }
}

type Row = {
  assignment: Assignment
  status: 'not_started' | 'in_progress' | 'completed'
  best: Attempt | null
  pending: number
  attemptsUsed: number
  canPlay: boolean
  to: string
}

const groupCity = (groupId: string) => groups.value.find((g) => g.id === groupId)?.city ?? null

const rows = computed<Row[]>(() =>
  assignments.value.map((assignment) => {
    const mine = attempts.value.filter((a) => a.assignment === assignment.id)
    const open = mine.find((a) => a.status === 'in_progress') ?? null
    const completed = mine.filter((a) => a.status === 'completed')
    const best = completed.reduce<Attempt | null>(
      (acc, a) => (!acc || (a.score ?? -1) > (acc.score ?? -1) ? a : acc),
      null,
    )
    const status: Row['status'] = open ? 'in_progress' : completed.length ? 'completed' : 'not_started'
    const left = assignment.max_attempts ? assignment.max_attempts - mine.length : Infinity
    return {
      assignment,
      status,
      best,
      pending: completed.reduce((n, a) => n + (a.pending_review || 0), 0),
      attemptsUsed: mine.length,
      canPlay: assignment.is_open && (!!open || left > 0),
      to: `${cityPathFor(assignment.lesson_city || groupCity(assignment.group), `/learn/plans/${assignment.lesson}/play`)}?assignment=${assignment.id}`,
    }
  }),
)

const statusClass: Record<Row['status'], string> = {
  not_started: 'bg-gray-100 text-gray-700',
  in_progress: 'bg-amber-100 text-amber-800',
  completed: 'bg-green-100 text-green-800',
}

function ctaLabel(row: Row): string {
  if (row.status === 'in_progress') return t('learning.player.resume')
  if (row.status === 'completed') return t('learning.player.retry')
  return t('learning.player.start')
}

onMounted(load)
</script>

<template>
  <section class="space-y-4" data-testid="my-assignments">
    <div class="flex items-center justify-between gap-3 flex-wrap">
      <h2 v-if="compact" class="text-lg font-semibold text-gray-900">{{ t('learning.myAssignments.title') }}</h2>
      <RouterLink
        to="/grupos/unirse"
        class="inline-flex items-center px-3 rounded-lg border border-primary-300 text-primary-700 text-sm font-medium min-h-[44px] hover:bg-primary-50"
      >
        + {{ t('learning.join.title') }}
      </RouterLink>
    </div>

    <ErrorBanner :message="error" @retry="load" />
    <div v-if="loading" class="flex justify-center py-8"><BaseSpinner class="h-6 w-6 text-primary-600" /></div>

    <template v-else-if="!error">
      <p v-if="!rows.length" class="text-center text-gray-500 py-8 border border-dashed border-gray-200 rounded-xl">
        {{ groups.length ? t('learning.myAssignments.emptyWithGroups') : t('learning.myAssignments.empty') }}
      </p>

      <ul v-else class="space-y-3">
        <li v-for="row in rows" :key="row.assignment.id" class="bg-white border border-gray-200 rounded-xl p-4">
          <div class="flex items-start justify-between gap-2 flex-wrap">
            <div class="min-w-0">
              <h3 class="font-semibold text-gray-900">{{ row.assignment.lesson_title }}</h3>
              <p class="text-xs text-gray-500">{{ row.assignment.group_title }}</p>
            </div>
            <span class="px-2 py-0.5 rounded-full text-xs font-medium" :class="statusClass[row.status]">
              {{ t(`learning.status.${row.status}`) }}
            </span>
          </div>
          <ul class="mt-2 text-sm text-gray-600 space-y-0.5">
            <li v-if="row.assignment.due_at">
              {{ t('learning.player.dueAt', { date: formatDateTime(row.assignment.due_at, locale) }) }}
            </li>
            <li v-if="!row.assignment.is_open" class="text-gray-500">{{ t('learning.myAssignments.closed') }}</li>
            <li v-if="row.best && scoreText(row.best.score, row.best.max_score)">
              {{ t('learning.player.bestSoFar', { score: scoreText(row.best.score, row.best.max_score) }) }}
            </li>
            <li v-if="row.pending" class="text-amber-800">{{ t('learning.player.pendingReview', row.pending) }}</li>
          </ul>
          <RouterLink
            v-if="row.canPlay"
            :to="row.to"
            class="mt-3 inline-flex items-center justify-center px-4 rounded-lg bg-primary-600 text-white font-medium min-h-[44px] hover:bg-primary-700"
          >
            {{ ctaLabel(row) }}
          </RouterLink>
        </li>
      </ul>

      <div v-if="groups.length" class="pt-2">
        <h3 class="text-sm font-semibold text-gray-700 mb-2">{{ t('learning.myAssignments.myGroups') }}</h3>
        <ul class="space-y-2">
          <li
            v-for="g in groups"
            :key="g.id"
            class="flex items-center justify-between gap-2 flex-wrap bg-gray-50 rounded-lg px-3 py-2 text-sm"
          >
            <span class="text-gray-800">{{ g.title }}</span>
            <RouterLink
              v-if="g.study_join_code"
              :to="`/estudios/${g.study_join_code}`"
              class="inline-flex items-center text-blue-700 font-medium hover:underline min-h-[44px]"
            >
              {{ t('learning.join.studyCta') }}
            </RouterLink>
          </li>
        </ul>
      </div>
    </template>
  </section>
</template>
