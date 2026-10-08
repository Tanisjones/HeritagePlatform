<script setup lang="ts">
/**
 * OutboxPanel — "Pendiente de enviar": the contributions stored on this
 * device that haven't reached the server yet (offline, or the session
 * expired). Shown on the contribute page and in "Mis contribuciones".
 * Renders nothing when the outbox is empty.
 */
import { computed, onMounted, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useRoute } from 'vue-router';
import { useOnline } from '@vueuse/core';
import { useOutboxStore } from '@/stores/outbox';
import { useConfirm } from '@/composables/useDialogs';
import BaseSpinner from '@/components/common/BaseSpinner.vue';

const { t, locale } = useI18n();
const when = (ms: number) => new Date(ms).toLocaleString(String(locale.value), { dateStyle: 'short', timeStyle: 'short' });
const route = useRoute();
const outbox = useOutboxStore();
const online = useOnline();
const { confirm } = useConfirm();

const announcement = ref('');

onMounted(() => {
  outbox.init();
  void outbox.refresh();
});

// Tell screen readers (and everyone) when a replay delivered something.
watch(
  () => outbox.lastReport,
  (report) => {
    if (report?.sent) announcement.value = t('contribution.outbox.sent', report.sent);
  },
);

const loginTarget = computed(() => ({ path: '/login', query: { redirect: route?.fullPath || '/' } }));

const sendNow = () => outbox.replay({ includeFailed: true });

async function discard(id: string, title: string) {
  const ok = await confirm({
    message: t('contribution.outbox.discardConfirm', { title: title || t('contribution.outbox.untitled') }),
    danger: true,
    confirmLabel: t('contribution.outbox.discard'),
  });
  if (ok) await outbox.remove(id);
}

const statusClass: Record<string, string> = {
  pending: 'bg-amber-100 text-amber-900',
  sending: 'bg-primary-100 text-primary-900',
  needs_auth: 'bg-orange-100 text-orange-900',
  failed: 'bg-red-100 text-red-800',
};
</script>

<template>
  <div>
  <section
    v-if="outbox.count"
    class="rounded-xl border border-amber-300 bg-amber-50 p-4 mb-6"
    aria-labelledby="outbox-title"
  >
    <div class="flex flex-wrap items-center justify-between gap-3">
      <h2 id="outbox-title" class="text-base font-semibold text-amber-950 flex items-center gap-2">
        {{ t('contribution.outbox.title') }}
        <span class="inline-flex min-w-6 h-6 px-2 items-center justify-center rounded-full bg-amber-600 text-white text-xs font-bold">
          {{ outbox.count }}
        </span>
      </h2>
      <button
        type="button"
        class="min-h-11 px-4 rounded-lg bg-amber-700 text-white font-semibold hover:bg-amber-800 disabled:opacity-50 inline-flex items-center gap-2"
        :disabled="!online || outbox.replaying"
        @click="sendNow"
      >
        <BaseSpinner v-if="outbox.replaying" class="h-4 w-4" />
        {{ outbox.replaying ? t('contribution.outbox.sending') : t('contribution.outbox.retry') }}
      </button>
    </div>

    <p class="text-sm text-amber-900 mt-2">{{ t('contribution.outbox.banner', outbox.count) }}</p>
    <p v-if="!online" class="text-sm text-amber-900 mt-1">{{ t('contribution.outbox.offline') }}</p>
    <p v-if="outbox.needsAuth" class="text-sm text-orange-900 mt-1">
      {{ t('contribution.outbox.needsAuth') }}
      <router-link :to="loginTarget" class="font-semibold underline">{{ t('contribution.quick.success.login') }}</router-link>
    </p>
    <p v-if="!outbox.persistent" class="text-xs text-amber-900 mt-1">{{ t('contribution.outbox.notPersistent') }}</p>

    <ul class="mt-3 space-y-2">
      <li
        v-for="entry in outbox.entries"
        :key="entry.id"
        class="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-white/70 px-3 py-2"
      >
        <div class="min-w-0">
          <p class="text-sm font-medium text-gray-900 truncate">{{ entry.title || t('contribution.outbox.untitled') }}</p>
          <p class="text-xs text-gray-600">
            {{ when(entry.createdAt) }} · {{ t('contribution.outbox.files', entry.mediaCount) }}
          </p>
          <p v-if="entry.status === 'failed' && entry.lastError" class="text-xs text-red-700 mt-0.5">{{ entry.lastError }}</p>
        </div>
        <div class="flex items-center gap-2">
          <span class="text-xs font-medium rounded-full px-2 py-0.5" :class="statusClass[entry.status]">
            {{ t(`contribution.outbox.status.${entry.status}`) }}
          </span>
          <button
            type="button"
            class="min-h-11 px-3 text-sm font-medium text-red-700 hover:text-red-900 underline disabled:opacity-50"
            :disabled="outbox.replaying"
            @click="discard(entry.id, entry.title)"
          >
            {{ t('contribution.outbox.discard') }}
          </button>
        </div>
      </li>
    </ul>
  </section>
  <!-- Outside the v-if so it survives the panel disappearing after a replay. -->
  <p class="sr-only" aria-live="polite">{{ announcement }}</p>
  </div>
</template>
