<script setup lang="ts">
/**
 * V3 Fase 1B — "Mis tareas" (route: /mis-tareas). The list itself is
 * MyAssignmentsCard, so the account hub can embed it as well.
 */
import { useI18n } from 'vue-i18n'
import MyAssignmentsCard from '@/components/learning/MyAssignmentsCard.vue'

const { t } = useI18n()
</script>

<template>
  <div class="max-w-2xl mx-auto px-4 py-6 sm:py-8">
    <h1 class="text-2xl sm:text-3xl font-display font-bold text-gray-900">{{ t('learning.myAssignments.title') }}</h1>
    <p class="mt-1 mb-5 text-gray-600">{{ t('learning.myAssignments.subtitle') }}</p>
    <MyAssignmentsCard />
  </div>
</template>
