<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { intlLocale } from '@/i18n/locale'
import { parsePolicyDate, usePrivacyPolicy } from '@/services/privacy'
import SafeMarkdown from '@/components/common/SafeMarkdown.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'

/**
 * /privacidad — the platform's privacy policy (RGPD + LOPDP Ecuador). The text
 * comes from the server (GET /legal/privacy/, Spanish) and is rendered with
 * SafeMarkdown (no v-html).
 */
const { t, locale } = useI18n()
const { policy, error, loading, load } = usePrivacyPolicy()
onMounted(() => void load())

const updated = computed(() => {
  const raw = policy.value?.updated_at
  if (!raw) return ''
  const d = parsePolicyDate(raw)
  return d ? d.toLocaleDateString(intlLocale(locale.value), { dateStyle: 'long' }) : raw
})
const controllerName = computed(() => policy.value?.controller?.name?.trim() || '')
const contactEmail = computed(() => policy.value?.controller?.contact_email?.trim() || '')
const mailto = computed(() => (contactEmail.value ? `mailto:${contactEmail.value}` : ''))
</script>

<template>
  <div class="container mx-auto max-w-3xl px-4 py-8">
    <h1 class="text-3xl font-display font-bold text-gray-900">{{ t('privacy.page.title') }}</h1>

    <div v-if="loading && !policy" class="flex justify-center py-12" role="status">
      <BaseSpinner class="h-8 w-8 text-primary-600" />
      <span class="sr-only">{{ t('common.loading') }}</span>
    </div>

    <div v-else-if="error && !policy" class="mt-6 rounded-lg bg-red-50 p-4 text-red-800" role="alert">
      <p>{{ t('privacy.page.error') }}</p>
      <button type="button" class="mt-2 min-h-11 px-4 rounded-lg border border-red-300 bg-white font-medium" @click="load(true)">
        {{ t('common.retry') }}
      </button>
    </div>

    <template v-else-if="policy">
      <p class="mt-2 text-sm text-gray-600" data-testid="privacy-meta">
        {{ t('privacy.page.version', { version: policy.version, date: updated }) }}
      </p>
      <!-- No "Responsable del tratamiento: ." with an empty name: a neutral line instead. -->
      <p class="mt-1 text-sm text-gray-700" data-testid="privacy-controller">
        <template v-if="controllerName">{{ t('privacy.page.controller', { name: controllerName }) }}</template>
        <template v-else-if="contactEmail">{{ t('privacy.page.contactOnly') }}</template>
        <template v-else>{{ t('privacy.page.controllerMissing') }}</template>
        <a v-if="mailto" :href="mailto" class="inline-block py-1 font-medium text-primary-700 underline">{{ contactEmail }}</a>
      </p>

      <nav v-if="policy.sections.length > 2" class="mt-6 rounded-xl border border-gray-200 bg-white p-4" :aria-label="t('privacy.page.toc')">
        <h2 class="text-base font-sans font-semibold text-gray-900">{{ t('privacy.page.toc') }}</h2>
        <ol class="mt-2 list-decimal pl-5 space-y-1 text-sm">
          <li v-for="s in policy.sections" :key="s.id">
            <a :href="`#privacidad-${s.id}`" class="inline-block py-1 text-primary-700 underline">{{ s.title }}</a>
          </li>
        </ol>
      </nav>

      <section
        v-for="s in policy.sections"
        :id="`privacidad-${s.id}`"
        :key="s.id"
        class="mt-8 scroll-mt-20"
        :aria-labelledby="`privacidad-${s.id}-title`"
      >
        <h2 :id="`privacidad-${s.id}-title`" class="text-xl font-display font-bold text-gray-900">{{ s.title }}</h2>
        <SafeMarkdown class="mt-3" :source="s.body_markdown" />
      </section>

      <p class="mt-10 text-sm text-gray-600">
        {{ t('privacy.page.rightsHint') }}
        <RouterLink to="/dashboard/profile" class="inline-block py-1 font-medium text-primary-700 underline">{{ t('privacy.page.rightsLink') }}</RouterLink>
      </p>
    </template>
  </div>
</template>
