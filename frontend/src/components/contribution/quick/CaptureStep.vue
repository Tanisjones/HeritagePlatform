<script setup lang="ts">
/**
 * Step 1 "Captura" — big phone-first buttons: camera, gallery, voice
 * recording, video, or text only. Several files per contribution; images are
 * downscaled (≤2000 px JPEG, EXIF stripped) on the device as they're added.
 */
import { onBeforeUnmount, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import type { CaptureKind, CaptureSource, CapturedMedia } from '@/types/contribution';
import { downscaleImage } from '@/utils/imageDownscale';
import { formatElapsed } from '@/composables/useAudioRecorder';
import { newOutboxId } from '@/services/contributionOutbox';
import AudioRecorderPanel from './AudioRecorderPanel.vue';
import BaseSpinner from '@/components/common/BaseSpinner.vue';
import AltTextField from '@/components/common/AltTextField.vue';

const MAX_FILES = 10;
// Mirrors the deployment's nginx client_max_body_size.
const MAX_FILE_MB = 100;

const media = defineModel<CapturedMedia[]>('media', { required: true });
const textOnly = defineModel<boolean>('textOnly', { required: true });

defineProps<{
  /** "Siguiente" was refused because an image lacks alt text: show every error. */
  showAltErrors?: boolean;
}>();

const emit = defineEmits<{
  recording: [active: boolean];
  processing: [active: boolean];
}>();

const { t } = useI18n();

const cameraInput = ref<HTMLInputElement | null>(null);
const galleryInput = ref<HTMLInputElement | null>(null);
const videoInput = ref<HTMLInputElement | null>(null);
const showRecorder = ref(false);
const processing = ref(0);
const error = ref('');
const announcement = ref('');

watch(processing, (n) => emit('processing', n > 0));

// Previews: one object URL per media, revoked when the media goes away.
const thumbs = new Map<string, string>();
function thumbFor(m: CapturedMedia): string {
  let url = thumbs.get(m.localId);
  if (!url) {
    url = URL.createObjectURL(m.blob);
    thumbs.set(m.localId, url);
  }
  return url;
}
watch(
  () => media.value.map((m) => m.localId),
  (ids) => {
    for (const [id, url] of thumbs) {
      if (!ids.includes(id)) {
        URL.revokeObjectURL(url);
        thumbs.delete(id);
      }
    }
  },
);
onBeforeUnmount(() => {
  thumbs.forEach((url) => URL.revokeObjectURL(url));
  thumbs.clear();
});

function room() {
  return MAX_FILES - media.value.length;
}

function pushMedia(items: CapturedMedia[]) {
  if (!items.length) return;
  media.value = [...media.value, ...items];
  announcement.value = t('contribution.quick.capture.added', items.length);
}

async function addFiles(list: FileList | null, kind: CaptureKind, source: CaptureSource) {
  error.value = '';
  const files = Array.from(list ?? []);
  if (!files.length) return;
  if (files.length > room()) error.value = t('contribution.quick.capture.limit', { max: MAX_FILES });
  const accepted = files.slice(0, Math.max(0, room()));

  processing.value += 1;
  try {
    const out: CapturedMedia[] = [];
    for (const original of accepted) {
      const file = kind === 'image' ? await downscaleImage(original) : original;
      if (file.size > MAX_FILE_MB * 1024 * 1024) {
        error.value = t('contribution.quick.capture.tooLarge', { name: original.name, max: MAX_FILE_MB });
        continue;
      }
      out.push({
        localId: newOutboxId(),
        kind,
        source,
        blob: file,
        name: file.name,
        mimeType: file.type,
        size: file.size,
      });
    }
    pushMedia(out);
  } finally {
    processing.value -= 1;
  }
}

function onInput(event: Event, kind: CaptureKind, source: CaptureSource) {
  const input = event.target as HTMLInputElement;
  void addFiles(input.files, kind, source).finally(() => {
    input.value = ''; // allow picking the same file again
  });
}

function onRecording(payload: { blob: Blob; name: string; mimeType: string; durationMs: number }) {
  if (room() <= 0) {
    error.value = t('contribution.quick.capture.limit', { max: MAX_FILES });
    return;
  }
  pushMedia([
    {
      localId: newOutboxId(),
      kind: 'audio',
      source: 'recording',
      blob: payload.blob,
      name: payload.name,
      mimeType: payload.mimeType,
      size: payload.blob.size,
      durationMs: payload.durationMs,
    },
  ]);
  showRecorder.value = false;
}

function remove(m: CapturedMedia) {
  media.value = media.value.filter((x) => x.localId !== m.localId);
  announcement.value = t('contribution.quick.capture.removed');
}

function chooseTextOnly() {
  textOnly.value = !textOnly.value;
}

/** 1-based position among the draft's images ("Foto 2"). */
const imageNumber = (m: CapturedMedia) => media.value.filter((x) => x.kind === 'image').indexOf(m) + 1;

const prettySize = (bytes: number) =>
  bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;

const bigButton =
  'flex flex-col items-center justify-center gap-1 min-h-24 rounded-2xl border-2 px-3 py-4 text-center transition focus:outline-none focus-visible:ring-4 focus-visible:ring-primary-300 disabled:opacity-50';
</script>

<template>
  <div class="space-y-5">
    <p class="text-sm text-gray-700">{{ t('contribution.quick.capture.intro') }}</p>

    <!-- Hidden native inputs; the big buttons below open them. -->
    <input
      id="qc-camera"
      ref="cameraInput"
      type="file"
      accept="image/*"
      capture="environment"
      multiple
      class="sr-only"
      tabindex="-1"
      aria-hidden="true"
      @change="onInput($event, 'image', 'camera')"
    />
    <input
      id="qc-gallery"
      ref="galleryInput"
      type="file"
      accept="image/*"
      multiple
      class="sr-only"
      tabindex="-1"
      aria-hidden="true"
      @change="onInput($event, 'image', 'gallery')"
    />
    <input
      id="qc-video"
      ref="videoInput"
      type="file"
      accept="video/*"
      class="sr-only"
      tabindex="-1"
      aria-hidden="true"
      @change="onInput($event, 'video', 'video')"
    />

    <div class="grid grid-cols-2 sm:grid-cols-3 gap-3">
      <button
        type="button"
        :class="[bigButton, 'border-primary-600 bg-primary-600 text-white hover:bg-primary-700 col-span-2 sm:col-span-1']"
        :disabled="room() <= 0"
        data-capture="photo"
        @click="cameraInput?.click()"
      >
        <svg class="h-8 w-8" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true">
          <path stroke-linecap="round" stroke-linejoin="round" d="M3 9a2 2 0 012-2h.93a2 2 0 001.66-.9l.82-1.2A2 2 0 0110.07 4h3.86a2 2 0 011.66.9l.82 1.2a2 2 0 001.66.9H19a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2V9z" />
          <path stroke-linecap="round" stroke-linejoin="round" d="M15 13a3 3 0 11-6 0 3 3 0 016 0z" />
        </svg>
        <span class="text-base font-bold">{{ t('contribution.quick.capture.photo') }}</span>
        <span class="text-xs opacity-90">{{ t('contribution.quick.capture.photoHint') }}</span>
      </button>

      <button
        type="button"
        :class="[bigButton, 'border-gray-200 bg-white text-gray-900 hover:bg-gray-50']"
        :disabled="room() <= 0"
        data-capture="gallery"
        @click="galleryInput?.click()"
      >
        <svg class="h-7 w-7 text-primary-700" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true">
          <path stroke-linecap="round" stroke-linejoin="round" d="M4 16l4.586-4.586a2 2 0 012.828 0L16 16m-2-2l1.586-1.586a2 2 0 012.828 0L20 14m-6-6h.01M6 20h12a2 2 0 002-2V6a2 2 0 00-2-2H6a2 2 0 00-2 2v12a2 2 0 002 2z" />
        </svg>
        <span class="text-base font-semibold">{{ t('contribution.quick.capture.gallery') }}</span>
        <span class="text-xs text-gray-600">{{ t('contribution.quick.capture.galleryHint') }}</span>
      </button>

      <button
        type="button"
        :class="[bigButton, showRecorder ? 'border-red-500 bg-red-50 text-gray-900' : 'border-gray-200 bg-white text-gray-900 hover:bg-gray-50']"
        :aria-expanded="showRecorder"
        aria-controls="qc-recorder"
        :disabled="room() <= 0"
        data-capture="audio"
        @click="showRecorder = !showRecorder"
      >
        <svg class="h-7 w-7 text-red-600" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true">
          <path stroke-linecap="round" stroke-linejoin="round" d="M19 11a7 7 0 01-14 0m7 7v3m0 0H9m3 0h3M12 15a3 3 0 003-3V6a3 3 0 00-6 0v6a3 3 0 003 3z" />
        </svg>
        <span class="text-base font-semibold">{{ t('contribution.quick.capture.audio') }}</span>
        <span class="text-xs text-gray-600">{{ t('contribution.quick.capture.audioHint') }}</span>
      </button>

      <button
        type="button"
        :class="[bigButton, 'border-gray-200 bg-white text-gray-900 hover:bg-gray-50']"
        :disabled="room() <= 0"
        data-capture="video"
        @click="videoInput?.click()"
      >
        <svg class="h-7 w-7 text-primary-700" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true">
          <path stroke-linecap="round" stroke-linejoin="round" d="M15 10l4.553-2.276A1 1 0 0121 8.618v6.764a1 1 0 01-1.447.894L15 14M5 18h8a2 2 0 002-2V8a2 2 0 00-2-2H5a2 2 0 00-2 2v8a2 2 0 002 2z" />
        </svg>
        <span class="text-base font-semibold">{{ t('contribution.quick.capture.video') }}</span>
        <span class="text-xs text-gray-600">{{ t('contribution.quick.capture.videoHint') }}</span>
      </button>

      <button
        type="button"
        :class="[bigButton, textOnly ? 'border-primary-600 bg-primary-50 text-primary-950' : 'border-gray-200 bg-white text-gray-900 hover:bg-gray-50']"
        :aria-pressed="textOnly"
        data-capture="text"
        @click="chooseTextOnly"
      >
        <svg class="h-7 w-7 text-primary-700" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true">
          <path stroke-linecap="round" stroke-linejoin="round" d="M4 6h16M4 12h16M4 18h10" />
        </svg>
        <span class="text-base font-semibold">{{ t('contribution.quick.capture.textOnly') }}</span>
        <span class="text-xs text-gray-600">{{ t('contribution.quick.capture.textOnlyHint') }}</span>
      </button>
    </div>

    <AudioRecorderPanel
      v-if="showRecorder"
      id="qc-recorder"
      @add="onRecording"
      @close="showRecorder = false"
      @recording="emit('recording', $event)"
    />

    <p v-if="textOnly && !media.length" class="text-sm text-primary-900 bg-primary-50 rounded-lg px-3 py-2">
      {{ t('contribution.quick.capture.textOnlySelected') }}
    </p>

    <div v-if="processing" class="flex items-center gap-2 text-sm text-gray-700" role="status">
      <BaseSpinner class="h-4 w-4" /> {{ t('contribution.quick.capture.processing') }}
    </div>
    <p v-if="error" class="text-sm text-red-700 bg-red-50 rounded-lg px-3 py-2" role="alert">{{ error }}</p>

    <div v-if="media.length">
      <h3 class="text-sm font-semibold text-gray-900 mb-2">
        {{ t('contribution.quick.capture.listLabel', { count: media.length }) }}
      </h3>
      <ul class="grid grid-cols-1 min-[420px]:grid-cols-2 sm:grid-cols-3 gap-3">
        <li
          v-for="m in media"
          :key="m.localId"
          class="relative rounded-xl border border-gray-200 bg-white overflow-hidden"
          :data-kind="m.kind"
        >
          <img
            v-if="m.kind === 'image'"
            :src="thumbFor(m)"
            :alt="m.altText?.trim() || t('a11y.altText.preview', { n: imageNumber(m) })"
            class="w-full aspect-square object-cover bg-gray-100"
          />
          <div v-else class="aspect-square flex flex-col items-center justify-center gap-1 bg-gray-50 p-2 text-center">
            <span class="text-sm font-semibold text-gray-800">{{ t(`contribution.quick.capture.kinds.${m.kind}`) }}</span>
            <span v-if="m.durationMs" class="font-mono text-xs text-gray-600">{{ formatElapsed(m.durationMs) }}</span>
            <span class="text-xs text-gray-500 break-all line-clamp-2">{{ m.name }}</span>
            <audio
              v-if="m.kind === 'audio'"
              :src="thumbFor(m)"
              controls
              preload="none"
              class="w-full mt-1"
              :aria-label="m.name"
            ></audio>
          </div>
          <div class="px-2 py-1 text-xs text-gray-600 flex items-center justify-between gap-1">
            <span>{{ t(`contribution.quick.capture.kinds.${m.kind}`) }} · {{ prettySize(m.size) }}</span>
          </div>
          <!-- WCAG 1.1.1: every published image needs a text equivalent. -->
          <div v-if="m.kind === 'image'" class="px-2 pb-2">
            <AltTextField
              v-model="m.altText"
              :subject="t('a11y.altText.photoN', { n: imageNumber(m) })"
              :show-error="showAltErrors"
              compact
            />
          </div>
          <button
            type="button"
            class="absolute top-1 right-1 h-11 w-11 rounded-full bg-black/60 text-white text-xl leading-none flex items-center justify-center hover:bg-black/80 focus-visible:ring-4 focus-visible:ring-white"
            :aria-label="t('contribution.quick.capture.remove', { name: m.name })"
            @click="remove(m)"
          >
            <span aria-hidden="true">×</span>
          </button>
        </li>
      </ul>
    </div>

    <p class="text-xs text-gray-500">{{ t('contribution.quick.capture.privacyNote') }}</p>
    <p class="sr-only" aria-live="polite">{{ announcement }}</p>
  </div>
</template>
