<script setup lang="ts">
/**
 * AiFieldProposal — one AI proposal shown NEXT TO the current value, with
 * Aceptar / Editar / Descartar (and Regenerar when the parent listens).
 * Nothing the user wrote changes until they accept: "Editar" only edits the
 * proposal itself, and accepting an edited proposal emits the edited text.
 *
 *   <AiFieldProposal :label="…" :current="form.title" :suggested="ai.title"
 *     @accept="(v) => (form.title = v)" @discard="…" />
 */
import { computed, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'

const props = withDefaults(
  defineProps<{
    label: string
    current: string
    suggested: string
    /** Display formatter (e.g. a vocabulary slug → its label). */
    format?: (value: string) => string
    /** Allow "Editar" (off for vocabulary values such as a period slug). */
    editable?: boolean
    /** Show "Regenerar" (the parent re-asks the AI). */
    regenerable?: boolean
    regenerating?: boolean
    /** Multi-line editor for long text. */
    multiline?: boolean
    /** Stable hook for tests / parents (`data-field`). */
    field?: string
  }>(),
  { editable: true, regenerable: false, regenerating: false, multiline: true },
)

const emit = defineEmits<{
  /** `value` is set only when the user edited the proposal before accepting. */
  accept: [value?: string]
  discard: []
  regenerate: []
}>()

const { t } = useI18n()
const uid = useId()
const editing = ref(false)
const draft = ref(props.suggested)
watch(
  () => props.suggested,
  (v) => {
    draft.value = v
    editing.value = false
  },
)

const show = (v: string) => (props.format ? props.format(v) : v)
const edited = computed(() => editing.value && draft.value !== props.suggested)

function accept() {
  if (edited.value) emit('accept', draft.value)
  else emit('accept')
}
</script>

<template>
  <article class="rounded-lg bg-white border border-violet-200 p-3" :data-field="field">
    <h4 class="text-xs font-semibold uppercase tracking-wide text-violet-800">{{ label }}</h4>
    <dl class="mt-2 grid gap-2 sm:grid-cols-2 text-sm">
      <div class="rounded-md bg-gray-50 border border-gray-200 p-2">
        <dt class="text-xs font-medium text-gray-500">{{ t('ai.proposal.current') }}</dt>
        <dd
          class="mt-0.5 text-gray-700 whitespace-pre-line line-through decoration-gray-400/60"
          :class="{ 'no-underline italic text-gray-500': !current }"
        >
          {{ current ? show(current) : t('ai.proposal.empty') }}
        </dd>
      </div>
      <div class="rounded-md bg-emerald-50 border border-emerald-200 p-2">
        <dt class="text-xs font-medium text-emerald-800">
          <label v-if="editing" :for="`${uid}-edit`">{{ t('ai.proposal.suggested') }}</label>
          <template v-else>{{ t('ai.proposal.suggested') }}</template>
        </dt>
        <dd class="mt-0.5 text-gray-900">
          <template v-if="editing">
            <textarea
              v-if="multiline"
              :id="`${uid}-edit`"
              v-model="draft"
              rows="4"
              class="w-full px-2 py-1.5 border border-emerald-300 rounded-md bg-white text-sm"
            ></textarea>
            <input
              v-else
              :id="`${uid}-edit`"
              v-model="draft"
              type="text"
              class="w-full min-h-11 px-2 border border-emerald-300 rounded-md bg-white text-sm"
            />
          </template>
          <span v-else class="whitespace-pre-line">{{ show(suggested) }}</span>
        </dd>
      </div>
    </dl>
    <div class="mt-2 flex flex-wrap justify-end gap-2">
      <button
        v-if="regenerable"
        type="button"
        class="min-h-11 px-3 rounded-lg text-sm font-medium text-violet-800 hover:bg-violet-50 disabled:opacity-50"
        :disabled="regenerating"
        :data-action="field ? `regenerate-${field}` : 'regenerate'"
        @click="emit('regenerate')"
      >
        {{ regenerating ? t('ai.proposal.regenerating') : t('ai.proposal.regenerate') }}
      </button>
      <button
        v-if="editable && !editing"
        type="button"
        class="min-h-11 px-3 rounded-lg text-sm font-medium text-gray-700 hover:bg-gray-50"
        :data-action="field ? `edit-${field}` : 'edit'"
        @click="editing = true"
      >
        {{ t('ai.proposal.edit') }}
      </button>
      <button
        type="button"
        class="min-h-11 px-4 rounded-lg border border-gray-300 text-sm font-medium text-gray-700 hover:bg-gray-50"
        :data-action="field ? `discard-${field}` : 'discard'"
        @click="emit('discard')"
      >
        {{ t('ai.proposal.discard') }}
      </button>
      <button
        type="button"
        class="min-h-11 px-4 rounded-lg bg-emerald-600 text-white text-sm font-semibold hover:bg-emerald-700"
        :data-action="field ? `accept-${field}` : 'accept'"
        @click="accept"
      >
        {{ edited ? t('ai.proposal.acceptEdited') : t('ai.proposal.accept') }}
      </button>
    </div>
  </article>
</template>
