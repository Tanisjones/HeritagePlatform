<script setup lang="ts">
/**
 * OutboxPanel — "Pendiente de enviar": the contributions stored on this
 * device that haven't reached the server yet (offline, or the session
 * expired). Shown on the contribute page and in "Mis contribuciones".
 * Renders nothing when the outbox is empty.
 */
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useRoute } from 'vue-router';
import { useOnline } from '@vueuse/core';
import { useOutboxStore } from '@/stores/outbox';
import { useConfirm } from '@/composables/useDialogs';
import BaseSpinner from '@/components/common/BaseSpinner.vue';
import AltTextField from '@/components/common/AltTextField.vue';
import { isAltTextValid } from '@/utils/altText';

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
  needs_alt: 'bg-orange-100 text-orange-900',
  failed: 'bg-red-100 text-red-800',
};

// --- needs_alt: write the missing alt text here, then send ------------------
// Entries queued before alt text was required are never uploaded without it.
const altDrafts = reactive<Record<string, string>>({});
const altShowErrors = reactive<Record<string, boolean>>({});
const previews = reactive<Record<string, string>>({});
const altKey = (entryId: string, localId: string) => `${entryId}:${localId}`;

watch(
  () => outbox.entries.flatMap((e) => e.missingAlt.map((m) => altKey(e.id, m.localId))).join('|'),
  async () => {
    for (const entry of outbox.entries) {
      for (const m of entry.missingAlt) {
        const key = altKey(entry.id, m.localId);
        if (previews[key]) continue;
        const url = await outbox.previewUrl(entry.id, m.localId);
        if (url) previews[key] = url;
      }
    }
  },
  { immediate: true },
);
onBeforeUnmount(() => {
  for (const url of Object.values(previews)) URL.revokeObjectURL?.(url);
});

async function saveAlts(entryId: string, missing: { localId: string }[]) {
  const alts: Record<string, string> = {};
  for (const m of missing) alts[m.localId] = altDrafts[altKey(entryId, m.localId)] ?? '';
  if (!Object.values(alts).every((a) => isAltTextValid(a))) {
    altShowErrors[entryId] = true;
    return;
  }
  altShowErrors[entryId] = false;
  await outbox.setAltTexts(entryId, alts);
}

// --- anonymous drafts found while signed in: ask, never attribute silently --
async function claim(id: string) {
  await outbox.claim(id);
}
</script>

<template>
  <div>
  <section
    v-if="outbox.unclaimed.length"
    class="rounded-xl border border-gray-300 bg-gray-50 p-4 mb-6"
    aria-labelledby="outbox-unclaimed-title"
    data-testid="outbox-unclaimed"
  >
    <h2 id="outbox-unclaimed-title" class="text-base font-semibold text-gray-900">{{ t('contribution.outbox.unclaimed.title') }}</h2>
    <p class="text-sm text-gray-700 mt-1">{{ t('contribution.outbox.unclaimed.help') }}</p>
    <ul class="mt-3 space-y-2">
      <li v-for="entry in outbox.unclaimed" :key="entry.id" class="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-white px-3 py-2">
        <div class="min-w-0">
          <p class="text-sm font-medium text-gray-900 truncate">{{ entry.title || t('contribution.outbox.untitled') }}</p>
          <p class="text-xs text-gray-600">{{ when(entry.createdAt) }} · {{ t('contribution.outbox.files', entry.mediaCount) }}</p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <button
            type="button"
            class="min-h-11 px-3 rounded-lg border border-primary-300 bg-white text-sm font-medium text-primary-800 hover:bg-primary-50 disabled:opacity-50"
            :disabled="outbox.replaying"
            data-testid="outbox-claim"
            @click="claim(entry.id)"
          >
            {{ t('contribution.outbox.unclaimed.claim') }}
          </button>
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
    <p v-if="outbox.needsAltCount" class="text-sm text-orange-900 mt-1" data-testid="outbox-needs-alt">{{ t('contribution.outbox.needsAlt') }}</p>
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
        <form
          v-if="entry.status === 'needs_alt' && entry.missingAlt.length"
          class="basis-full mt-2 space-y-3 border-t border-amber-200 pt-3"
          novalidate
          data-testid="outbox-alt-form"
          @submit.prevent="saveAlts(entry.id, entry.missingAlt)"
        >
          <div v-for="(m, i) in entry.missingAlt" :key="m.localId" class="flex gap-3 items-start">
            <img
              v-if="previews[altKey(entry.id, m.localId)]"
              :src="previews[altKey(entry.id, m.localId)]"
              :alt="t('a11y.altText.preview', { n: i + 1 })"
              class="h-16 w-16 shrink-0 rounded-lg object-cover bg-gray-100"
            />
            <AltTextField
              v-model="altDrafts[altKey(entry.id, m.localId)]"
              class="flex-1"
              compact
              :subject="t('a11y.altText.photoN', { n: i + 1 })"
              :show-error="!!altShowErrors[entry.id]"
            />
          </div>
          <button
            type="submit"
            class="min-h-11 px-4 rounded-lg bg-amber-700 text-white text-sm font-semibold hover:bg-amber-800 disabled:opacity-50"
            :disabled="outbox.replaying"
          >
            {{ t('contribution.outbox.saveAlt') }}
          </button>
        </form>
      </li>
    </ul>
  </section>
  <!-- Outside the v-if so it survives the panel disappearing after a replay. -->
  <p class="sr-only" aria-live="polite">{{ announcement }}</p>
  </div>
</template>
