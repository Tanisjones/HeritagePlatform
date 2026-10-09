<script setup lang="ts">
/**
 * V3 Fase 1B — in-platform lesson player (route: /:citySlug/learn/plans/:id/play).
 *
 * Mobile-first, one activity at a time with a progress bar. Each activity
 * renders its (server-sanitized) instructions, the bound content card, its
 * own quiz with immediate formative feedback, a field-task card linking to
 * the campaign capture page, or a discussion prompt. Flow and resume logic
 * live in useLessonPlayer; `?assignment=<id>` picks the assignment.
 */
import { computed, onMounted, reactive, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useLessonPlayer } from '@/composables/useLessonPlayer'
import { useCityPath } from '@/composables/useCityPath'
import { learningLookupService } from '@/services/learning'
import { resolveMediaUrl } from '@/utils/apiUrl'
import { primaryImageAlt } from '@/utils/mediaAlt'
import { formatDateTime, scoreText } from '@/utils/learning'
import type { LessonActivity } from '@/types/heritage'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import PlayerQuestion from '@/components/learning/PlayerQuestion.vue'
import VizRenderer from '@/components/inquiry/VizRenderer.vue'

const route = useRoute()
const { t, locale } = useI18n()
const { cityPathFor } = useCityPath()
const player = useLessonPlayer()
const {
  lesson,
  loading,
  error,
  actionError,
  busy,
  phase,
  index,
  attempt,
  assignmentId,
  answers,
  responses,
  answering,
  answerErrors,
  activities,
  current,
  isLast,
  progressPercent,
  assignments,
  assignment,
  inProgress,
  bestCompleted,
  attemptsLeft,
  startBlock,
  unansweredCount,
} = player

const lessonId = computed(() => String(route.params.id))
const citySlug = computed(() => lesson.value?.city?.slug ?? null)
const planPath = computed(() => cityPathFor(citySlug.value, `/learn/plans/${lessonId.value}`))

function load() {
  const requested = typeof route.query.assignment === 'string' ? route.query.assignment : null
  return player.load(lessonId.value, requested)
}

// Bound heritage item: title/description/image for the content card
// (the play payload only carries the id and title).
type ItemCard = { title: string; description: string; image: string; imageAlt: string }
const itemCards = reactive<Record<string, ItemCard | null>>({})
async function loadItem(id: string) {
  if (id in itemCards) return
  itemCards[id] = null
  try {
    const item = (await learningLookupService.heritageItem(id)).data
    itemCards[id] = {
      title: item.title,
      description: item.description || '',
      image: resolveMediaUrl(item.primary_image || item.main_image?.file || ''),
      imageAlt: primaryImageAlt(item, t('a11y.altText.imageOf', { title: item.title })),
    }
  } catch {
    /* the card falls back to the title from the play payload */
  }
}
watch(
  current,
  (a) => {
    if (a?.heritage_item) void loadItem(String(a.heritage_item))
  },
  { immediate: true },
)

function contentLink(a: LessonActivity): { label: string; to: string } | null {
  if (a.heritage_item)
    return {
      label: a.heritage_item_title || t('lessonPlans.content.linkedHeritage'),
      to: cityPathFor(citySlug.value, `/heritage/${a.heritage_item}`),
    }
  if (a.route)
    return { label: a.route_title || t('lessonPlans.content.linkedRoute'), to: cityPathFor(citySlug.value, `/routes/${a.route}`) }
  if (a.educational_resource != null)
    return {
      label: a.educational_resource_title || t('lessonPlans.content.linkedResource'),
      to: cityPathFor(citySlug.value, `/education/${a.educational_resource}`),
    }
  return null
}

const startLabel = computed(() => (inProgress.value ? t('learning.player.resume') : t('learning.player.start')))
const canRetry = computed(() => !startBlock.value && (attemptsLeft.value === null || attemptsLeft.value > 0))
const lastScore = computed(() => scoreText(attempt.value?.score, attempt.value?.max_score))

function retry() {
  player.reset()
  void player.start()
}

onMounted(load)
</script>

<template>
  <div class="max-w-2xl mx-auto px-4 py-4 sm:py-6 pb-28">
    <ErrorBanner :message="error" @retry="load" />

    <div v-if="loading" class="flex justify-center py-16"><BaseSpinner class="h-8 w-8 text-primary-600" /></div>

    <EmptyState
      v-else-if="!lesson"
      :title="t('lessonPlans.detail.notFoundTitle')"
      :description="t('learning.player.notPlayable')"
    />

    <template v-else>
      <header class="mb-4">
        <RouterLink :to="planPath" class="inline-flex items-center text-sm text-primary-600 hover:underline min-h-[44px]">
          ← {{ t('learning.player.backToPlan') }}
        </RouterLink>
        <h1 class="text-2xl sm:text-3xl font-display font-bold text-gray-900">{{ lesson.title }}</h1>
      </header>

      <!-- ── intro ─────────────────────────────────────────────── -->
      <section v-if="phase === 'intro'" class="space-y-4" data-testid="player-intro">
        <p v-if="lesson.summary" class="text-gray-700">{{ lesson.summary }}</p>
        <p class="text-sm text-gray-500">{{ t('learning.player.activityCount', activities.length) }}</p>

        <div v-if="assignments.length" class="bg-white border border-gray-200 rounded-xl p-4 space-y-2">
          <label for="player-assignment" class="block text-sm font-medium text-gray-700">
            {{ t('learning.player.assignment') }}
          </label>
          <select
            id="player-assignment"
            v-model="assignmentId"
            class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px]"
          >
            <option v-for="a in assignments" :key="a.id" :value="a.id">{{ a.group_title }}</option>
            <option value="">{{ t('learning.player.onMyOwn') }}</option>
          </select>
          <ul v-if="assignment" class="text-sm text-gray-600 space-y-0.5">
            <li v-if="assignment.due_at">{{ t('learning.player.dueAt', { date: formatDateTime(assignment.due_at, locale) }) }}</li>
            <li v-if="attemptsLeft !== null">{{ t('learning.player.attemptsLeft', { n: attemptsLeft }) }}</li>
          </ul>
        </div>

        <p v-if="bestCompleted" class="text-sm text-gray-700">
          {{ t('learning.player.bestSoFar', { score: scoreText(bestCompleted.score, bestCompleted.max_score) }) }}
        </p>

        <p v-if="startBlock" class="text-sm text-amber-900 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2" role="status">
          {{ t(`learning.player.blocked.${startBlock}`) }}
        </p>
        <p v-else-if="!activities.length" class="text-sm text-gray-500">{{ t('lessonPlans.noActivities') }}</p>

        <ErrorBanner :message="actionError" :retryable="false" dense />

        <button
          type="button"
          class="w-full sm:w-auto px-6 rounded-xl bg-primary-600 text-white text-lg font-semibold min-h-[52px] hover:bg-primary-700 disabled:opacity-50"
          :disabled="busy || !!startBlock || !activities.length"
          @click="player.start()"
        >
          {{ busy ? t('common.loading') : startLabel }}
        </button>
      </section>

      <!-- ── playing ───────────────────────────────────────────── -->
      <section v-else-if="phase === 'playing' && current" class="space-y-4" data-testid="player-activity">
        <div>
          <div class="flex justify-between text-xs text-gray-500 mb-1">
            <span>{{ t('learning.player.stepOf', { n: index + 1, total: activities.length }) }}</span>
            <span>{{ progressPercent }}%</span>
          </div>
          <div
            class="h-2 rounded-full bg-gray-200 overflow-hidden"
            role="progressbar"
            :aria-valuenow="index + 1"
            aria-valuemin="1"
            :aria-valuemax="activities.length"
            :aria-label="t('learning.player.progress')"
          >
            <div class="h-full bg-primary-600 transition-all" :style="{ width: `${progressPercent}%` }"></div>
          </div>
        </div>

        <article class="space-y-4">
          <div>
            <div class="flex flex-wrap gap-2 text-xs mb-1">
              <span class="px-2 py-0.5 rounded-full bg-secondary-100 text-secondary-800">
                {{ t(`learning.kinds.${current.kind || 'content'}`) }}
              </span>
              <span v-if="current.duration_minutes" class="px-2 py-0.5 rounded-full bg-gray-100 text-gray-600">
                {{ current.duration_minutes }} {{ t('lessonPlans.fields.minutes') }}
              </span>
            </div>
            <h2 class="text-xl font-semibold text-gray-900">{{ current.title }}</h2>
          </div>

          <!-- instructions are sanitized server-side (nh3); the ONLY v-html here -->
          <div v-if="current.instructions" class="prose prose-sm max-w-none text-gray-800" v-html="current.instructions"></div>

          <!-- bound content -->
          <div v-if="contentLink(current)" class="bg-white border border-gray-200 rounded-xl overflow-hidden">
            <img
              v-if="current.heritage_item && itemCards[String(current.heritage_item)]?.image"
              :src="itemCards[String(current.heritage_item)]!.image"
              :alt="itemCards[String(current.heritage_item)]!.imageAlt"
              class="w-full h-44 object-cover"
              loading="lazy"
            />
            <div class="p-4">
              <h3 class="font-semibold text-gray-900">
                {{ (current.heritage_item && itemCards[String(current.heritage_item)]?.title) || contentLink(current)!.label }}
              </h3>
              <p
                v-if="current.heritage_item && itemCards[String(current.heritage_item)]?.description"
                class="mt-1 text-sm text-gray-600 line-clamp-4 whitespace-pre-line"
              >
                {{ itemCards[String(current.heritage_item)]!.description }}
              </p>
              <RouterLink
                :to="contentLink(current)!.to"
                class="mt-2 inline-flex items-center text-sm font-medium text-primary-600 hover:underline min-h-[44px]"
              >
                {{ t('learning.player.openContent') }} →
              </RouterLink>
            </div>
          </div>

          <!-- V3 Fase 3: a live data visualization -->
          <section
            v-if="current.visualization"
            class="bg-white border border-gray-200 rounded-xl p-4 space-y-2"
            data-testid="player-viz"
            :aria-label="current.visualization_title || t('inquiry.player.viz')"
          >
            <h3 v-if="current.visualization_title" class="font-semibold text-gray-900">{{ current.visualization_title }}</h3>
            <VizRenderer
              :key="current.visualization"
              :visualization-id="current.visualization"
              :title="current.visualization_title || ''"
              :city-slug="citySlug"
            />
          </section>

          <!-- field task -->
          <div v-if="current.kind === 'field_task'" class="bg-emerald-50 border border-emerald-200 rounded-xl p-4">
            <h3 class="font-semibold text-emerald-900">{{ t('learning.player.fieldTask') }}</h3>
            <p class="text-sm text-emerald-900 mt-1">
              {{ current.campaign ? t('learning.player.fieldTaskCampaign', { title: current.campaign_title || '' }) : t('learning.player.fieldTaskHelp') }}
            </p>
            <RouterLink
              v-if="current.campaign"
              :to="cityPathFor(citySlug, `/campaigns/${current.campaign}`)"
              class="mt-3 inline-flex items-center justify-center px-4 rounded-lg bg-emerald-700 text-white font-medium min-h-[44px] hover:bg-emerald-800"
            >
              {{ t('learning.player.openCapture') }}
            </RouterLink>
          </div>

          <!-- discussion -->
          <div v-if="current.kind === 'discussion'" class="bg-indigo-50 border border-indigo-200 rounded-xl p-4">
            <h3 class="font-semibold text-indigo-900">{{ t('learning.player.discussion') }}</h3>
            <p class="text-sm text-indigo-900 mt-1">{{ t('learning.player.discussionHelp') }}</p>
          </div>

          <!-- quiz (any activity that carries questions: they all count in the score) -->
          <div v-if="player.questionsOf(current).length" class="space-y-3">
            <PlayerQuestion
              v-for="(q, qi) in player.questionsOf(current)"
              :key="q.id"
              v-model="responses[q.id as string]"
              :question="q"
              :number="qi + 1"
              :result="answers[q.id as string] ?? null"
              :answering="!!answering[q.id as string]"
              :error="answerErrors[q.id as string] ?? null"
              @check="player.answer(q)"
            />
          </div>
        </article>

        <p v-if="isLast && unansweredCount" class="text-sm text-amber-900 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2" role="status">
          {{ t('learning.player.unanswered', unansweredCount) }}
        </p>
        <ErrorBanner :message="actionError" :retryable="false" dense />

        <!-- sticky bottom navigation (thumb reach on phones) -->
        <nav
          class="fixed inset-x-0 bottom-0 z-30 bg-white/95 backdrop-blur border-t border-gray-200 px-4 py-3"
          :aria-label="t('learning.player.navigation')"
        >
          <div class="max-w-2xl mx-auto flex gap-3">
            <button
              type="button"
              class="flex-1 rounded-xl border border-gray-300 text-gray-800 font-medium min-h-[48px] disabled:opacity-40"
              :disabled="index === 0 || busy"
              @click="player.prev()"
            >
              {{ t('learning.player.prev') }}
            </button>
            <button
              type="button"
              class="flex-[2] rounded-xl bg-primary-600 text-white font-semibold min-h-[48px] hover:bg-primary-700 disabled:opacity-50"
              :disabled="busy"
              @click="player.next()"
            >
              {{ busy ? t('common.loading') : isLast ? t('learning.player.finish') : t('learning.player.next') }}
            </button>
          </div>
        </nav>
      </section>

      <!-- ── summary ───────────────────────────────────────────── -->
      <section v-else-if="phase === 'summary'" class="space-y-4 text-center" data-testid="player-summary" aria-live="polite">
        <div class="bg-white border border-gray-200 rounded-2xl p-6">
          <p class="text-4xl" aria-hidden="true">🎉</p>
          <h2 class="mt-2 text-xl font-semibold text-gray-900">{{ t('learning.player.doneTitle') }}</h2>
          <p v-if="lastScore" class="mt-3 text-3xl font-bold text-primary-700" data-testid="summary-score">{{ lastScore }}</p>
          <p v-if="lastScore" class="text-sm text-gray-500">{{ t('learning.player.scoreLabel') }}</p>
          <p v-if="attempt?.pending_review" class="mt-3 text-sm text-amber-900 bg-amber-50 rounded-lg px-3 py-2">
            {{ t('learning.player.pendingReview', attempt.pending_review) }}
          </p>
        </div>
        <div class="flex flex-col sm:flex-row gap-2 justify-center">
          <RouterLink
            :to="planPath"
            class="inline-flex items-center justify-center px-5 rounded-xl border border-gray-300 text-gray-800 font-medium min-h-[48px]"
          >
            {{ t('learning.player.backToPlan') }}
          </RouterLink>
          <RouterLink
            to="/mis-tareas"
            class="inline-flex items-center justify-center px-5 rounded-xl border border-gray-300 text-gray-800 font-medium min-h-[48px]"
          >
            {{ t('learning.myAssignments.title') }}
          </RouterLink>
          <button
            v-if="canRetry"
            type="button"
            class="px-5 rounded-xl bg-primary-600 text-white font-semibold min-h-[48px] hover:bg-primary-700"
            @click="retry"
          >
            {{ t('learning.player.retry') }}
          </button>
        </div>
      </section>
    </template>
  </div>
</template>
