<script setup lang="ts">
/**
 * Step 3 "¿Qué es?" — title, description, type and category; everything else
 * (historical period, external registry, tags, a category suggestion) folds
 * under "Más detalles". "Sugerir con IA" never overwrites: it produces a
 * proposal the contributor accepts or discards field by field.
 *
 * V3 Fase 2: "Rellenar con IA a partir de la foto" (when the draft has a
 * photo) asks the parent to upload the photos NOW — the same media objects
 * keep their server ids, so the send pipeline / outbox never uploads them
 * twice — and proposes title, description, period and tags from them.
 * Accepting any AI proposal marks the contribution `ai_assisted`. The parent
 * owns the upload (it blocks navigation while it runs, never uploads a photo
 * twice and deletes early uploads the draft later drops); the contributor is
 * told before using it that the photo is uploaded and sent to an external AI.
 *
 * Every AI call here skips the anonymous retry: a 401 is reported to the
 * parent (`session-expired`), which offers to park the draft in the outbox
 * before signing in again — an axios redirect to /login would lose it.
 */
import { computed, onBeforeUnmount, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { aiService } from '@/services/api';
import { photoAssistService } from '@/services/aiAssistants';
import { useAiError } from '@/composables/useAiError';
import {
  MAX_TAGS,
  acceptProposal,
  buildProposals,
  withEditedValue,
  withoutProposal,
  type FieldProposal,
  type ProposalField,
} from '@/utils/aiProposal';
import type { HeritageCategory, HeritageType } from '@/types/heritage';
import type { CapturedMedia, QuickContributionFields } from '@/types/contribution';
import AiActionButton from '@/components/common/AiActionButton.vue';
import AiProposalCard from './AiProposalCard.vue';

const props = defineProps<{
  fields: QuickContributionFields;
  types: HeritageType[];
  categories: HeritageCategory[];
  aiAvailable: boolean;
  /** Field ids with a validation error (after a "Siguiente" attempt). */
  invalid?: string[];
  /** The draft's captured media (enables "Rellenar con IA a partir de la foto"). */
  media?: CapturedMedia[];
  /** Uploads the draft's photos that have no server id yet; resolves their ids (≤4). */
  prepareImages?: () => Promise<string[]>;
  /** City the contribution is filed under (AI grounding). */
  citySlug?: string | null;
  /** The parent is uploading the draft's photos for the AI right now. */
  uploadingImages?: boolean;
}>();
const emit = defineEmits<{ 'session-expired': [] }>();

const { t, locale } = useI18n();
const { applyAIError } = useAiError();

const HISTORICAL_PERIODS = ['pre-columbian', 'colonial', 'republican', 'contemporary', 'unknown'] as const;
const periodLabel = (value: string) => t(`periods.${value.replace(/-/g, '_')}`);

const showDetails = ref(false);
const tagInput = ref('');

// --- AI proposals (one list per button, so each sits next to its fields) ---
const textProposals = ref<FieldProposal[]>([]);
const detailProposals = ref<FieldProposal[]>([]);
const textLoading = ref(false);
const detailLoading = ref(false);
const textError = ref('');
const detailError = ref('');
const textNote = ref('');
const detailNote = ref('');

// In-flight AI requests, aborted when the step unmounts.
const controllers = new Set<AbortController>();
function track(): AbortController {
  const c = new AbortController();
  controllers.add(c);
  return c;
}
onBeforeUnmount(() => {
  for (const c of controllers) c.abort();
  controllers.clear();
});

const isAborted = (err: unknown) => {
  const e = err as { name?: string; code?: string } | null;
  return e?.name === 'AbortError' || e?.name === 'CanceledError' || e?.code === 'ERR_CANCELED';
};
const isUnauthorized = (err: unknown) => (err as { response?: { status?: number } } | null)?.response?.status === 401;

/** Map an AI failure; a 401 goes to the parent (it keeps the draft). */
function handleAiError(err: unknown, target: { value: string }) {
  if (isAborted(err)) return;
  if (isUnauthorized(err)) {
    target.value = t('contribution.quick.ai.sessionExpired');
    emit('session-expired');
    return;
  }
  applyAIError(err, target);
}

async function suggestText() {
  if (textLoading.value) return;
  textError.value = '';
  textNote.value = '';
  textLoading.value = true;
  const controller = track();
  try {
    const res = await aiService.contributionDraft(
      {
        language: String(locale.value || 'es'),
        title: props.fields.title,
        description: props.fields.description,
      },
      { skipAnonymousRetry: true, signal: controller.signal },
    );
    textProposals.value = buildProposals(props.fields, { title: res.title, description: res.description });
    textNote.value = textProposals.value.length
      ? t('contribution.quick.ai.announce', textProposals.value.length)
      : t('contribution.quick.ai.nothing');
  } catch (err) {
    handleAiError(err, textError);
  } finally {
    controllers.delete(controller);
    textLoading.value = false;
  }
}

async function suggestDetails() {
  if (detailLoading.value) return;
  detailError.value = '';
  detailNote.value = '';
  detailLoading.value = true;
  const controller = track();
  try {
    const res = await aiService.contributionMetadata(
      {
        language: String(locale.value || 'es'),
        title: props.fields.title,
        description: props.fields.description,
        address: props.fields.address,
      },
      { skipAnonymousRetry: true, signal: controller.signal },
    );
    detailProposals.value = buildProposals(
      props.fields,
      {
        historical_period: res.historical_period,
        external_registry_url: res.external_registry_url,
        keywords: res.keywords,
      },
      HISTORICAL_PERIODS,
    );
    detailNote.value = detailProposals.value.length
      ? t('contribution.quick.ai.announce', detailProposals.value.length)
      : t('contribution.quick.ai.nothing');
  } catch (err) {
    handleAiError(err, detailError);
  } finally {
    controllers.delete(controller);
    detailLoading.value = false;
  }
}

// --- AI from the photo (V3 Fase 2) ---
const photoProposals = ref<FieldProposal[]>([]);
const photoLoading = ref(false);
const photoPhase = ref<'upload' | 'ai'>('upload');
const photoError = ref('');
const photoNote = ref('');
const imageCount = computed(() => (props.media ?? []).filter((m) => m.kind === 'image').length);
const canUsePhoto = computed(() => imageCount.value > 0 && !!props.prepareImages);

async function suggestFromPhoto() {
  if (photoLoading.value || props.uploadingImages || !props.prepareImages) return;
  photoError.value = '';
  photoNote.value = '';
  photoLoading.value = true;
  photoPhase.value = 'upload';
  const controller = track();
  try {
    let ids: string[];
    try {
      ids = await props.prepareImages();
    } catch (err) {
      if (isUnauthorized(err)) return void handleAiError(err, photoError);
      photoError.value = t('contribution.quick.ai.photo.uploadFailed');
      return;
    }
    if (controller.signal.aborted) return;
    if (!ids.length) {
      photoError.value = t('contribution.quick.ai.photo.uploadFailed');
      return;
    }
    photoPhase.value = 'ai';
    const res = await photoAssistService.propose(
      {
        media: ids,
        // What the contributor already wrote is context, never overwritten.
        notes: [props.fields.title, props.fields.description].filter((x) => x && x.trim()).join('\n'),
        language: String(locale.value || 'es'),
      },
      props.citySlug ?? null,
      controller.signal,
    );
    photoProposals.value = buildProposals(
      props.fields,
      {
        title: res.title,
        description: res.description,
        historical_period: res.historical_period,
        keywords: res.keywords,
      },
      HISTORICAL_PERIODS,
    );
    photoNote.value = photoProposals.value.length
      ? t('contribution.quick.ai.announce', photoProposals.value.length)
      : t('contribution.quick.ai.nothing');
  } catch (err) {
    handleAiError(err, photoError);
  } finally {
    controllers.delete(controller);
    photoLoading.value = false;
  }
}

type Which = 'text' | 'detail' | 'photo';
const listFor = (which: Which) =>
  which === 'text' ? textProposals : which === 'detail' ? detailProposals : photoProposals;

/** Accepting any AI-written value is provenance: the item is AI-assisted. */
function apply(p: FieldProposal) {
  acceptProposal(props.fields, p);
  props.fields.ai_assisted = true;
}

function accept(which: Which, field: ProposalField, value?: string) {
  const list = listFor(which);
  const p = list.value.find((x) => x.field === field);
  if (p) apply(value === undefined ? p : withEditedValue(p, value));
  list.value = withoutProposal(list.value, field);
}
function discard(which: Which, field: ProposalField) {
  const list = listFor(which);
  list.value = withoutProposal(list.value, field);
}
function acceptAll(which: Which) {
  const list = listFor(which);
  for (const p of list.value) apply(p);
  list.value = [];
}

const formatProposal = (field: ProposalField, value: string) =>
  field === 'historical_period' ? periodLabel(value) : value;

// --- tags ---
function addTag(raw?: string) {
  const name = String(raw ?? tagInput.value).replace(/,/g, ' ').trim().replace(/\s+/g, ' ');
  if (!name || props.fields.tags.length >= MAX_TAGS) return;
  if (!props.fields.tags.some((x) => x.toLowerCase() === name.toLowerCase())) props.fields.tags.push(name.slice(0, 50));
  tagInput.value = '';
}
const removeTag = (i: number) => props.fields.tags.splice(i, 1);

const isInvalid = (id: string) => !!props.invalid?.includes(id);
const inputClass = (id: string) => [
  'w-full min-h-11 px-3 border rounded-lg bg-white focus:ring-primary-500 focus:border-primary-500',
  isInvalid(id) ? 'border-red-500' : 'border-gray-300',
];
</script>

<template>
  <div class="space-y-5">
    <div v-if="canUsePhoto" class="space-y-1" data-test="photo-ai">
      <!-- Said BEFORE the click: the photo leaves the device for an external AI. -->
      <p class="text-xs text-gray-700 text-right" data-test="photo-ai-notice">{{ t('contribution.quick.ai.photo.notice') }}</p>
      <AiActionButton
        :label="t('contribution.quick.ai.photo.button')"
        :loading-label="uploadingImages || photoPhase === 'upload' ? t('contribution.quick.ai.photo.uploading') : t('contribution.quick.what.suggesting')"
        :loading="photoLoading || !!uploadingImages"
        :available="aiAvailable"
        :error="photoError"
        @click="suggestFromPhoto"
      />
      <p class="text-xs text-gray-500 text-right">{{ t('contribution.quick.ai.photo.hint') }}</p>
      <p class="sr-only" aria-live="polite">{{ photoNote }}</p>
      <p v-if="photoNote && !photoProposals.length" class="text-sm text-gray-600 text-right">{{ photoNote }}</p>
    </div>

    <AiProposalCard
      :proposals="photoProposals"
      :format="formatProposal"
      regenerable
      :regenerating="photoLoading || !!uploadingImages"
      @accept="(f, v) => accept('photo', f, v)"
      @discard="discard('photo', $event)"
      @accept-all="acceptAll('photo')"
      @discard-all="photoProposals = []"
      @regenerate="suggestFromPhoto"
    />

    <div class="space-y-1">
      <AiActionButton
        :label="t('contribution.quick.what.suggestText')"
        :loading-label="t('contribution.quick.what.suggesting')"
        :loading="textLoading"
        :available="aiAvailable"
        :error="textError"
        @click="suggestText"
      />
      <p class="text-xs text-gray-500 text-right">{{ t('contribution.quick.what.suggestHint') }}</p>
      <p class="sr-only" aria-live="polite">{{ textNote }}</p>
      <p v-if="textNote && !textProposals.length" class="text-sm text-gray-600 text-right">{{ textNote }}</p>
    </div>

    <AiProposalCard
      :proposals="textProposals"
      regenerable
      :regenerating="textLoading"
      @regenerate="suggestText"
      @accept="(f, v) => accept('text', f, v)"
      @discard="discard('text', $event)"
      @accept-all="acceptAll('text')"
      @discard-all="textProposals = []"
    />

    <div>
      <label for="qc-title" class="block text-sm font-medium text-gray-800 mb-1">
        {{ t('contribution.quick.what.title') }} <span class="text-red-600" aria-hidden="true">*</span>
      </label>
      <input
        id="qc-title"
        v-model="fields.title"
        type="text"
        maxlength="300"
        required
        :aria-invalid="isInvalid('title') || undefined"
        :class="inputClass('title')"
        :placeholder="t('contribution.quick.what.titlePlaceholder')"
      />
    </div>

    <div>
      <label for="qc-description" class="block text-sm font-medium text-gray-800 mb-1">
        {{ t('contribution.quick.what.description') }} <span class="text-red-600" aria-hidden="true">*</span>
      </label>
      <textarea
        id="qc-description"
        v-model="fields.description"
        rows="5"
        required
        :aria-invalid="isInvalid('description') || undefined"
        :class="[...inputClass('description'), 'py-2']"
        :placeholder="t('contribution.quick.what.descriptionPlaceholder')"
      ></textarea>
    </div>

    <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
      <div>
        <label for="qc-type" class="block text-sm font-medium text-gray-800 mb-1">
          {{ t('contribution.quick.what.type') }} <span class="text-red-600" aria-hidden="true">*</span>
        </label>
        <select id="qc-type" v-model="fields.heritage_type" required :aria-invalid="isInvalid('heritage_type') || undefined" :class="inputClass('heritage_type')">
          <option :value="null" disabled>{{ t('contribution.quick.what.selectType') }}</option>
          <option v-for="ty in types" :key="ty.id" :value="ty.id">{{ ty.name }}</option>
        </select>
      </div>
      <div>
        <label for="qc-category" class="block text-sm font-medium text-gray-800 mb-1">
          {{ t('contribution.quick.what.category') }} <span class="text-red-600" aria-hidden="true">*</span>
        </label>
        <select id="qc-category" v-model="fields.heritage_category" required :aria-invalid="isInvalid('heritage_category') || undefined" :class="inputClass('heritage_category')">
          <option :value="null" disabled>{{ t('contribution.quick.what.selectCategory') }}</option>
          <option v-for="c in categories" :key="c.id" :value="c.id">{{ c.name }}</option>
        </select>
      </div>
    </div>

    <!-- Más detalles: everything optional, collapsed by default -->
    <div class="rounded-xl border border-gray-200">
      <button
        type="button"
        class="w-full min-h-12 px-4 flex items-center justify-between text-left font-medium text-gray-900"
        :aria-expanded="showDetails"
        aria-controls="qc-more-details"
        @click="showDetails = !showDetails"
      >
        {{ t('contribution.quick.what.moreDetails') }}
        <svg class="h-5 w-5 transition-transform" :class="{ 'rotate-180': showDetails }" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true">
          <path stroke-linecap="round" stroke-linejoin="round" d="M19 9l-7 7-7-7" />
        </svg>
      </button>
      <div v-show="showDetails" id="qc-more-details" class="px-4 pb-4 space-y-4">
        <AiActionButton
          :label="t('contribution.quick.what.suggestDetails')"
          :loading-label="t('contribution.quick.what.suggesting')"
          :loading="detailLoading"
          :available="aiAvailable"
          :error="detailError"
          @click="suggestDetails"
        />
        <p class="sr-only" aria-live="polite">{{ detailNote }}</p>
        <p v-if="detailNote && !detailProposals.length" class="text-sm text-gray-600 text-right">{{ detailNote }}</p>
        <AiProposalCard
          :proposals="detailProposals"
          :format="formatProposal"
          regenerable
          :regenerating="detailLoading"
          @regenerate="suggestDetails"
          @accept="(f, v) => accept('detail', f, v)"
          @discard="discard('detail', $event)"
          @accept-all="acceptAll('detail')"
          @discard-all="detailProposals = []"
        />

        <div>
          <label for="qc-period" class="block text-sm font-medium text-gray-800 mb-1">{{ t('contribution.step4.fields.historicalPeriod') }}</label>
          <select id="qc-period" v-model="fields.historical_period" :class="inputClass('historical_period')">
            <option value="">{{ t('contribution.step4.fields.selectPeriod') }}</option>
            <option v-for="p in HISTORICAL_PERIODS" :key="p" :value="p">{{ periodLabel(p) }}</option>
          </select>
        </div>

        <div>
          <label for="qc-url" class="block text-sm font-medium text-gray-800 mb-1">{{ t('contribution.step4.fields.externalUrl') }}</label>
          <input id="qc-url" v-model="fields.external_registry_url" type="url" inputmode="url" :class="inputClass('external_registry_url')" :placeholder="t('contribution.step4.fields.urlPlaceholder')" />
        </div>

        <div>
          <label for="qc-tag" class="block text-sm font-medium text-gray-800 mb-1">
            {{ t('contribution.step4.fields.tags') }}
            <span class="text-xs font-normal text-gray-500">({{ fields.tags.length }}/{{ MAX_TAGS }})</span>
          </label>
          <div class="flex gap-2">
            <input
              id="qc-tag"
              v-model="tagInput"
              type="text"
              maxlength="50"
              :class="inputClass('tags')"
              :placeholder="t('contribution.step4.fields.tagsPlaceholder')"
              :disabled="fields.tags.length >= MAX_TAGS"
              aria-describedby="qc-tag-hint"
              @keydown.enter.prevent="addTag()"
            />
            <button
              type="button"
              class="min-h-11 px-4 rounded-lg border border-gray-300 text-gray-800 hover:bg-gray-50 disabled:opacity-50"
              :disabled="!tagInput.trim() || fields.tags.length >= MAX_TAGS"
              @click="addTag()"
            >
              {{ t('contribution.step4.fields.addTag') }}
            </button>
          </div>
          <p id="qc-tag-hint" class="text-xs text-gray-500 mt-1">{{ t('contribution.step4.fields.tagsHint') }}</p>
          <ul v-if="fields.tags.length" class="flex flex-wrap gap-2 mt-2">
            <li v-for="(tag, i) in fields.tags" :key="tag" class="inline-flex items-center gap-1 pl-3 rounded-full bg-primary-100 text-primary-900 text-sm">
              {{ tag }}
              <button type="button" class="h-11 w-11 flex items-center justify-center font-bold" :aria-label="`${t('contribution.step4.fields.removeTag')}: ${tag}`" @click="removeTag(i)">
                <span aria-hidden="true">×</span>
              </button>
            </li>
          </ul>
        </div>

        <div>
          <label for="qc-suggest-category" class="block text-sm font-medium text-gray-800 mb-1">{{ t('contribution.quick.what.suggestCategory') }}</label>
          <input
            id="qc-suggest-category"
            v-model="fields.suggested_category"
            type="text"
            maxlength="200"
            :class="inputClass('suggested_category')"
            :placeholder="t('contribution.quick.what.suggestCategoryPlaceholder')"
            aria-describedby="qc-suggest-category-hint"
          />
          <p id="qc-suggest-category-hint" class="text-xs text-gray-500 mt-1">{{ t('contribution.step2.suggestCategory.hint') }}</p>
        </div>
      </div>
    </div>
  </div>
</template>
