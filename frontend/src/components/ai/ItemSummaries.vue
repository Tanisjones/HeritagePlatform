<script setup lang="ts">
/**
 * ItemSummaries — the heritage item explained at three levels (Fácil /
 * General / Avanzado) in the UI language. Everyone sees APPROVED summaries
 * (fallback: the item's description). Education authors (teachers, curators
 * of any city via a CityRole grant, staff) also get the drafts and can
 * propose / regenerate / edit a DRAFT per level and language. An APPROVED
 * summary is the curators' (server rule: 403 otherwise): only a curator of the
 * ITEM's city sees Editar / Regenerar on it, and "Aprobar" on a draft.
 * Editing sends a summary back to draft, so it must be approved again.
 *
 * Renders nothing for the public when there is no approved summary in their
 * language — the description above already says everything there is.
 */
import { computed, onMounted, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useAuthStore } from '@/stores/auth'
import { itemSummaryService } from '@/services/aiAssistants'
import { useAIAvailability } from '@/services/aiAvailability'
import { useAiError } from '@/composables/useAiError'
import { useConfirm } from '@/composables/useDialogs'
import { extractApiError } from '@/utils/apiError'
import {
  SUMMARY_LANGUAGES,
  SUMMARY_LEVELS,
  baseLanguage,
  canApproveSummary,
  canChangeSummary,
  findSummary,
  hasApprovedIn,
  summaryForDisplay,
  upsertSummary,
} from '@/utils/itemSummaries'
import type { ItemSummary, SummaryLevel } from '@/types/ai'
import AiBadge from './AiBadge.vue'
import AiPanel from './AiPanel.vue'

const props = defineProps<{
  itemId: string
  /** Slug of the item's own city (approval is per city). */
  citySlug?: string | null
  description: string
}>()

const { t, locale } = useI18n()
const uid = useId()
const auth = useAuthStore()
const { isAvailable: aiAvailable, refresh: refreshAi } = useAIAvailability()
const { aiErrorMessage } = useAiError()
const { confirm } = useConfirm()

// Same population the API calls an education author (never the legacy
// profile role slug 'curator', which grants nothing server-side).
const canAuthor = computed(() => !!auth.isEducationAuthor)
const isItemCurator = computed(() => !!auth.isCuratorOf?.(props.citySlug ?? null))

const summaries = ref<ItemSummary[]>([])
const loaded = ref(false)
const level = ref<SummaryLevel>('general')
const uiLanguage = computed(() => baseLanguage(String(locale.value)))
const authorLanguage = ref<string>(baseLanguage(String(locale.value)))

async function load() {
  loaded.value = false
  try {
    summaries.value = await itemSummaryService.list(props.itemId)
  } catch {
    summaries.value = []
  } finally {
    loaded.value = true
  }
}
onMounted(() => {
  void load()
  if (canAuthor.value) void refreshAi()
})
watch(() => props.itemId, () => void load())

const visible = computed(() => loaded.value && (canAuthor.value || hasApprovedIn(summaries.value, uiLanguage.value)))
const display = computed(() => summaryForDisplay(summaries.value, level.value, uiLanguage.value, props.description))

// --- author tools ---------------------------------------------------------------
const current = computed(() => findSummary(summaries.value, level.value, authorLanguage.value))
const canApprove = computed(() => canApproveSummary(current.value, isItemCurator.value))
/** An approved summary only a curator of the item's city may change. */
const locked = computed(() => !canChangeSummary(current.value, isItemCurator.value))
const generateLabel = computed(() =>
  current.value
    ? t('ai.summaries.regenerate')
    : isItemCurator.value
      ? t('ai.summaries.generate')
      : t('ai.summaries.proposeDraft'),
)
const forbidden = (err: unknown) => (err as { response?: { status?: number } } | null)?.response?.status === 403
const busy = ref<'generate' | 'save' | 'approve' | null>(null)
const error = ref('')
const note = ref('')
const editing = ref(false)
const editText = ref('')
watch([level, authorLanguage], () => {
  editing.value = false
  error.value = ''
  note.value = ''
})

async function generate() {
  if (busy.value || locked.value) return
  if (current.value) {
    const ok = await confirm({
      title: t('ai.summaries.regenerateTitle'),
      message: t('ai.summaries.regenerateMessage'),
      confirmLabel: t('ai.proposal.regenerate'),
    })
    if (!ok) return
  }
  busy.value = 'generate'
  error.value = ''
  note.value = ''
  try {
    const s = await itemSummaryService.generate(
      { heritage_item: props.itemId, level: level.value, language: authorLanguage.value },
      props.citySlug ?? null,
    )
    summaries.value = upsertSummary(summaries.value, s)
    note.value = t('ai.summaries.generated')
  } catch (err) {
    error.value = forbidden(err) ? t('ai.summaries.errors.approvedForbidden') : aiErrorMessage(err)
  } finally {
    busy.value = null
  }
}

function startEdit() {
  if (locked.value) return
  editText.value = current.value?.text ?? ''
  editing.value = true
}

async function saveEdit() {
  const s = current.value
  if (!s || busy.value || !editText.value.trim()) return
  busy.value = 'save'
  error.value = ''
  try {
    summaries.value = upsertSummary(summaries.value, await itemSummaryService.update(s.id, editText.value.trim()))
    editing.value = false
    note.value = t('ai.summaries.saved')
  } catch (err) {
    error.value = forbidden(err) ? t('ai.summaries.errors.approvedForbidden') : extractApiError(err, t('common.errorSaving'))
  } finally {
    busy.value = null
  }
}

async function approve() {
  const s = current.value
  if (!s || busy.value) return
  busy.value = 'approve'
  error.value = ''
  try {
    summaries.value = upsertSummary(summaries.value, await itemSummaryService.approve(s.id))
    note.value = t('ai.summaries.approved')
  } catch (err) {
    const status = (err as { response?: { status?: number } })?.response?.status
    error.value = status === 403 ? t('ai.summaries.errors.approveForbidden') : extractApiError(err, t('common.errorGeneric'))
  } finally {
    busy.value = null
  }
}
</script>

<template>
  <section
    v-if="visible"
    class="bg-white rounded-2xl shadow-xl p-6 md:p-8 space-y-4"
    :aria-labelledby="`${uid}-title`"
    data-testid="item-summaries"
  >
    <div class="flex flex-wrap items-center justify-between gap-3">
      <h2 :id="`${uid}-title`" class="font-display text-xl md:text-2xl font-bold text-gray-900">{{ t('ai.summaries.title') }}</h2>
      <fieldset>
        <legend class="sr-only">{{ t('ai.summaries.levelLabel') }}</legend>
        <div class="inline-flex rounded-xl border border-gray-200 bg-gray-50 p-1">
          <label
            v-for="lv in SUMMARY_LEVELS"
            :key="lv"
            class="min-h-11 px-3 sm:px-4 inline-flex items-center rounded-lg text-sm font-medium cursor-pointer focus-within:ring-2 focus-within:ring-primary-500"
            :class="level === lv ? 'bg-white shadow text-primary-800' : 'text-gray-600 hover:text-gray-900'"
          >
            <input v-model="level" type="radio" class="sr-only" :name="`${uid}-level`" :value="lv" :data-level="lv" />
            {{ t(`ai.summaries.levels.${lv}`) }}
          </label>
        </div>
      </fieldset>
    </div>

    <div aria-live="polite">
      <p v-if="display.source === 'summary'" class="flex flex-wrap items-center gap-2 text-xs text-gray-500 mb-2">
        <AiBadge v-if="display.summary?.ai_model" size="xs" />
        <span>{{ t('ai.summaries.reviewed') }}</span>
      </p>
      <p v-else class="text-xs text-gray-500 mb-2" data-testid="summary-fallback">{{ t('ai.summaries.fallback') }}</p>
      <div class="text-gray-700 leading-relaxed whitespace-pre-line" data-testid="summary-text">{{ display.text }}</div>
    </div>

    <!-- Education authors: drafts, generation, edit, approval -->
    <AiPanel
      v-if="canAuthor"
      :title="t('ai.summaries.authorTitle')"
      :loading="busy === 'generate'"
      :loading-text="t('ai.summaries.generating')"
      :error="error"
      :note="note"
    >
      <div class="flex flex-wrap items-center gap-2 text-sm">
        <label :for="`${uid}-lang`" class="text-gray-700">{{ t('ai.summaries.language') }}</label>
        <select :id="`${uid}-lang`" v-model="authorLanguage" class="min-h-11 px-3 border border-gray-300 rounded-lg bg-white">
          <option v-for="lang in SUMMARY_LANGUAGES" :key="lang" :value="lang">{{ t(`ai.summaries.languages.${lang}`) }}</option>
        </select>
        <span class="text-gray-500">· {{ t(`ai.summaries.levels.${level}`) }}</span>
      </div>

      <div v-if="current" class="rounded-lg bg-white border border-violet-200 p-3 space-y-2" data-testid="summary-draft">
        <p class="flex flex-wrap items-center gap-2 text-xs">
          <span
            class="px-2 py-0.5 rounded-full font-medium"
            :class="current.status === 'approved' ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-900'"
          >
            {{ t(`ai.summaries.status.${current.status}`) }}
          </span>
          <AiBadge v-if="current.ai_model" size="xs" />
        </p>
        <template v-if="editing">
          <label :for="`${uid}-edit`" class="sr-only">{{ t('ai.summaries.editLabel') }}</label>
          <textarea
            :id="`${uid}-edit`"
            v-model="editText"
            rows="6"
            class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
          ></textarea>
          <p class="text-xs text-gray-500">{{ t('ai.summaries.editNote') }}</p>
        </template>
        <p v-else class="text-sm text-gray-800 whitespace-pre-line">{{ current.text }}</p>
      </div>
      <p v-else class="text-sm text-gray-600">{{ t('ai.summaries.none') }}</p>

      <div class="flex flex-wrap justify-end gap-2">
        <template v-if="editing">
          <button type="button" class="min-h-11 px-4 rounded-lg border border-gray-300 text-sm font-medium text-gray-700 hover:bg-gray-50" @click="editing = false">
            {{ t('common.cancel') }}
          </button>
          <button
            type="button"
            class="min-h-11 px-4 rounded-lg bg-primary-600 text-white text-sm font-semibold hover:bg-primary-700 disabled:opacity-50"
            :disabled="busy !== null || !editText.trim()"
            data-action="save-summary"
            @click="saveEdit"
          >
            {{ t('common.save') }}
          </button>
        </template>
        <template v-else>
          <button
            v-if="current && !locked"
            type="button"
            class="min-h-11 px-4 rounded-lg border border-gray-300 text-sm font-medium text-gray-700 hover:bg-gray-50"
            data-action="edit-summary"
            @click="startEdit"
          >
            {{ t('ai.proposal.edit') }}
          </button>
          <button
            v-if="!locked"
            type="button"
            class="min-h-11 px-4 rounded-lg bg-violet-700 text-white text-sm font-semibold hover:bg-violet-800 disabled:opacity-50"
            :disabled="busy !== null || !aiAvailable"
            :title="!aiAvailable ? t('ai.unavailable') : ''"
            data-action="generate-summary"
            @click="generate"
          >
            {{ generateLabel }}
          </button>
          <button
            v-if="canApprove"
            type="button"
            class="min-h-11 px-4 rounded-lg bg-emerald-600 text-white text-sm font-semibold hover:bg-emerald-700 disabled:opacity-50"
            :disabled="busy !== null"
            data-action="approve-summary"
            @click="approve"
          >
            {{ t('ai.summaries.approve') }}
          </button>
        </template>
      </div>
      <p v-if="current?.status === 'draft' && !isItemCurator" class="text-xs text-gray-600">{{ t('ai.summaries.needsCurator') }}</p>
      <p v-if="locked" class="text-xs text-gray-600" data-testid="summary-locked">{{ t('ai.summaries.approvedLocked') }}</p>
    </AiPanel>
  </section>
</template>
