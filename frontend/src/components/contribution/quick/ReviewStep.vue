<script setup lang="ts">
/**
 * Step 4 — read-only summary with a "Cambiar" link per section that jumps
 * back to the step owning it.
 */
import { computed, onBeforeUnmount } from 'vue';
import { useI18n } from 'vue-i18n';
import type { HeritageCategory, HeritageType, Parish } from '@/types/heritage';
import type { CapturedMedia, QuickContributionFields } from '@/types/contribution';
import type { QuickStep } from '@/utils/quickContributionValidation';

const props = defineProps<{
  fields: QuickContributionFields;
  media: CapturedMedia[];
  parishes: Parish[];
  types: HeritageType[];
  categories: HeritageCategory[];
}>();

const emit = defineEmits<{ edit: [step: QuickStep] }>();
const { t } = useI18n();

const urls = new Map<string, string>();
const thumb = (m: CapturedMedia) => {
  let u = urls.get(m.localId);
  if (!u) {
    u = URL.createObjectURL(m.blob);
    urls.set(m.localId, u);
  }
  return u;
};
onBeforeUnmount(() => urls.forEach((u) => URL.revokeObjectURL(u)));

const parishName = computed(() => props.parishes.find((p) => p.id === props.fields.parish)?.name ?? '');
const typeName = computed(() => props.types.find((x) => x.id === props.fields.heritage_type)?.name ?? '');
const categoryName = computed(() => props.categories.find((x) => x.id === props.fields.heritage_category)?.name ?? '');
const coords = computed(() => {
  const [lng, lat] = props.fields.location.coordinates as [number, number];
  return `${lat.toFixed(5)}, ${lng.toFixed(5)}`;
});
const hasDetails = computed(
  () =>
    !!props.fields.historical_period ||
    !!props.fields.external_registry_url ||
    props.fields.tags.length > 0 ||
    !!props.fields.suggested_category.trim(),
);
const counts = computed(() => {
  const by = { image: 0, audio: 0, video: 0 } as Record<string, number>;
  props.media.forEach((m) => (by[m.kind] = (by[m.kind] ?? 0) + 1));
  return Object.entries(by)
    .filter(([, n]) => n)
    .map(([k, n]) => `${n} × ${t(`contribution.quick.capture.kinds.${k}`)}`)
    .join(' · ');
});

const editButton = 'min-h-11 px-3 text-sm font-medium text-primary-700 underline hover:text-primary-900';
</script>

<template>
  <div class="space-y-4">
    <p class="text-sm text-gray-700">{{ t('contribution.quick.review.intro') }}</p>

    <section class="rounded-xl border border-gray-200 p-4">
      <div class="flex items-center justify-between gap-2">
        <h3 class="font-semibold text-gray-900">{{ t('contribution.quick.review.media') }}</h3>
        <button type="button" :class="editButton" :aria-label="t('contribution.quick.review.editStep', { step: t('contribution.quick.steps.capture') })" @click="emit('edit', 'capture')">
          {{ t('contribution.quick.review.edit') }}
        </button>
      </div>
      <p v-if="!media.length" class="text-sm text-gray-600 mt-1">{{ t('contribution.quick.review.noMedia') }}</p>
      <template v-else>
        <p class="text-sm text-gray-700 mt-1">{{ counts }}</p>
        <ul class="mt-2 flex gap-2 overflow-x-auto">
          <li v-for="m in media.filter((x) => x.kind === 'image')" :key="m.localId" class="shrink-0">
            <img :src="thumb(m)" :alt="m.altText?.trim() || m.name" class="h-16 w-16 rounded-lg object-cover bg-gray-100" />
          </li>
        </ul>
      </template>
    </section>

    <section class="rounded-xl border border-gray-200 p-4">
      <div class="flex items-center justify-between gap-2">
        <h3 class="font-semibold text-gray-900">{{ t('contribution.quick.review.location') }}</h3>
        <button type="button" :class="editButton" :aria-label="t('contribution.quick.review.editStep', { step: t('contribution.quick.steps.where') })" @click="emit('edit', 'where')">
          {{ t('contribution.quick.review.edit') }}
        </button>
      </div>
      <dl class="mt-1 text-sm space-y-1">
        <div v-if="parishName" class="flex gap-2"><dt class="text-gray-500">{{ t('contribution.quick.review.parish') }}:</dt><dd class="text-gray-900">{{ parishName }}</dd></div>
        <div v-if="fields.address" class="flex gap-2"><dt class="sr-only">{{ t('contribution.quick.where.address') }}</dt><dd class="text-gray-900">{{ fields.address }}</dd></div>
        <div class="flex gap-2"><dt class="sr-only">{{ t('contribution.quick.where.mapLabel') }}</dt><dd class="text-gray-600 font-mono text-xs">{{ coords }}</dd></div>
      </dl>
    </section>

    <section class="rounded-xl border border-gray-200 p-4">
      <div class="flex items-center justify-between gap-2">
        <h3 class="font-semibold text-gray-900">{{ fields.title }}</h3>
        <button type="button" :class="editButton" :aria-label="t('contribution.quick.review.editStep', { step: t('contribution.quick.steps.what') })" @click="emit('edit', 'what')">
          {{ t('contribution.quick.review.edit') }}
        </button>
      </div>
      <p class="text-xs text-gray-500 mt-0.5">{{ typeName }} / {{ categoryName }}</p>
      <p class="text-sm text-gray-800 mt-2 whitespace-pre-line">{{ fields.description }}</p>
      <dl v-if="hasDetails" class="mt-3 text-sm space-y-1 border-t border-gray-100 pt-2">
        <div v-if="fields.historical_period" class="flex gap-2">
          <dt class="text-gray-500">{{ t('contribution.step4.fields.historicalPeriod') }}:</dt>
          <dd>{{ t(`periods.${fields.historical_period.replace(/-/g, '_')}`) }}</dd>
        </div>
        <div v-if="fields.external_registry_url" class="flex gap-2 min-w-0">
          <dt class="text-gray-500 shrink-0">{{ t('contribution.quick.ai.fields.external_registry_url') }}:</dt>
          <dd class="truncate">{{ fields.external_registry_url }}</dd>
        </div>
        <div v-if="fields.tags.length" class="flex gap-2 flex-wrap">
          <dt class="text-gray-500">{{ t('contribution.step4.fields.tags') }}:</dt>
          <dd>{{ fields.tags.join(', ') }}</dd>
        </div>
        <div v-if="fields.suggested_category.trim()" class="flex gap-2">
          <dt class="text-gray-500">{{ t('contribution.step2.suggestCategory.label') }}:</dt>
          <dd>{{ fields.suggested_category }}</dd>
        </div>
      </dl>
    </section>
  </div>
</template>
