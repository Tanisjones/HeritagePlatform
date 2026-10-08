<script setup lang="ts">
/**
 * AiProposalCard — shows what "Sugerir con IA" proposes as current-vs-suggested
 * pairs, each with Aceptar / Editar / Descartar (the shared AiFieldProposal).
 * Nothing the contributor typed changes until they accept. Stateless: the
 * parent owns the proposal list. `accept` carries the edited text only when
 * the contributor edited the proposal first.
 */
import { useI18n } from 'vue-i18n';
import type { FieldProposal, ProposalField } from '@/utils/aiProposal';
import AiBadge from '@/components/ai/AiBadge.vue';
import AiFieldProposal from '@/components/ai/AiFieldProposal.vue';

const props = withDefaults(
  defineProps<{
    proposals: FieldProposal[];
    /** Renders a field's raw value for display (e.g. period slug → label). */
    format?: (field: ProposalField, value: string) => string;
    /** Offer "Regenerar" (the parent asks the AI again). */
    regenerable?: boolean;
    regenerating?: boolean;
  }>(),
  { regenerable: false, regenerating: false },
);

const emit = defineEmits<{
  accept: [field: ProposalField, value?: string];
  discard: [field: ProposalField];
  acceptAll: [];
  discardAll: [];
  regenerate: [];
}>();

const { t } = useI18n();
const show = (field: ProposalField, value: string) => (props.format ? props.format(field, value) : value);
// A vocabulary value (period) is accepted or not — free text can be edited.
const editable = (field: ProposalField) => field !== 'historical_period';

function onAccept(field: ProposalField, value?: string) {
  if (value === undefined) emit('accept', field);
  else emit('accept', field, value);
}
</script>

<template>
  <section
    v-if="proposals.length"
    class="rounded-xl border border-violet-300 bg-violet-50 p-4 space-y-3"
    :aria-label="t('contribution.quick.ai.title')"
  >
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h3 class="text-sm font-semibold text-violet-950 flex items-center gap-2">
        {{ t('contribution.quick.ai.title') }} <AiBadge size="xs" />
      </h3>
      <div class="flex flex-wrap gap-2">
        <button
          v-if="regenerable"
          type="button"
          class="min-h-11 px-3 text-sm font-medium text-violet-900 hover:bg-violet-100 rounded-lg disabled:opacity-50"
          :disabled="regenerating"
          data-action="regenerate"
          @click="emit('regenerate')"
        >
          {{ regenerating ? t('ai.proposal.regenerating') : t('ai.proposal.regenerate') }}
        </button>
        <template v-if="proposals.length > 1">
          <button type="button" class="min-h-11 px-3 text-sm font-medium text-violet-900 underline" @click="emit('discardAll')">
            {{ t('contribution.quick.ai.discardAll') }}
          </button>
          <button type="button" class="min-h-11 px-3 rounded-lg bg-violet-700 text-white text-sm font-semibold" @click="emit('acceptAll')">
            {{ t('contribution.quick.ai.acceptAll') }}
          </button>
        </template>
      </div>
    </div>

    <AiFieldProposal
      v-for="p in proposals"
      :key="p.field"
      :field="p.field"
      :label="t(`contribution.quick.ai.fields.${p.field}`)"
      :current="p.current"
      :suggested="p.suggested"
      :format="(v: string) => show(p.field, v)"
      :editable="editable(p.field)"
      :multiline="p.field === 'description'"
      @accept="(v?: string) => onAccept(p.field, v)"
      @discard="emit('discard', p.field)"
    />
  </section>
</template>
