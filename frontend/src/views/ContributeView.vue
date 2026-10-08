<script setup lang="ts">
import { ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import ContributionForm from '@/components/contribution/ContributionForm.vue';
import QuickContributionFlow from '@/components/contribution/quick/QuickContributionFlow.vue';
import OutboxPanel from '@/components/contribution/quick/OutboxPanel.vue';
import { useCityPath } from '@/composables/useCityPath';

/**
 * Contribute page. Default = the phone-first quick flow (Fase 1); "modo
 * completo" keeps the original 6-step wizard (IEEE-LOM layer, PDFs, compact
 * one-page mode) for power users. The choice sticks per browser.
 * The route keeps `requiresConcreteCity` (router meta), so both modes always
 * file the contribution under a real city.
 */
type Mode = 'quick' | 'full';
const MODE_KEY = 'hp_contrib_mode';

const { t } = useI18n();
const { cityPath } = useCityPath();

const readMode = (): Mode => {
  try {
    return localStorage.getItem(MODE_KEY) === 'full' ? 'full' : 'quick';
  } catch {
    return 'quick';
  }
};
const mode = ref<Mode>(readMode());
watch(mode, (m) => {
  try {
    localStorage.setItem(MODE_KEY, m);
  } catch {
    // Private mode: the toggle still works for this visit.
  }
});
</script>

<template>
  <div class="container mx-auto px-4 py-6 sm:py-8 max-w-3xl">
    <div class="flex flex-wrap items-end justify-between gap-2 mb-5">
      <h1 class="text-2xl sm:text-3xl font-bold text-gray-900">{{ t('contribute.title') }}</h1>
      <button
        type="button"
        class="min-h-11 px-2 text-sm font-medium text-primary-700 hover:text-primary-900 underline"
        :aria-pressed="mode === 'full'"
        :title="mode === 'quick' ? t('contribute.modeFullHint') : undefined"
        @click="mode = mode === 'quick' ? 'full' : 'quick'"
      >
        {{ mode === 'quick' ? t('contribute.toFull') : t('contribute.toQuick') }}
      </button>
    </div>

    <OutboxPanel />

    <QuickContributionFlow v-if="mode === 'quick'" />
    <ContributionForm v-else />

    <p class="mt-8 text-sm text-gray-600 text-center">
      {{ t('contribute.routePrompt') }}
      <router-link :to="cityPath('/routes/new')" class="font-medium text-primary-700 underline hover:text-primary-900">
        {{ t('contribute.routeLink') }}
      </router-link>
    </p>
  </div>
</template>
