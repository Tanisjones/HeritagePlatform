<script setup lang="ts">
/**
 * P.5 — public "lesson sheet" for a published + public LessonPlan.
 *
 * Read-only presentation of a plan's objectives, curriculum alignment, audience,
 * total time, and its ordered activities (each with type badge, instructions, and
 * a link to any bound heritage item / route / resource). Reachable by anyone for a
 * published-public plan; the backend get_queryset enforces visibility, so a private
 * plan 404s here for non-owners. Closes the F2.b.5 "pedagogical sheet" gap.
 */
import LicenseBadge from '@/components/common/LicenseBadge.vue'
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { lessonPlanService } from '@/services/api'
import { useAsyncAction } from '@/composables/useAsyncAction'
import { useCityPath } from '@/composables/useCityPath'
import type { LessonPlan, LessonActivity } from '@/types/heritage'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import TableScroller from '@/components/common/TableScroller.vue'
import AssignLessonDialog from '@/components/learning/AssignLessonDialog.vue'
import PackageExportDialog from '@/components/learning/PackageExportDialog.vue'
import PlanExportMenu from '@/components/learning/PlanExportMenu.vue'
import AiBadge from '@/components/ai/AiBadge.vue'
import VizRenderer from '@/components/inquiry/VizRenderer.vue'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const { cityPathFor } = useCityPath()
const { loading, error, run } = useAsyncAction()

const plan = ref<LessonPlan | null>(null)

// V3 Fase 1B: take the lesson in the platform; teachers can assign it.
const authStore = useAuthStore()
const canAssign = computed(() => authStore.isTeacher || authStore.isCurator || !!authStore.user?.is_staff)
const assignOpen = ref(false)

// V3 Fase 4: the "Exportar" menu. Answer-key formats for education authors
// and the plan's editors (the server enforces it); the participant PDF for all.
const canExportKey = computed(() => {
  const p = plan.value
  if (!p || !authStore.isAuthenticated) return false
  return authStore.isEducationAuthor || (p.author != null && authStore.user?.id === p.author)
    || authStore.isCuratorOf(p.city?.slug)
})
const hasQuestions = computed(() =>
  (plan.value?.activities || []).some((a) => (a.quiz_question_count ?? 0) > 0 || (a.questions?.length ?? 0) > 0),
)
const scormOpen = ref(false)

const orderedActivities = computed<LessonActivity[]>(() =>
  (plan.value?.activities || []).slice().sort((a, b) => a.order - b.order),
)

const totalMinutes = computed(() => {
  const explicit = plan.value?.estimated_total_minutes
  if (explicit != null) return explicit
  const sum = orderedActivities.value.reduce((acc, a) => acc + (a.duration_minutes || 0), 0)
  return sum > 0 ? sum : null
})

async function load() {
  await run(async () => {
    const res = await lessonPlanService.get(String(route.params.id))
    plan.value = res.data as LessonPlan
  })
}

/**
 * Resolve a link target for an activity's bound content, if any. The content
 * belongs to the plan's city, so link into that city rather than whichever
 * one the reader happens to be browsing.
 */
function activityLink(a: LessonActivity): { label: string; to: string } | null {
  const city = plan.value?.city?.slug
  if (a.heritage_item)
    return { label: a.heritage_item_title || t('lessonPlans.content.linkedHeritage'), to: cityPathFor(city, `/heritage/${a.heritage_item}`) }
  if (a.route) return { label: a.route_title || t('lessonPlans.content.linkedRoute'), to: cityPathFor(city, `/routes/${a.route}`) }
  if (a.educational_resource != null)
    return { label: a.educational_resource_title || t('lessonPlans.content.linkedResource'), to: cityPathFor(city, `/education/${a.educational_resource}`) }
  return null
}

onMounted(load)
</script>

<template>
  <div class="max-w-4xl mx-auto p-5">
    <ErrorBanner :message="error" @retry="load" />

    <div v-if="loading" class="flex justify-center py-16"><BaseSpinner class="h-8 w-8 text-primary-600" /></div>

    <EmptyState
      v-else-if="!plan"
      :title="t('lessonPlans.detail.notFoundTitle')"
      :message="t('lessonPlans.detail.notFoundMessage')"
    />

    <template v-else>
      <!-- header -->
      <header class="mb-6">
        <button type="button" class="inline-flex items-center min-h-11 text-sm text-primary-700 hover:underline mb-2" @click="router.back()">
          ← {{ t('common.back') }}
        </button>
        <div class="flex items-start justify-between gap-3 flex-wrap">
          <h1 class="text-3xl font-display font-bold text-gray-900 flex flex-wrap items-center gap-2">
            {{ plan.title }}
            <AiBadge v-if="plan.ai_assisted" />
          </h1>
          <div class="flex flex-wrap gap-2">
            <!-- V3 Fase 1B: in-platform player -->
            <RouterLink
              v-if="orderedActivities.length"
              :to="{ name: 'lesson-play', params: { id: plan.id } }"
              class="inline-flex items-center gap-1.5 px-4 rounded-lg bg-secondary-600 text-white text-sm font-semibold hover:bg-secondary-700 min-h-[44px]"
            >
              ▶ {{ t('learning.player.start') }}
            </RouterLink>
            <button
              v-if="canAssign"
              type="button"
              class="inline-flex items-center gap-1.5 px-4 rounded-lg border border-primary-300 text-primary-700 text-sm font-medium hover:bg-primary-50 min-h-[44px]"
              @click="assignOpen = true"
            >
              {{ t('learning.assign.button') }}
            </button>
            <PlanExportMenu
              class="self-center"
              :plan-id="plan.id"
              :plan-title="plan.title"
              :can-export-key="canExportKey"
              :has-questions="hasQuestions"
              @scorm="scormOpen = true"
            />
            <!-- A.4: projector/print mode of this same sheet -->
            <RouterLink
              :to="{ name: 'lesson-plan-class', params: { id: plan.id } }"
              class="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-primary-600 text-white text-sm font-medium hover:bg-primary-700"
            >
              📽 {{ t('lessonPlans.classMode.open') }}
            </RouterLink>
          </div>
        </div>
        <p v-if="plan.summary" class="mt-2 text-gray-700">{{ plan.summary }}</p>
        <div class="mt-3 flex flex-wrap gap-2 text-sm">
          <span v-if="plan.subject" class="px-2 py-0.5 rounded-full bg-neutral-100 text-neutral-700">{{ plan.subject }}</span>
          <span v-if="plan.grade_level" class="px-2 py-0.5 rounded-full bg-neutral-100 text-neutral-700">{{ t('lessonPlans.detail.grade') }}: {{ plan.grade_level }}</span>
          <span v-if="plan.audience" class="px-2 py-0.5 rounded-full bg-neutral-100 text-neutral-700">{{ plan.audience }}</span>
          <span v-if="totalMinutes != null" class="px-2 py-0.5 rounded-full bg-primary-100 text-primary-800">{{ totalMinutes }} {{ t('lessonPlans.fields.minutes') }}</span>
        </div>
        <LicenseBadge class="mt-3" :license="plan.license" />
      </header>

      <!-- objectives + curriculum + standards -->
      <section
        v-if="(plan.objectives && plan.objectives.length) || plan.curriculum_alignment || (plan.standards_detail && plan.standards_detail.length)"
        class="bg-white border border-gray-200 rounded-xl p-5 mb-6"
      >
        <div v-if="plan.objectives && plan.objectives.length">
          <h2 class="text-lg font-semibold text-gray-900 mb-2">{{ t('lessonPlans.detail.objectives') }}</h2>
          <ul class="list-disc list-inside space-y-1 text-gray-700">
            <li v-for="(obj, i) in plan.objectives" :key="i">{{ obj }}</li>
          </ul>
        </div>
        <div v-if="plan.standards_detail && plan.standards_detail.length" class="mt-4">
          <h3 class="text-sm font-semibold text-gray-900 mb-1">{{ t('lessonPlans.fields.standards') }}</h3>
          <ul class="space-y-1 text-sm text-gray-700">
            <li v-for="std in plan.standards_detail" :key="std.id">
              <span class="font-medium">{{ std.code }}</span> — {{ std.description }}
            </li>
          </ul>
        </div>
        <div v-if="plan.curriculum_alignment" class="mt-4 text-sm text-gray-600">
          <span class="font-medium">{{ t('lessonPlans.fields.curriculum') }}:</span> {{ plan.curriculum_alignment }}
        </div>
      </section>

      <!-- activity sequence -->
      <section>
        <h2 class="text-xl font-semibold text-gray-900 mb-3">{{ t('lessonPlans.activities') }}</h2>
        <ol class="space-y-3">
          <li
            v-for="(a, index) in orderedActivities"
            :key="a.id || index"
            class="bg-white border border-gray-200 rounded-xl p-5"
          >
            <div class="flex items-center gap-3 mb-2">
              <span class="flex-shrink-0 w-7 h-7 rounded-full bg-primary-600 text-white text-sm flex items-center justify-center">{{ index + 1 }}</span>
              <h3 class="font-semibold text-gray-900">{{ a.title }}</h3>
              <span class="px-2 py-0.5 rounded-full bg-secondary-100 text-secondary-800 text-xs">{{ t(`lessonPlans.activityTypes.${a.activity_type}`) }}</span>
              <span v-if="a.duration_minutes" class="ml-auto text-xs text-gray-500">{{ a.duration_minutes }} {{ t('lessonPlans.fields.minutes') }}</span>
            </div>
            <!-- instructions are sanitized server-side (nh3); safe to render as HTML -->
            <div v-if="a.instructions" class="prose prose-sm max-w-none text-gray-700" v-html="a.instructions"></div>
            <div v-if="activityLink(a)" class="mt-3">
              <RouterLink :to="activityLink(a)!.to" class="inline-flex items-center gap-1 min-h-11 text-sm text-primary-700 hover:underline">
                <span aria-hidden="true">🔗</span> {{ activityLink(a)!.label }}
              </RouterLink>
            </div>
            <!-- A.5: a bound quiz surfaces on the sheet (questions live in the LOM layer) -->
            <p v-if="a.lom_general" class="mt-2 text-sm text-secondary-800">
              ❓ {{ t('lessonPlans.content.quiz') }}: {{ a.lom_general_title || '' }}
              <template v-if="a.quiz_question_count != null">
                ({{ t('lessonPlans.content.questionCount', a.quiz_question_count) }})
              </template>
            </p>
            <!-- V3 Fase 3: a live data visualization -->
            <div v-if="a.visualization" class="mt-3 space-y-1" data-testid="activity-viz">
              <p v-if="a.visualization_title" class="text-sm font-medium text-gray-800">📊 {{ a.visualization_title }}</p>
              <VizRenderer :visualization-id="a.visualization" :title="a.visualization_title || ''" :city-slug="plan.city?.slug ?? null" />
            </div>
            <p v-if="a.materials" class="mt-2 text-xs text-gray-500">{{ t('lessonPlans.detail.materials') }}: {{ a.materials }}</p>
          </li>
        </ol>
        <div v-if="orderedActivities.length === 0" class="text-center text-gray-500 py-8 border border-dashed border-gray-200 rounded-lg">
          {{ t('lessonPlans.noActivities') }}
        </div>
      </section>

      <!-- A.8: evaluation criteria (rubrics), student/parent-readable -->
      <section v-if="plan.rubrics && plan.rubrics.length" class="mt-6">
        <h2 class="text-xl font-semibold text-gray-900 mb-1">{{ t('lessonPlans.detail.evaluation') }}</h2>
        <p class="text-sm text-gray-500 mb-3">{{ t('lessonPlans.detail.evaluationHint') }}</p>
        <div v-for="rubric in plan.rubrics" :key="rubric.id" class="bg-white border border-gray-200 rounded-xl p-5 mb-3">
          <h3 class="font-semibold text-gray-900">{{ rubric.title }}</h3>
          <p v-if="rubric.description" class="text-sm text-gray-600 mb-2">{{ rubric.description }}</p>
          <TableScroller v-if="rubric.criteria && rubric.criteria.length">
            <table class="w-full text-sm">
              <thead>
                <tr class="text-left text-gray-500 border-b border-gray-200">
                  <th class="py-1.5 font-medium">{{ t('lessonPlans.detail.criterion') }}</th>
                  <th class="py-1.5 font-medium text-right">{{ t('lessonPlans.detail.points') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="c in [...rubric.criteria].sort((a, b) => a.order - b.order)" :key="c.id || c.label" class="border-b border-gray-100 last:border-0 align-top">
                  <td class="py-1.5 text-gray-800">
                    {{ c.label }}
                    <!-- performance levels, when the rubric defines them -->
                    <span v-if="c.levels?.length" class="block text-xs text-gray-500 mt-0.5">
                      <template v-for="(lvl, li) in c.levels" :key="li">
                        <span class="mr-3">{{ lvl.level }}<template v-if="lvl.points != null"> ({{ lvl.points }})</template><template v-if="lvl.descriptor">: {{ lvl.descriptor }}</template></span>
                      </template>
                    </span>
                  </td>
                  <td class="py-1.5 text-right tabular-nums">{{ c.max_points }}</td>
                </tr>
              </tbody>
            </table>
          </TableScroller>
        </div>
      </section>

      <PackageExportDialog
        v-if="canExportKey"
        :open="scormOpen"
        :plan-id="plan.id"
        :plan-title="plan.title"
        @close="scormOpen = false"
      />
      <AssignLessonDialog
        v-if="canAssign"
        :open="assignOpen"
        :lesson-id="plan.id"
        :lesson-title="plan.title"
        @close="assignOpen = false"
      />
    </template>
  </div>
</template>
