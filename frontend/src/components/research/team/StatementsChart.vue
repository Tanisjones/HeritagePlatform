<script setup lang="ts">
import { intlLocale } from '@/i18n/locale'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { fillDailySeries } from '@/utils/researchForms'

/**
 * Activity records per day over the last 30 days — plain SVG bars, no chart
 * library. The table underneath (visually hidden) is the accessible version.
 */
const props = defineProps<{ perDay: Array<{ day: string; n: number }> }>()
const { t, locale } = useI18n()

const series = computed(() => fillDailySeries(props.perDay, 30))
const max = computed(() => Math.max(1, ...series.value.map((d) => d.n)))
const total = computed(() => series.value.reduce((sum, d) => sum + d.n, 0))

const W = 300
const H = 80
const barW = W / 30

function label(day: string) {
  try {
    return new Date(`${day}T00:00:00Z`).toLocaleDateString(intlLocale(locale.value), {
      day: 'numeric', month: 'short', timeZone: 'UTC',
    })
  } catch {
    return day
  }
}
</script>

<template>
  <figure class="space-y-1">
    <svg :viewBox="`0 0 ${W} ${H}`" class="h-24 w-full" preserveAspectRatio="none" role="img" :aria-label="t('research.team.summary.chartLabel', { total })">
      <line :x1="0" :x2="W" :y1="H - 0.5" :y2="H - 0.5" stroke="#e5e7eb" stroke-width="1" />
      <rect
        v-for="(d, i) in series"
        :key="d.day"
        :x="i * barW + 1"
        :y="H - (d.n / max) * (H - 4)"
        :width="barW - 2"
        :height="(d.n / max) * (H - 4)"
        class="fill-primary-500"
      >
        <title>{{ label(d.day) }}: {{ d.n }}</title>
      </rect>
    </svg>
    <figcaption class="flex justify-between text-xs text-gray-500">
      <span>{{ label(series[0]!.day) }}</span>
      <span>{{ t('research.team.summary.chartMax', { n: max }) }}</span>
      <span>{{ label(series[series.length - 1]!.day) }}</span>
    </figcaption>
    <table class="sr-only">
      <caption>{{ t('research.team.summary.perDay') }}</caption>
      <tbody>
        <tr v-for="d in series.filter((s) => s.n > 0)" :key="d.day"><th scope="row">{{ label(d.day) }}</th><td>{{ d.n }}</td></tr>
      </tbody>
    </table>
  </figure>
</template>
