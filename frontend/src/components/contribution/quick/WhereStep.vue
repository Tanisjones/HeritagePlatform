<script setup lang="ts">
/**
 * Step 2 "¿Dónde?" — the location fills itself from the device's GPS (with
 * the fix's accuracy shown), the pin can be dragged or the map tapped to
 * adjust, and the parish is pre-selected from the point (see parishGuess.ts)
 * until the contributor picks one by hand. Address is optional.
 */
import { computed, onBeforeUnmount, onMounted } from 'vue';
import { useI18n } from 'vue-i18n';
import api from '@/services/api';
import { useGeolocation } from '@/composables/useGeolocation';
import { guessParish, type NearbyItemLike } from '@/utils/parishGuess';
import type { Parish } from '@/types/heritage';
import type { QuickContributionFields, WhereState } from '@/types/contribution';
import LocationPickerMap from '@/components/map/LocationPickerMap.vue';
import BaseSpinner from '@/components/common/BaseSpinner.vue';

const props = defineProps<{
  fields: QuickContributionFields;
  parishes: Parish[];
  state: WhereState;
}>();

const { t } = useI18n();
const { getCurrentFix } = useGeolocation();

/** Above this radius the fix is too coarse to trust without a look. */
const LOW_ACCURACY_M = 100;

const latlng = computed<[number, number]>(() => {
  const [lng, lat] = props.fields.location.coordinates as [number, number];
  return [lat, lng];
});

const statusText = computed(() => {
  const s = props.state;
  if (s.status === 'locating') return t('contribution.quick.where.locating');
  if (s.status === 'located' && s.accuracy !== null) {
    return t('contribution.quick.where.located', { meters: Math.round(s.accuracy) });
  }
  if (s.status === 'failed') return t('contribution.quick.where.failed');
  if (s.status === 'unsupported') return t('contribution.quick.where.unsupported');
  return '';
});
const lowAccuracy = computed(
  () => props.state.status === 'located' && (props.state.accuracy ?? 0) > LOW_ACCURACY_M,
);

let guessTimer: ReturnType<typeof setTimeout> | null = null;
let guessSeq = 0;

async function guessParishFor(lng: number, lat: number) {
  if (props.state.parishTouched || !props.parishes.length) return;
  const seq = ++guessSeq;
  let nearby: NearbyItemLike[] = [];
  // Boundaries first (no network needed); only ask the API when they don't decide.
  let guess = guessParish([lng, lat], props.parishes, []);
  if (!guess) {
    try {
      const res = await api.get('/heritage-items/nearby/', {
        params: { latitude: lat, longitude: lng, radius: 2 },
      });
      nearby = res.data?.results ?? res.data ?? [];
    } catch {
      // Best effort: offline or a failed lookup just leaves the select alone.
    }
    guess = guessParish([lng, lat], props.parishes, nearby);
  }
  if (seq !== guessSeq || props.state.parishTouched) return;
  if (guess) {
    props.fields.parish = guess.parishId;
    props.state.parishGuessed = true;
  }
}

function scheduleGuess() {
  if (guessTimer) clearTimeout(guessTimer);
  const [lng, lat] = props.fields.location.coordinates as [number, number];
  guessTimer = setTimeout(() => void guessParishFor(lng, lat), 400);
}

function setPoint(lng: number, lat: number) {
  props.fields.location = { type: 'Point', coordinates: [lng, lat] };
  scheduleGuess();
}

async function locate() {
  if (typeof navigator === 'undefined' || !navigator.geolocation) {
    props.state.status = 'unsupported';
    scheduleGuess();
    return;
  }
  props.state.status = 'locating';
  try {
    const fix = await getCurrentFix(15000);
    props.state.accuracy = fix.accuracy;
    props.state.status = 'located';
    setPoint(fix.lngLat[0], fix.lngLat[1]);
  } catch {
    props.state.status = 'failed';
    scheduleGuess();
  }
}

function onPin([lat, lng]: [number, number]) {
  // A manual placement supersedes the GPS accuracy figure.
  if (props.state.status === 'located') props.state.accuracy = null;
  setPoint(lng, lat);
}

function onParishChange() {
  props.state.parishTouched = true;
  props.state.parishGuessed = false;
}

onMounted(() => {
  if (!props.state.autoTried) {
    props.state.autoTried = true;
    void locate();
  }
});
onBeforeUnmount(() => {
  if (guessTimer) clearTimeout(guessTimer);
});
</script>

<template>
  <div class="space-y-5">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <p class="text-sm text-gray-700 flex items-center gap-2 min-h-11" role="status" aria-live="polite">
        <BaseSpinner v-if="state.status === 'locating'" class="h-4 w-4" />
        {{ statusText }}
      </p>
      <button
        type="button"
        class="min-h-11 px-4 rounded-lg border border-primary-300 bg-white text-primary-800 font-medium hover:bg-primary-50 inline-flex items-center gap-2 disabled:opacity-50"
        :disabled="state.status === 'locating'"
        @click="locate"
      >
        <svg class="h-4 w-4" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true">
          <path stroke-linecap="round" stroke-linejoin="round" d="M17.657 16.657L13.414 20.9a1.998 1.998 0 01-2.827 0l-4.244-4.243a8 8 0 1111.314 0z" />
          <path stroke-linecap="round" stroke-linejoin="round" d="M15 11a3 3 0 11-6 0 3 3 0 016 0z" />
        </svg>
        {{ t('contribution.quick.where.relocate') }}
      </button>
    </div>
    <p v-if="lowAccuracy" class="text-sm text-amber-900 bg-amber-50 rounded-lg px-3 py-2">
      {{ t('contribution.quick.where.lowAccuracy') }}
    </p>

    <div>
      <p id="qc-map-label" class="block text-sm font-medium text-gray-800 mb-1">{{ t('contribution.quick.where.mapLabel') }}</p>
      <div class="h-72 sm:h-80 rounded-xl overflow-hidden border border-gray-300" role="group" aria-labelledby="qc-map-label" aria-describedby="qc-map-hint">
        <LocationPickerMap :latlng="latlng" :zoom="16" draggable @update:latlng="onPin" />
      </div>
      <p id="qc-map-hint" class="text-xs text-gray-500 mt-1">
        {{ t('contribution.quick.where.mapHint') }}
        {{ t('contribution.quick.where.coordinates', { lat: latlng[0].toFixed(5), lng: latlng[1].toFixed(5) }) }}
      </p>
    </div>

    <div v-if="parishes.length">
      <label for="qc-parish" class="block text-sm font-medium text-gray-800 mb-1">
        {{ t('contribution.quick.where.parish') }} <span class="text-red-600" aria-hidden="true">*</span>
      </label>
      <select
        id="qc-parish"
        v-model="fields.parish"
        class="w-full min-h-11 px-3 border border-gray-300 rounded-lg bg-white focus:ring-primary-500 focus:border-primary-500"
        required
        :aria-describedby="state.parishGuessed ? 'qc-parish-hint' : undefined"
        @change="onParishChange"
      >
        <option :value="null" disabled>{{ t('contribution.quick.where.selectParish') }}</option>
        <option v-for="p in parishes" :key="p.id" :value="p.id">{{ p.name }}<template v-if="p.canton"> ({{ p.canton }})</template></option>
      </select>
      <p v-if="state.parishGuessed" id="qc-parish-hint" class="text-xs text-primary-800 mt-1">
        {{ t('contribution.quick.where.parishGuessed') }}
      </p>
    </div>

    <div>
      <label for="qc-address" class="block text-sm font-medium text-gray-800 mb-1">{{ t('contribution.quick.where.address') }}</label>
      <input
        id="qc-address"
        v-model="fields.address"
        type="text"
        maxlength="500"
        autocomplete="street-address"
        class="w-full min-h-11 px-3 border border-gray-300 rounded-lg focus:ring-primary-500 focus:border-primary-500"
        :placeholder="t('contribution.quick.where.addressPlaceholder')"
      />
    </div>
  </div>
</template>
