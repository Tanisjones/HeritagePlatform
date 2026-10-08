<script setup lang="ts">
/**
 * AiProposalCard — shows what "Sugerir con IA" proposes as current-vs-suggested
 * pairs, each with Aceptar / Descartar. Nothing the contributor typed changes
 * until they accept. Stateless: the parent owns the proposal list.
 */
import { useI18n } from 'vue-i18n';
import type { FieldProposal, ProposalField } from '@/utils/aiProposal';

const props = defineProps<{
  proposals: FieldProposal[];
  /** Renders a field's raw value for display (e.g. period slug → label). */
  format?: (field: ProposalField, value: string) => string;
}>();

const emit = defineEmits<{
  accept: [field: ProposalField];
  discard: [field: ProposalField];
  acceptAll: [];
  discardAll: [];
}>();

const { t } = useI18n();
const show = (field: ProposalField, value: string) => (props.format ? props.format(field, value) : value);
</script>

<template>
  <section
    v-if="proposals.length"
    class="rounded-xl border border-violet-300 bg-violet-50 p-4 space-y-3"
    :aria-label="t('contribution.quick.ai.title')"
  >
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h3 class="text-sm font-semibold text-violet-950">{{ t('contribution.quick.ai.title') }}</h3>
      <div v-if="proposals.length > 1" class="flex gap-2">
        <button type="button" class="min-h-11 px-3 text-sm font-medium text-violet-900 underline" @click="emit('discardAll')">
          {{ t('contribution.quick.ai.discardAll') }}
        </button>
        <button type="button" class="min-h-11 px-3 rounded-lg bg-violet-700 text-white text-sm font-semibold" @click="emit('acceptAll')">
          {{ t('contribution.quick.ai.acceptAll') }}
        </button>
      </div>
    </div>

    <article
      v-for="p in proposals"
      :key="p.field"
      class="rounded-lg bg-white border border-violet-200 p-3"
      :data-field="p.field"
    >
      <h4 class="text-xs font-semibold uppercase tracking-wide text-violet-800">
        {{ t(`contribution.quick.ai.fields.${p.field}`) }}
      </h4>
      <dl class="mt-2 grid gap-2 sm:grid-cols-2 text-sm">
        <div class="rounded-md bg-gray-50 border border-gray-200 p-2">
          <dt class="text-xs font-medium text-gray-500">{{ t('contribution.quick.ai.current') }}</dt>
          <dd class="mt-0.5 text-gray-700 whitespace-pre-line line-through decoration-gray-400/60" :class="{ 'no-underline italic text-gray-400': !p.current }">
            {{ p.current ? show(p.field, p.current) : t('contribution.quick.ai.empty') }}
          </dd>
        </div>
        <div class="rounded-md bg-emerald-50 border border-emerald-200 p-2">
          <dt class="text-xs font-medium text-emerald-800">{{ t('contribution.quick.ai.suggested') }}</dt>
          <dd class="mt-0.5 text-gray-900 whitespace-pre-line">{{ show(p.field, p.suggested) }}</dd>
        </div>
      </dl>
      <div class="mt-2 flex justify-end gap-2">
        <button
          type="button"
          class="min-h-11 px-4 rounded-lg border border-gray-300 text-sm font-medium text-gray-700 hover:bg-gray-50"
          :data-action="`discard-${p.field}`"
          @click="emit('discard', p.field)"
        >
          {{ t('contribution.quick.ai.discard') }}
        </button>
        <button
          type="button"
          class="min-h-11 px-4 rounded-lg bg-emerald-600 text-white text-sm font-semibold hover:bg-emerald-700"
          :data-action="`accept-${p.field}`"
          @click="emit('accept', p.field)"
        >
          {{ t('contribution.quick.ai.accept') }}
        </button>
      </div>
    </article>
  </section>
</template>
