<script setup lang="ts">
/**
 * AudioRecorderPanel — record a voice note / testimony in the browser, listen
 * back, then add it to the contribution or record again. State changes are
 * announced through an aria-live region (the elapsed time is announced only
 * on start/stop, not every tick).
 */
import { computed, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { audioExtensionFor, formatElapsed, useAudioRecorder } from '@/composables/useAudioRecorder';

const emit = defineEmits<{
  add: [payload: { blob: Blob; name: string; mimeType: string; durationMs: number }];
  close: [];
  recording: [active: boolean];
}>();

const { t } = useI18n();
const rec = useAudioRecorder();

const elapsed = computed(() => formatElapsed(rec.elapsedMs.value));
const isRecording = computed(() => rec.state.value === 'recording');

watch(
  () => rec.state.value,
  (s) => emit('recording', s === 'recording' || s === 'requesting'),
);

// Announced text: state transitions only (a per-second timer in a live region
// would flood screen readers).
const statusText = computed(() => {
  switch (rec.state.value) {
    case 'requesting':
      return t('contribution.quick.audio.requesting');
    case 'recording':
      return t('contribution.quick.audio.recording', { time: '' }).trim();
    case 'recorded':
      return t('contribution.quick.audio.recorded', { time: elapsed.value });
    case 'error':
      return t(rec.errorKey.value || 'contribution.quick.audio.errors.failed');
    default:
      return t('contribution.quick.audio.idle');
  }
});

function addRecording() {
  const blob = rec.blob.value;
  if (!blob) return;
  const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
  emit('add', {
    blob,
    name: `grabacion-${stamp}.${audioExtensionFor(rec.mimeType.value || blob.type)}`,
    mimeType: rec.mimeType.value || blob.type,
    durationMs: rec.elapsedMs.value,
  });
  rec.reset();
}

function close() {
  rec.reset();
  emit('close');
}
</script>

<template>
  <section class="rounded-xl border border-gray-200 bg-gray-50 p-4" :aria-label="t('contribution.quick.audio.title')">
    <div class="flex items-center justify-between gap-2">
      <h3 class="text-base font-semibold text-gray-900">{{ t('contribution.quick.audio.title') }}</h3>
      <button
        type="button"
        class="min-h-11 min-w-11 px-3 text-sm text-gray-600 hover:text-gray-900 underline"
        @click="close"
      >
        {{ t('contribution.quick.audio.close') }}
      </button>
    </div>

    <p v-if="!rec.isSupported.value" class="mt-2 text-sm text-gray-700">{{ t('contribution.quick.audio.unsupported') }}</p>

    <template v-else>
      <p class="mt-2 text-sm" :class="rec.state.value === 'error' ? 'text-red-700' : 'text-gray-700'" aria-live="polite" role="status">
        {{ statusText }}
      </p>

      <div v-if="isRecording" class="mt-3 flex items-center gap-3" aria-hidden="true">
        <span class="h-3 w-3 rounded-full bg-red-600 animate-pulse"></span>
        <span class="font-mono text-2xl tabular-nums text-gray-900">{{ elapsed }}</span>
      </div>

      <audio v-if="rec.state.value === 'recorded' && rec.url.value" :src="rec.url.value" controls class="mt-3 w-full"></audio>

      <div class="mt-4 flex flex-wrap gap-3">
        <button
          v-if="rec.state.value === 'idle' || rec.state.value === 'error'"
          type="button"
          class="min-h-12 px-5 rounded-full bg-red-600 text-white font-semibold hover:bg-red-700 inline-flex items-center gap-2"
          @click="rec.start()"
        >
          <span class="h-3 w-3 rounded-full bg-white" aria-hidden="true"></span>
          {{ t('contribution.quick.audio.start') }}
        </button>
        <button
          v-if="isRecording"
          type="button"
          class="min-h-12 px-5 rounded-full bg-gray-900 text-white font-semibold inline-flex items-center gap-2"
          @click="rec.stop()"
        >
          <span class="h-3 w-3 bg-white" aria-hidden="true"></span>
          {{ t('contribution.quick.audio.stop') }}
        </button>
        <template v-if="rec.state.value === 'recorded'">
          <button
            type="button"
            class="min-h-12 px-5 rounded-lg bg-primary-600 text-white font-semibold hover:bg-primary-700"
            @click="addRecording"
          >
            {{ t('contribution.quick.audio.use') }}
          </button>
          <button
            type="button"
            class="min-h-12 px-5 rounded-lg border border-gray-300 bg-white text-gray-800 font-medium hover:bg-gray-50"
            @click="rec.start()"
          >
            {{ t('contribution.quick.audio.rerecord') }}
          </button>
        </template>
      </div>
    </template>
  </section>
</template>
