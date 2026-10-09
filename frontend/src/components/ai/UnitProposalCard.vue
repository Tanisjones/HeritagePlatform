<script setup lang="ts">
/**
 * UnitProposalCard — preview of a unit the designer proposed (already
 * validated server-side against the city's published catalogue): objectives,
 * activities with their linked item / route and question counts, and the
 * server's warnings. Nothing is saved until "Crear borrador".
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useCityPath } from '@/composables/useCityPath'
import { htmlToText } from '@/utils/chatText'
import type { DesignerProposal } from '@/types/ai'
import AiBadge from './AiBadge.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'

const props = withDefaults(
  defineProps<{
    proposal: DesignerProposal
    /** City the unit belongs to (item links). */
    citySlug?: string | null
    /** Only the latest proposal can be acted on. */
    actionable?: boolean
    creating?: boolean
    /** The plan created from it (shows "Abrir borrador" instead of create). */
    createdPlanId?: string | null
    disabled?: boolean
  }>(),
  { citySlug: null, actionable: true, creating: false, createdPlanId: null, disabled: false },
)
const emit = defineEmits<{ create: []; requestChanges: []; open: [id: string] }>()
const { t } = useI18n()
const { cityPathFor } = useCityPath()

const unit = computed(() => props.proposal.unit)
const totalMinutes = computed(
  () =>
    unit.value.estimated_total_minutes ??
    (unit.value.activities.reduce((n, a) => n + (a.duration_minutes ?? 0), 0) || null),
)
const questionCount = computed(() => unit.value.activities.reduce((n, a) => n + a.questions.length, 0))
</script>

<template>
  <article class="rounded-xl border border-violet-300 bg-white shadow-sm overflow-hidden" data-testid="unit-proposal">
    <header class="bg-violet-50 border-b border-violet-200 px-4 py-3">
      <div class="flex flex-wrap items-center gap-2">
        <p class="text-xs font-semibold uppercase tracking-wide text-violet-800">{{ t('ai.designer.proposal.label') }}</p>
        <AiBadge size="xs" />
      </div>
      <h3 class="mt-1 text-lg font-bold text-gray-900">{{ unit.title }}</h3>
      <p v-if="unit.summary" class="mt-1 text-sm text-gray-700">{{ unit.summary }}</p>
      <p class="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs text-gray-600">
        <span v-if="unit.subject">{{ unit.subject }}</span>
        <span v-if="unit.grade_level">· {{ unit.grade_level }}</span>
        <span v-if="totalMinutes">· {{ t('ai.designer.proposal.minutes', { n: totalMinutes }) }}</span>
        <span>· {{ t('ai.designer.proposal.activityCount', unit.activities.length) }}</span>
        <span v-if="questionCount">· {{ t('ai.designer.proposal.questionCount', questionCount) }}</span>
      </p>
    </header>

    <div class="px-4 py-3 space-y-4 text-sm">
      <section v-if="unit.objectives.length">
        <h4 class="font-semibold text-gray-900">{{ t('ai.designer.proposal.objectives') }}</h4>
        <ul class="mt-1 list-disc pl-5 space-y-0.5 text-gray-700">
          <li v-for="(o, i) in unit.objectives" :key="i">{{ o }}</li>
        </ul>
      </section>

      <section>
        <h4 class="font-semibold text-gray-900">{{ t('ai.designer.proposal.activities') }}</h4>
        <ol class="mt-2 space-y-2">
          <li
            v-for="(a, i) in unit.activities"
            :key="i"
            class="rounded-lg border border-gray-200 p-3"
          >
            <div class="flex flex-wrap items-baseline justify-between gap-2">
              <p class="font-medium text-gray-900">{{ i + 1 }}. {{ a.title }}</p>
              <p class="text-xs text-gray-500">
                {{ t(`lessonPlans.activityTypes.${a.activity_type}`) }} · {{ t(`learning.kinds.${a.kind}`) }}
                <template v-if="a.duration_minutes"> · {{ t('ai.designer.proposal.minutes', { n: a.duration_minutes }) }}</template>
              </p>
            </div>
            <p v-if="a.instructions" class="mt-1 text-gray-700 line-clamp-3">{{ htmlToText(a.instructions) }}</p>
            <ul class="mt-2 flex flex-wrap gap-2 text-xs">
              <li v-if="a.heritage_item_id">
                <router-link
                  :to="cityPathFor(citySlug, `/heritage/${a.heritage_item_id}`)"
                  class="inline-flex items-center min-h-11 px-3 rounded-full bg-primary-50 text-primary-800 border border-primary-100 hover:underline"
                  target="_blank"
                >
                  {{ t('ai.designer.proposal.item') }}: {{ a.heritage_item_title }}
                </router-link>
              </li>
              <li v-if="a.route_id" class="inline-flex items-center min-h-8 px-2 rounded-full bg-secondary-50 text-secondary-800 border border-secondary-100">
                {{ t('ai.designer.proposal.route') }}: {{ a.route_title }}
              </li>
              <li v-if="a.questions.length" class="inline-flex items-center min-h-8 px-2 rounded-full bg-gray-100 text-gray-700">
                {{ t('ai.designer.proposal.questionCount', a.questions.length) }}
              </li>
            </ul>
          </li>
        </ol>
      </section>

      <section v-if="proposal.warnings.length" class="rounded-lg border border-amber-200 bg-amber-50 p-3" role="note">
        <h4 class="font-semibold text-amber-900">{{ t('ai.designer.proposal.warnings') }}</h4>
        <ul class="mt-1 list-disc pl-5 space-y-0.5 text-amber-900">
          <li v-for="(w, i) in proposal.warnings" :key="i">{{ w }}</li>
        </ul>
      </section>
    </div>

    <footer v-if="actionable" class="border-t border-gray-100 px-4 py-3 flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
      <button
        type="button"
        class="min-h-11 px-4 rounded-lg border border-gray-300 text-gray-800 font-medium hover:bg-gray-50 disabled:opacity-50"
        :disabled="disabled || creating"
        data-action="request-changes"
        @click="emit('requestChanges')"
      >
        {{ t('ai.designer.proposal.requestChanges') }}
      </button>
      <button
        v-if="createdPlanId"
        type="button"
        class="min-h-11 px-4 rounded-lg bg-primary-600 text-white font-semibold hover:bg-primary-700"
        @click="emit('open', createdPlanId)"
      >
        {{ t('ai.designer.proposal.openDraft') }}
      </button>
      <button
        v-else
        type="button"
        class="min-h-11 px-4 rounded-lg bg-primary-600 text-white font-semibold hover:bg-primary-700 disabled:opacity-50 inline-flex items-center justify-center gap-2"
        :disabled="disabled || creating"
        data-action="create-draft"
        @click="emit('create')"
      >
        <BaseSpinner v-if="creating" class="h-4 w-4" />
        {{ creating ? t('ai.designer.proposal.creating') : t('ai.designer.proposal.create') }}
      </button>
    </footer>
    <p v-if="actionable" class="px-4 pb-3 text-xs text-gray-500">{{ t('ai.designer.proposal.draftNote') }}</p>
  </article>
</template>
