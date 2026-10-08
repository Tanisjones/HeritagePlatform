import { computed, onBeforeUnmount, ref } from 'vue';

/**
 * In-browser voice recording for the contribution flow (Fase 1), on the
 * MediaRecorder API. The container depends on the engine — we ask for the
 * first one `MediaRecorder.isTypeSupported` accepts:
 *
 *   Chrome / Edge / Firefox → audio/webm (Opus)
 *   Safari (iOS / macOS)    → audio/mp4 (AAC)  → uploaded as .m4a
 *   older Firefox           → audio/ogg (Opus)
 *
 * The backend MediaFile allowlist accepts all three for file_type=audio.
 */

export const AUDIO_MIME_CANDIDATES = [
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/mp4',
  'audio/ogg;codecs=opus',
  'audio/ogg',
] as const;

/** First supported candidate, or '' (let the browser pick its default). */
export function pickAudioMimeType(isTypeSupported: ((type: string) => boolean) | undefined): string {
  if (!isTypeSupported) return '';
  for (const type of AUDIO_MIME_CANDIDATES) {
    try {
      if (isTypeSupported(type)) return type;
    } catch {
      // Some engines throw on unknown types instead of returning false.
    }
  }
  return '';
}

/** File extension the backend expects for a recorder mime type. */
export function audioExtensionFor(mimeType: string): string {
  const base = (mimeType || '').split(';')[0]!.trim().toLowerCase();
  if (base === 'audio/mp4' || base === 'audio/aac' || base === 'audio/x-m4a') return 'm4a';
  if (base === 'audio/ogg') return 'ogg';
  if (base === 'audio/mpeg') return 'mp3';
  if (base === 'audio/wav' || base === 'audio/x-wav') return 'wav';
  return 'webm';
}

/** 75_000 → "1:15" */
export function formatElapsed(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m}:${String(s).padStart(2, '0')}`;
}

export type RecorderState = 'idle' | 'requesting' | 'recording' | 'recorded' | 'error';

/** Hard cap so a forgotten recording doesn't fill the phone (10 minutes). */
export const MAX_RECORDING_MS = 10 * 60 * 1000;

export function useAudioRecorder() {
  const state = ref<RecorderState>('idle');
  const elapsedMs = ref(0);
  const blob = ref<Blob | null>(null);
  const url = ref<string | null>(null);
  const mimeType = ref('');
  /** i18n key of the last error. */
  const errorKey = ref('');

  const isSupported = computed(
    () =>
      typeof window !== 'undefined' &&
      typeof (window as { MediaRecorder?: unknown }).MediaRecorder !== 'undefined' &&
      !!navigator.mediaDevices?.getUserMedia,
  );

  let recorder: MediaRecorder | null = null;
  let stream: MediaStream | null = null;
  let chunks: Blob[] = [];
  let timer: ReturnType<typeof setInterval> | null = null;
  let startedAt = 0;

  function stopTracks() {
    stream?.getTracks().forEach((t) => t.stop());
    stream = null;
  }
  function clearTimer() {
    if (timer) clearInterval(timer);
    timer = null;
  }
  function revoke() {
    if (url.value) URL.revokeObjectURL(url.value);
    url.value = null;
  }

  async function start() {
    if (!isSupported.value || state.value === 'recording' || state.value === 'requesting') return;
    reset();
    state.value = 'requesting';
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (err) {
      state.value = 'error';
      const name = (err as { name?: string })?.name;
      errorKey.value =
        name === 'NotAllowedError' || name === 'SecurityError'
          ? 'contribution.quick.audio.errors.denied'
          : 'contribution.quick.audio.errors.noMic';
      stopTracks();
      return;
    }

    const preferred = pickAudioMimeType(MediaRecorder.isTypeSupported?.bind(MediaRecorder));
    try {
      recorder = preferred ? new MediaRecorder(stream, { mimeType: preferred }) : new MediaRecorder(stream);
    } catch {
      recorder = new MediaRecorder(stream);
    }
    chunks = [];
    recorder.ondataavailable = (e) => {
      if (e.data && e.data.size) chunks.push(e.data);
    };
    recorder.onstop = () => {
      clearTimer();
      const type = recorder?.mimeType || preferred || 'audio/webm';
      mimeType.value = type;
      const out = new Blob(chunks, { type });
      chunks = [];
      stopTracks();
      if (!out.size) {
        state.value = 'error';
        errorKey.value = 'contribution.quick.audio.errors.empty';
        return;
      }
      blob.value = out;
      url.value = URL.createObjectURL(out);
      state.value = 'recorded';
    };
    recorder.onerror = () => {
      clearTimer();
      stopTracks();
      state.value = 'error';
      errorKey.value = 'contribution.quick.audio.errors.failed';
    };

    startedAt = Date.now();
    elapsedMs.value = 0;
    // timeslice: flush data every second so a crash loses little.
    recorder.start(1000);
    state.value = 'recording';
    timer = setInterval(() => {
      elapsedMs.value = Date.now() - startedAt;
      if (elapsedMs.value >= MAX_RECORDING_MS) stop();
    }, 250);
  }

  function stop() {
    if (recorder && recorder.state !== 'inactive') {
      elapsedMs.value = Date.now() - startedAt;
      recorder.stop();
    }
  }

  /** Discard the take (re-record starts from here). */
  function reset() {
    clearTimer();
    if (recorder && recorder.state !== 'inactive') {
      recorder.onstop = null;
      recorder.stop();
    }
    recorder = null;
    stopTracks();
    revoke();
    blob.value = null;
    elapsedMs.value = 0;
    errorKey.value = '';
    state.value = 'idle';
  }

  onBeforeUnmount(reset);

  return { state, elapsedMs, blob, url, mimeType, errorKey, isSupported, start, stop, reset };
}
