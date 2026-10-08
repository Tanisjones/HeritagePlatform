<script setup lang="ts">
/**
 * Shows a content licence: its name (linked to the licence deed when there is
 * one), an "open resource" hint for reusable licences, and the attribution.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { findLicense, isOpenLicense } from '@/utils/licenses'

const props = defineProps<{ license?: string | null; attribution?: string | null }>()
const { t } = useI18n()

const option = computed(() => findLicense(props.license))
const label = computed(() => {
  const o = option.value
  if (!o) return t('licenses.unspecified')
  return 'label' in o ? o.label : t(o.labelKey)
})
const open = computed(() => isOpenLicense(props.license))
</script>

<template>
  <p class="text-sm text-gray-600">
    <span>{{ t('licenses.label') }}: </span>
    <a
      v-if="option && option.url"
      :href="option.url"
      target="_blank"
      rel="noopener license"
      class="font-medium text-primary-700 underline hover:text-primary-800"
    >{{ label }}</a>
    <span v-else class="font-medium text-gray-900">{{ label }}</span>
    <span v-if="open" class="ml-2 inline-block rounded-full bg-secondary-100 px-2 py-0.5 text-xs text-secondary-800">
      {{ t('licenses.openResource') }}
    </span>
    <span v-if="attribution" class="block text-xs text-gray-500 mt-1">{{ attribution }}</span>
  </p>
</template>
