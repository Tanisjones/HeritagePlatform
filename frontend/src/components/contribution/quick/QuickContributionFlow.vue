<script setup lang="ts">
import { imagesMissingAlt } from '@/utils/altText';
import { scrollBehaviorPreference } from '@/utils/a11y'
/**
 * QuickContributionFlow — the default, phone-first way to contribute (Fase 1):
 *
 *   1 Captura   photos (camera / gallery), voice recording, video, or text only
 *   2 ¿Dónde?   GPS-filled point + draggable pin, parish pre-selected
 *   3 ¿Qué es?  title, description, type, category (+ "Más detalles"; AI proposals)
 *   4 Revisar   summary → send
 *
 * The IEEE-LOM educational layer is NOT asked here: the API derives its
 * defaults (resource type from the attached media) on create; curators and
 * teachers refine it later. The full wizard ("modo completo") still has it.
 *
 * Sending goes through the shared pipeline (contributionSender): upload every
 * file, then POST with all media ids. When offline — or the network drops
 * mid-way — the whole draft (blobs included) goes to the IndexedDB outbox and
 * is replayed automatically; an expired session parks it until sign-in.
 *
 * V3 Fase 2 early uploads ("Rellenar con IA a partir de la foto"): the flow
 * owns them — navigation and "Enviar" wait while they run, a photo is never
 * uploaded twice (in-flight dedupe + ids synced back from every send
 * snapshot), and a file the draft drops (photo removed, draft reset or
 * abandoned) is deleted from the server. A 401 from an AI call offers to park
 * the in-memory draft in the outbox (needs_auth) before signing in again.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, toRaw, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useRoute, useRouter } from 'vue-router';
import { useOnline } from '@vueuse/core';
import api, { ALL_CITIES } from '@/services/api';
import { useAIAvailability } from '@/services/aiAvailability';
import { mediaService } from '@/services/aiAssistants';
import { useCityStore } from '@/stores/city';
import { useAuthStore } from '@/stores/auth';
import { postContribution, useOutboxStore } from '@/stores/outbox';
import { useFileUpload } from '@/composables/useFileUpload';
import {
  UnsentUploads,
  newClientUuid,
  sendContributionEntry,
  syncMediaIds,
  uploadDraftImages,
  type SendProgress,
} from '@/services/contributionSender';
import { newOutboxId } from '@/services/contributionOutbox';
import {
  QUICK_STEPS,
  firstInvalidStep,
  validateStep,
  type QuickDraftState,
  type QuickStep,
} from '@/utils/quickContributionValidation';
import type { HeritageCategory, HeritageType, Parish } from '@/types/heritage';
import type { CapturedMedia, OutboxEntry, QuickContributionFields, WhereState } from '@/types/contribution';
import CaptureStep from './CaptureStep.vue';
import WhereStep from './WhereStep.vue';
import WhatStep from './WhatStep.vue';
import ReviewStep from './ReviewStep.vue';
import BaseSpinner from '@/components/common/BaseSpinner.vue';

const { t } = useI18n();
const route = useRoute();
const router = useRouter();
const cityStore = useCityStore();
const outbox = useOutboxStore();
const auth = useAuthStore();
const uploader = useFileUpload();
const { isAvailable: aiAvailable, refresh: refreshAI } = useAIAvailability();

// --- draft state -------------------------------------------------------------
const cityCenter = (): [number, number] => {
  const c = cityStore.activeCity?.center?.coordinates;
  return Array.isArray(c) ? [c[0], c[1]] : [-78.65, -1.67];
};

const emptyFields = (): QuickContributionFields => ({
  title: '',
  description: '',
  heritage_type: null,
  heritage_category: null,
  parish: null,
  address: '',
  location: { type: 'Point', coordinates: cityCenter() },
  historical_period: '',
  external_registry_url: '',
  tags: [],
  suggested_category: '',
  ai_assisted: false,
});
const emptyWhere = (): WhereState => ({
  status: 'idle',
  accuracy: null,
  autoTried: false,
  parishTouched: false,
  parishGuessed: false,
});

const fields = reactive<QuickContributionFields>(emptyFields());
const where = reactive<WhereState>(emptyWhere());
const media = ref<CapturedMedia[]>([]);
const textOnly = ref(false);
const recording = ref(false);
const processing = ref(false);

// The city catalog can resolve after mount: re-seed the default point until
// the GPS fix (or the user) moves it.
watch(
  () => cityStore.activeCity?.slug,
  () => {
    if (where.status === 'idle') {
      fields.location = { type: 'Point', coordinates: cityCenter() };
    }
  },
);

// --- lookups -----------------------------------------------------------------
const parishes = ref<Parish[]>([]);
const types = ref<HeritageType[]>([]);
const categories = ref<HeritageCategory[]>([]);
const lookupsLoaded = ref(false);

onMounted(async () => {
  void refreshAI();
  outbox.init();
  const unwrap = <T,>(res: PromiseSettledResult<{ data: unknown }>): T[] => {
    if (res.status !== 'fulfilled') return [];
    const data = res.value.data as { results?: T[] } | T[];
    return (Array.isArray(data) ? data : data?.results) ?? [];
  };
  // allSettled: offline, whatever the SW has cached still renders.
  const [p, ty, c] = await Promise.allSettled([api.get('/parishes/'), api.get('/types/'), api.get('/categories/all/')]);
  parishes.value = unwrap<Parish>(p);
  types.value = unwrap<HeritageType>(ty);
  categories.value = unwrap<HeritageCategory>(c);
  lookupsLoaded.value = true;
});

// --- steps -------------------------------------------------------------------
const step = ref<QuickStep>('capture');
const stepIndex = computed(() => QUICK_STEPS.indexOf(step.value));
const headingEl = ref<HTMLElement | null>(null);
const errorsEl = ref<HTMLElement | null>(null);
const shownErrors = ref<string[]>([]);

const draftState = computed<QuickDraftState>(() => ({
  mediaCount: media.value.length,
  textOnly: textOnly.value,
  recording: recording.value,
  processing: processing.value,
  imagesWithoutAlt: imagesMissingAlt(media.value).length,
  fields,
  parishesAvailable: parishes.value.length > 0,
}));

/** Map error keys back to field ids so inputs can show aria-invalid. */
const ERROR_FIELD: Record<string, string> = {
  'contribution.quick.errors.needTitle': 'title',
  'contribution.quick.errors.needDescription': 'description',
  'contribution.quick.errors.needType': 'heritage_type',
  'contribution.quick.errors.needCategory': 'heritage_category',
};
const invalidFields = computed(() => shownErrors.value.map((k) => ERROR_FIELD[k]).filter(Boolean) as string[]);

// Errors clear themselves as soon as the user fixes them.
watch(draftState, () => {
  if (shownErrors.value.length) shownErrors.value = validateStep(step.value, draftState.value);
}, { deep: true });

async function goTo(next: QuickStep) {
  shownErrors.value = [];
  submitError.value = '';
  step.value = next;
  await nextTick();
  // Move focus to the new step's heading so keyboard / screen-reader users
  // land on it instead of on a button that no longer exists.
  headingEl.value?.focus();
  window.scrollTo?.({ top: 0, behavior: scrollBehaviorPreference() });
}

async function showErrors(errors: string[]) {
  shownErrors.value = errors;
  await nextTick();
  errorsEl.value?.focus();
}

function next() {
  if (earlyUploading.value) return;
  const errors = validateStep(step.value, draftState.value);
  if (errors.length) return void showErrors(errors);
  const i = stepIndex.value;
  if (i < QUICK_STEPS.length - 1) void goTo(QUICK_STEPS[i + 1]!);
}

function back() {
  if (earlyUploading.value) return;
  const i = stepIndex.value;
  if (i > 0) void goTo(QUICK_STEPS[i - 1]!);
}

// --- submit ------------------------------------------------------------------
type Outcome = null | 'sent' | 'queued' | 'auth';
const outcome = ref<Outcome>(null);
const sending = ref(false);
const sendProgress = ref<SendProgress | null>(null);
const submitError = ref('');
const online = useOnline();

const progressText = computed(() => {
  const p = sendProgress.value;
  if (!p) return '';
  if (p.phase === 'post') return t('contribution.quick.review.posting');
  return t('contribution.quick.review.uploading', { index: p.index, total: p.total, percent: uploader.progress.value });
});

function contributionCity(): string | null {
  const slug = cityStore.activeCitySlug;
  return slug && slug !== ALL_CITIES ? slug : null;
}

// --- early uploads (V3 Fase 2) ------------------------------------------------
/** Uploaded for this draft, not attached to a contribution yet. */
const unsent = new UnsentUploads();
const earlyUploading = ref(false);
let earlyUpload: Promise<string[]> | null = null;
let unmounted = false;

/** Best effort: the uploader may delete their own unattached media. */
function deleteUploads(ids: string[]) {
  for (const id of ids) void mediaService.remove(id).catch(() => undefined);
}

/**
 * "Rellenar con IA a partir de la foto": upload the photos now (ids land on
 * the draft's own media objects, so the send / outbox skips them later). A
 * second call while one runs ("Regenerar") shares it instead of uploading again.
 */
function prepareImagesForAi(): Promise<string[]> {
  if (earlyUpload) return earlyUpload;
  earlyUploading.value = true;
  earlyUpload = uploadDraftImages(
    media.value,
    (file, kind, meta) => uploader.uploadFile(file, kind, meta),
    undefined,
    (m, id) => unsent.add(id, m.localId),
  ).finally(() => {
    earlyUploading.value = false;
    earlyUpload = null;
    // A photo dropped while its upload was in flight is an orphan already.
    deleteUploads(unmounted ? unsent.takeAll() : unsent.takeOrphans(media.value));
  });
  return earlyUpload;
}

// A capture removed from the draft takes its early upload with it.
watch(
  () => media.value.map((m) => m.localId).join('|'),
  () => deleteUploads(unsent.takeOrphans(media.value)),
);

/** Leaving the page discards the in-memory draft: its unsent uploads too. */
onBeforeUnmount(() => {
  unmounted = true;
  deleteUploads(unsent.takeAll());
});

const sentIds = (entry: OutboxEntry) => entry.media.map((m) => m.mediaId).filter((id): id is string => !!id);

// --- session lost during an AI call ------------------------------------------
const sessionLost = ref(false);
const parking = ref(false);
// The owner is captured while signed in: a 401 resets the auth store.
let lastOwnerId: number | string | null = auth.user?.id ?? null;
watch(
  () => auth.user?.id,
  (id) => {
    if (id !== undefined && id !== null) lastOwnerId = id;
  },
);

/** "Guardar en la bandeja y volver a entrar": the outbox sends it after sign-in. */
async function parkAndSignIn() {
  if (parking.value) return;
  parking.value = true;
  try {
    if (earlyUpload) await earlyUpload.catch(() => undefined);
    const entry = snapshotEntry();
    await queue(entry, 'needs_auth');
    unsent.release(sentIds(entry));
    await router.push(loginTarget.value);
  } catch (err) {
    console.error('Draft could not be stored before signing in:', err);
    submitError.value = t('contribution.quick.errors.generic');
  } finally {
    parking.value = false;
  }
}

// Idempotency key for this draft: the same one for every attempt (live send,
// retry after an error, outbox replay) until the user starts another one.
let draftClientUuid = newClientUuid();

/** A plain (non-reactive) snapshot — what gets sent, or stored in the outbox. */
function snapshotEntry(): OutboxEntry {
  const now = Date.now();
  const plainFields = JSON.parse(JSON.stringify(fields)) as QuickContributionFields;
  return {
    id: newOutboxId(),
    createdAt: now,
    updatedAt: now,
    // Captured before the send: a 401 resets the auth store mid-flight.
    ownerId: auth.user?.id ?? lastOwnerId,
    citySlug: contributionCity(),
    clientUuid: draftClientUuid,
    fields: plainFields as unknown as OutboxEntry['fields'],
    // Own copies (ids the send writes land here, then are synced back).
    media: media.value.map((m) => ({ ...toRaw(m) })),
    mediaIds: { images: [], audio: [], video: [], documents: [] },
    status: 'pending',
    attempts: 0,
  };
}

async function queue(entry: OutboxEntry, status: 'pending' | 'needs_auth') {
  await outbox.enqueue({
    fields: entry.fields,
    media: entry.media, // keeps any mediaId already uploaded before the failure
    citySlug: entry.citySlug,
    clientUuid: entry.clientUuid,
    ownerId: entry.ownerId,
    status,
    lastError: status === 'needs_auth' ? 'auth' : 'network',
  });
}

async function submit() {
  if (sending.value || earlyUploading.value) return;
  const errors = validateStep('review', draftState.value);
  if (errors.length) {
    const target = firstInvalidStep(draftState.value);
    if (target) await goTo(target);
    return void showErrors(validateStep(target ?? 'review', draftState.value));
  }

  submitError.value = '';
  sending.value = true;
  const entry = snapshotEntry();
  try {
    if (!online.value || (typeof navigator !== 'undefined' && navigator.onLine === false)) {
      await queue(entry, 'pending');
      unsent.release(sentIds(entry));
      return void finish('queued');
    }
    const result = await sendContributionEntry(entry, {
      upload: (file, kind, meta) => uploader.uploadFile(file, kind, meta),
      setAlt: (id, altText) => mediaService.update(id, { alt_text: altText }),
      post: postContribution,
      onProgress: (p) => (sendProgress.value = p),
    });
    // Whatever was uploaded during this attempt stays uploaded: a retry must
    // not send those files again, and dropping one later must delete it.
    for (const m of syncMediaIds(entry.media, media.value)) unsent.add(m.mediaId!, m.localId);
    if (result.ok) {
      unsent.release(sentIds(entry));
      deleteUploads(unsent.takeAll()); // sent without them
      return void finish('sent');
    }
    if (result.reason === 'network') {
      await queue(entry, 'pending');
      unsent.release(sentIds(entry));
      return void finish('queued');
    }
    if (result.reason === 'auth') {
      await queue(entry, 'needs_auth');
      unsent.release(sentIds(entry));
      return void finish('auth');
    }
    if (result.reason === 'needs_alt') {
      // An image lacks its alt text (or the API refused one): back to it.
      await goTo('capture');
      return void showErrors(['a11y.altText.missing']);
    }
    submitError.value = result.message
      ? t('contribution.quick.errors.submitFailed', { message: result.message })
      : t('contribution.quick.errors.generic');
  } catch (err) {
    // Only the outbox write itself can land here (e.g. storage quota).
    console.error('Contribution could not be sent or stored:', err);
    submitError.value = t('contribution.quick.errors.generic');
  } finally {
    sending.value = false;
    sendProgress.value = null;
  }
}

const successHeading = ref<HTMLElement | null>(null);
async function finish(result: Exclude<Outcome, null>) {
  outcome.value = result;
  await nextTick();
  successHeading.value?.focus();
  window.scrollTo?.({ top: 0, behavior: scrollBehaviorPreference() });
}

function reset() {
  deleteUploads(unsent.takeAll());
  sessionLost.value = false;
  draftClientUuid = newClientUuid();
  Object.assign(fields, emptyFields());
  Object.assign(where, emptyWhere());
  media.value = [];
  textOnly.value = false;
  outcome.value = null;
  submitError.value = '';
  void goTo('capture');
}

const loginTarget = computed(() => ({ path: '/login', query: { redirect: route?.fullPath || '/' } }));

defineExpose({
  step, goTo, next, back, submit, reset, fields, media, textOnly, outcome,
  earlyUploading, prepareImagesForAi, sessionLost, parkAndSignIn,
});
</script>

<template>
  <div class="bg-white rounded-2xl shadow-lg overflow-hidden">
    <!-- Outcome -->
    <div v-if="outcome" class="p-6 sm:p-10 text-center">
      <div
        class="mx-auto flex items-center justify-center h-16 w-16 rounded-full mb-5"
        :class="outcome === 'sent' ? 'bg-green-100 text-green-700' : 'bg-amber-100 text-amber-700'"
        aria-hidden="true"
      >
        <svg v-if="outcome === 'sent'" class="h-9 w-9" fill="none" stroke="currentColor" stroke-width="2.5" viewBox="0 0 24 24" aria-hidden="true">
          <path stroke-linecap="round" stroke-linejoin="round" d="M5 13l4 4L19 7" />
        </svg>
        <svg v-else class="h-9 w-9" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true">
          <path stroke-linecap="round" stroke-linejoin="round" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
        </svg>
      </div>
      <h2 ref="successHeading" tabindex="-1" class="text-2xl font-bold text-gray-900 mb-3 focus:outline-none">
        {{
          outcome === 'sent'
            ? t('contribution.quick.success.title')
            : outcome === 'auth'
              ? t('contribution.quick.success.authTitle')
              : t('contribution.quick.success.queuedTitle')
        }}
      </h2>
      <p class="text-gray-700 max-w-xl mx-auto mb-8" role="status">
        {{
          outcome === 'sent'
            ? t('contribution.quick.success.message')
            : outcome === 'auth'
              ? t('contribution.quick.success.authMessage')
              : t('contribution.quick.success.queuedMessage')
        }}
      </p>
      <div class="flex flex-col sm:flex-row justify-center gap-3">
        <router-link
          v-if="outcome === 'auth'"
          :to="loginTarget"
          class="min-h-12 px-6 inline-flex items-center justify-center rounded-xl bg-primary-600 text-white font-bold hover:bg-primary-700"
        >
          {{ t('contribution.quick.success.login') }}
        </router-link>
        <router-link
          to="/my-contributions"
          class="min-h-12 px-6 inline-flex items-center justify-center rounded-xl font-bold"
          :class="outcome === 'auth' ? 'border border-gray-300 text-gray-800 hover:bg-gray-50' : 'bg-primary-600 text-white hover:bg-primary-700'"
        >
          {{ t('contribution.quick.success.myContributions') }}
        </router-link>
        <button
          type="button"
          class="min-h-12 px-6 rounded-xl border border-gray-300 text-gray-800 font-bold hover:bg-gray-50"
          @click="reset"
        >
          {{ t('contribution.quick.success.another') }}
        </button>
      </div>
    </div>

    <!-- Flow -->
    <form v-else novalidate @submit.prevent="step === 'review' ? submit() : next()">
      <header class="bg-gray-50 border-b border-gray-200 px-4 sm:px-6 py-4">
        <p class="text-xs font-medium text-gray-500">
          {{ t('contribution.quick.stepOf', { current: stepIndex + 1, total: QUICK_STEPS.length }) }}
        </p>
        <div class="mt-2 grid grid-cols-4 gap-1.5" aria-hidden="true">
          <span
            v-for="(s, i) in QUICK_STEPS"
            :key="s"
            class="h-1.5 rounded-full transition-colors"
            :class="i <= stepIndex ? 'bg-primary-600' : 'bg-gray-200'"
          ></span>
        </div>
        <h2 ref="headingEl" tabindex="-1" class="mt-3 text-xl font-bold text-gray-900 focus:outline-none" data-test="step-heading">
          {{ t(`contribution.quick.steps.${step}`) }}
        </h2>
      </header>

      <div class="p-4 sm:p-6">
        <div
          v-if="shownErrors.length"
          ref="errorsEl"
          tabindex="-1"
          role="alert"
          class="mb-5 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800 focus:outline-none focus:ring-2 focus:ring-red-400"
          data-test="step-errors"
        >
          <ul class="list-disc pl-5 space-y-0.5">
            <li v-for="e in shownErrors" :key="e">{{ t(e) }}</li>
          </ul>
        </div>

        <div
          v-if="sessionLost"
          class="mb-5 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900 space-y-2"
          data-test="session-lost"
        >
          <p>{{ t('contribution.quick.sessionLost.message') }}</p>
          <button
            type="button"
            class="min-h-11 px-4 rounded-lg bg-primary-600 text-white font-semibold hover:bg-primary-700 disabled:opacity-50"
            :disabled="parking"
            data-test="park-and-login"
            @click="parkAndSignIn"
          >
            {{ t('contribution.quick.sessionLost.action') }}
          </button>
        </div>

        <CaptureStep
          v-if="step === 'capture'"
          v-model:media="media"
          v-model:text-only="textOnly"
          :show-alt-errors="shownErrors.includes('a11y.altText.missing')"
          @recording="recording = $event"
          @processing="processing = $event"
        />
        <WhereStep v-else-if="step === 'where'" :fields="fields" :parishes="parishes" :state="where" />
        <WhatStep
          v-else-if="step === 'what'"
          :fields="fields"
          :types="types"
          :categories="categories"
          :ai-available="aiAvailable"
          :invalid="invalidFields"
          :media="media"
          :prepare-images="prepareImagesForAi"
          :city-slug="contributionCity()"
          :uploading-images="earlyUploading"
          @session-expired="sessionLost = true"
        />
        <ReviewStep
          v-else
          :fields="fields"
          :media="media"
          :parishes="parishes"
          :types="types"
          :categories="categories"
          @edit="goTo"
        />

        <p v-if="step === 'review' && !online" class="mt-4 text-sm text-amber-900 bg-amber-50 rounded-lg px-3 py-2">
          {{ t('contribution.quick.review.offlineNote') }}
        </p>
        <p v-if="submitError" class="mt-4 text-sm text-red-800 bg-red-50 rounded-lg px-3 py-2" role="alert">{{ submitError }}</p>

        <!-- Upload / send progress (announced politely) -->
        <div class="mt-4" aria-live="polite" role="status">
          <div v-if="sending && sendProgress" class="rounded-lg bg-primary-50 border border-primary-200 p-3">
            <p class="text-sm text-primary-900 flex items-center gap-2">
              <BaseSpinner class="h-4 w-4" /> {{ progressText }}
            </p>
            <div
              v-if="sendProgress.phase === 'upload'"
              class="mt-2 h-2 rounded-full bg-primary-200 overflow-hidden"
              role="progressbar"
              :aria-valuenow="uploader.progress.value"
              aria-valuemin="0"
              aria-valuemax="100"
              :aria-label="progressText"
            >
              <div class="h-full bg-primary-600 transition-all" :style="{ width: `${uploader.progress.value}%` }"></div>
            </div>
          </div>
        </div>
      </div>

      <p v-if="earlyUploading" class="px-4 sm:px-6 pb-2 text-sm text-gray-700" data-test="early-uploading">
        {{ t('contribution.quick.ai.photo.waitUpload') }}
      </p>

      <!-- Sticky action bar: thumbs reach it on a phone -->
      <div
        class="sticky bottom-0 z-10 bg-white/95 backdrop-blur border-t border-gray-200 px-4 sm:px-6 py-3 flex items-center gap-3"
        style="padding-bottom: max(0.75rem, env(safe-area-inset-bottom))"
      >
        <button
          v-if="stepIndex > 0"
          type="button"
          class="min-h-12 px-5 rounded-xl border border-gray-300 text-gray-800 font-semibold hover:bg-gray-50 disabled:opacity-50"
          :disabled="sending || earlyUploading"
          @click="back"
        >
          {{ t('contribution.quick.back') }}
        </button>
        <button
          v-if="step !== 'review'"
          type="submit"
          class="ml-auto min-h-12 px-6 flex-1 sm:flex-none rounded-xl bg-primary-600 text-white font-bold hover:bg-primary-700 disabled:opacity-50"
          :disabled="earlyUploading || (step === 'capture' && (recording || processing))"
          data-test="next"
        >
          {{ t('contribution.quick.next') }}
        </button>
        <button
          v-else
          type="submit"
          class="ml-auto min-h-12 px-6 flex-1 sm:flex-none rounded-xl bg-green-600 text-white font-bold hover:bg-green-700 disabled:opacity-60 inline-flex items-center justify-center gap-2"
          :disabled="sending || earlyUploading"
          data-test="submit"
        >
          <BaseSpinner v-if="sending" class="h-5 w-5" />
          {{ sending ? t('contribution.quick.submitting') : t('contribution.quick.submit') }}
        </button>
      </div>
    </form>
  </div>
</template>
