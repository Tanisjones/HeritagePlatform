<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { LICENSE_OPTIONS } from '@/utils/licenses'

/** /licencias — how contributed content may be reused, and its licences. */
const { t } = useI18n()
const label = (o: (typeof LICENSE_OPTIONS)[number]) => ('labelKey' in o ? t(o.labelKey) : o.label)
</script>

<template>
  <div class="container mx-auto max-w-3xl px-4 py-8">
    <h1 class="text-3xl font-display font-bold text-gray-900">{{ t('legal.licenses.title') }}</h1>
    <p class="mt-3 text-gray-800">{{ t('legal.licenses.intro') }}</p>

    <section class="mt-8" aria-labelledby="lic-content">
      <h2 id="lic-content" class="text-xl font-display font-bold text-gray-900">{{ t('legal.licenses.contentTitle') }}</h2>
      <p class="mt-2 text-gray-800">{{ t('legal.licenses.content') }}</p>
      <ul class="mt-4 divide-y divide-gray-100 rounded-xl border border-gray-200 bg-white" data-testid="license-list">
        <li v-for="o in LICENSE_OPTIONS" :key="o.value" class="flex flex-wrap items-center justify-between gap-2 px-4 py-2">
          <span class="font-medium text-gray-900">{{ label(o) }}</span>
          <a
            v-if="o.url"
            :href="o.url"
            target="_blank"
            rel="noopener noreferrer"
            class="inline-flex items-center min-h-11 text-sm text-primary-700 underline"
          >{{ t('legal.licenses.readLicense') }}<span class="sr-only"> {{ label(o) }} {{ t('legal.newWindow') }}</span></a>
          <span v-else class="text-sm text-gray-600">{{ t('legal.licenses.noReuse') }}</span>
        </li>
      </ul>
    </section>

    <section class="mt-8" aria-labelledby="lic-attrib">
      <h2 id="lic-attrib" class="text-xl font-display font-bold text-gray-900">{{ t('legal.licenses.attributionTitle') }}</h2>
      <p class="mt-2 text-gray-800">{{ t('legal.licenses.attribution') }}</p>
    </section>

    <section class="mt-8" aria-labelledby="lic-maps">
      <h2 id="lic-maps" class="text-xl font-display font-bold text-gray-900">{{ t('legal.licenses.mapsTitle') }}</h2>
      <p class="mt-2 text-gray-800">
        {{ t('legal.licenses.maps') }}
        <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer" class="inline-block py-1 font-medium text-primary-700 underline">OpenStreetMap<span class="sr-only"> {{ t('legal.newWindow') }}</span></a>
      </p>
    </section>
  </div>
</template>
