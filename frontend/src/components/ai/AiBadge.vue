<script setup lang="ts">
/**
 * AiBadge — the one provenance mark for AI-written content ("Asistido por
 * IA"): lesson plans the unit designer drafted, AI-generated questions,
 * AI-drafted summaries. Plain text (not colour alone) so it reads the same
 * for screen readers and in print.
 */
import { useI18n } from 'vue-i18n'

const props = withDefaults(
  defineProps<{
    /** Override the label, e.g. "Generada por IA" for a question. */
    label?: string
    size?: 'xs' | 'sm'
  }>(),
  { size: 'sm' },
)
const { t } = useI18n()
</script>

<template>
  <span
    class="inline-flex items-center gap-1 rounded-full border border-violet-200 bg-violet-50 font-medium text-violet-800 whitespace-nowrap"
    :class="props.size === 'xs' ? 'px-1.5 py-0 text-[11px]' : 'px-2 py-0.5 text-xs'"
    data-testid="ai-badge"
  >
    <svg class="h-3 w-3" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
      <path d="M10 1l1.8 5.2L17 8l-5.2 1.8L10 15l-1.8-5.2L3 8l5.2-1.8L10 1zm6 11l.9 2.1L19 15l-2.1.9L16 18l-.9-2.1L13 15l2.1-.9L16 12z" />
    </svg>
    {{ props.label || t('ai.badge') }}
  </span>
</template>
