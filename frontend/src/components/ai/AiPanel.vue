<script setup lang="ts">
/**
 * AiPanel — the frame every AI assistant result sits in: a titled, violet
 * box with the "Asistido por IA" badge, a polite live region for progress,
 * the typed error (from useAiError), and optional Regenerar / close actions.
 * The content (proposals, transcripts…) goes in the default slot.
 */
import { useI18n } from 'vue-i18n'
import AiBadge from './AiBadge.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'

const props = withDefaults(
  defineProps<{
    title: string
    loading?: boolean
    /** Announced (aria-live) and shown next to the spinner. */
    loadingText?: string
    error?: string | null
    /** Neutral note (e.g. "nothing to propose"), announced politely. */
    note?: string | null
    regenerable?: boolean
    closable?: boolean
  }>(),
  { loading: false, loadingText: '', error: null, note: null, regenerable: false, closable: false },
)
const emit = defineEmits<{ regenerate: []; close: [] }>()
const { t } = useI18n()
</script>

<template>
  <section class="rounded-xl border border-violet-300 bg-violet-50/60 p-4 space-y-3" :aria-label="props.title" :aria-busy="props.loading || undefined">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h3 class="text-sm font-semibold text-violet-950 flex items-center gap-2">
        {{ props.title }}
        <AiBadge size="xs" />
      </h3>
      <div class="flex flex-wrap items-center gap-2">
        <slot name="actions" />
        <button
          v-if="props.regenerable"
          type="button"
          class="min-h-11 px-3 rounded-lg text-sm font-medium text-violet-900 hover:bg-violet-100 disabled:opacity-50"
          :disabled="props.loading"
          data-action="panel-regenerate"
          @click="emit('regenerate')"
        >
          {{ t('ai.proposal.regenerate') }}
        </button>
        <button
          v-if="props.closable"
          type="button"
          class="min-h-11 min-w-11 px-3 rounded-lg text-sm font-medium text-gray-600 hover:bg-gray-100"
          :aria-label="t('ai.panel.close')"
          @click="emit('close')"
        >
          ✕
        </button>
      </div>
    </div>

    <div aria-live="polite" role="status" class="text-sm">
      <p v-if="props.loading" class="flex items-center gap-2 text-violet-900">
        <BaseSpinner class="h-4 w-4" /> {{ props.loadingText || t('ai.generating') }}
      </p>
      <p v-else-if="props.note" class="text-gray-700">{{ props.note }}</p>
    </div>
    <p v-if="props.error" class="text-sm text-red-700 bg-red-50 border border-red-200 px-3 py-2 rounded-lg" role="alert">
      {{ props.error }}
    </p>

    <slot />
  </section>
</template>
