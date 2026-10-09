<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { usePrivacyPolicy } from '@/services/privacy'

/**
 * /accesibilidad — accessibility statement (summary of frontend/ACCESSIBILITY.md):
 * target (WCAG 2.2 AA), what the platform does, known limitations and how to
 * report a barrier (the contact from the privacy policy, when available).
 */
const { t, tm, rt } = useI18n()
const { policy, load } = usePrivacyPolicy()
onMounted(() => void load())

const list = (key: string) => computed(() => (tm(key) as unknown[]).map((m) => rt(m as Parameters<typeof rt>[0])))
const measures = list('legal.accessibility.measures')
const limitations = list('legal.accessibility.limitations')
const contact = computed(() => policy.value?.controller?.contact_email?.trim() || '')
</script>

<template>
  <div class="container mx-auto max-w-3xl px-4 py-8">
    <h1 class="text-3xl font-display font-bold text-gray-900">{{ t('legal.accessibility.title') }}</h1>
    <p class="mt-3 text-gray-800">{{ t('legal.accessibility.intro') }}</p>

    <section class="mt-8" aria-labelledby="a11y-status">
      <h2 id="a11y-status" class="text-xl font-display font-bold text-gray-900">{{ t('legal.accessibility.statusTitle') }}</h2>
      <p class="mt-2 text-gray-800">{{ t('legal.accessibility.status') }}</p>
    </section>

    <section class="mt-8" aria-labelledby="a11y-measures">
      <h2 id="a11y-measures" class="text-xl font-display font-bold text-gray-900">{{ t('legal.accessibility.measuresTitle') }}</h2>
      <ul class="mt-2 list-disc pl-5 space-y-1 text-gray-800">
        <li v-for="(m, i) in measures" :key="i">{{ m }}</li>
      </ul>
    </section>

    <section class="mt-8" aria-labelledby="a11y-limits">
      <h2 id="a11y-limits" class="text-xl font-display font-bold text-gray-900">{{ t('legal.accessibility.limitationsTitle') }}</h2>
      <ul class="mt-2 list-disc pl-5 space-y-1 text-gray-800">
        <li v-for="(m, i) in limitations" :key="i">{{ m }}</li>
      </ul>
    </section>

    <section class="mt-8" aria-labelledby="a11y-contact">
      <h2 id="a11y-contact" class="text-xl font-display font-bold text-gray-900">{{ t('legal.accessibility.contactTitle') }}</h2>
      <p v-if="contact" class="mt-2 text-gray-800" data-testid="a11y-contact">
        {{ t('legal.accessibility.contact') }}
        <a :href="`mailto:${contact}`" class="inline-block py-1 font-medium text-primary-700 underline">{{ contact }}</a>
      </p>
      <!-- No address published yet: no dangling "write to us" without one. -->
      <p v-else class="mt-2 text-gray-800" data-testid="a11y-contact">{{ t('legal.accessibility.contactMissing') }}</p>
      <p class="mt-4 text-sm text-gray-600">{{ t('legal.accessibility.reviewed') }}</p>
    </section>
  </div>
</template>
