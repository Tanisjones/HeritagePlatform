<script setup lang="ts">
/**
 * VizChart — the ECharts surface of VizRenderer. ECharts is loaded lazily
 * (dynamic import of utils/echartsSetup → its own chunk), resized with the
 * container, and disposed on unmount.
 */
import { onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { ChartBuild } from '@/utils/inquiryViz'
import BaseSpinner from '@/components/common/BaseSpinner.vue'

const props = defineProps<{
  build: ChartBuild
  /** Accessible name of the chart image (the table below has the data). */
  label: string
}>()

const emit = defineEmits<{ nodeClick: [id: string] }>()
const { t } = useI18n()

const el = ref<HTMLDivElement | null>(null)
const loading = ref(true)
const failed = ref(false)

interface ChartInstance {
  setOption: (option: Record<string, unknown>, notMerge?: boolean) => void
  resize: () => void
  dispose: () => void
  on: (event: string, handler: (params: { dataType?: string; data?: { id?: string } }) => void) => void
}

const chart = shallowRef<ChartInstance | null>(null)
// Respect "reduce motion": no entry animation.
const reducedMotion =
  typeof window !== 'undefined' && typeof window.matchMedia === 'function'
    ? window.matchMedia('(prefers-reduced-motion: reduce)').matches
    : false
const withMotion = (option: Record<string, unknown>) => (reducedMotion ? { ...option, animation: false } : option)
let observer: ResizeObserver | null = null
let disposed = false

async function init() {
  try {
    const { echarts } = await import('@/utils/echartsSetup')
    if (disposed || !el.value) return
    const instance = echarts.init(el.value, undefined, { renderer: 'canvas' }) as unknown as ChartInstance
    chart.value = instance
    instance.setOption(withMotion(props.build.option), true)
    instance.on('click', (params) => {
      if (params?.dataType === 'node' && params.data?.id) emit('nodeClick', String(params.data.id))
    })
    if (typeof ResizeObserver !== 'undefined') {
      observer = new ResizeObserver(() => chart.value?.resize())
      observer.observe(el.value)
    }
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
}

watch(
  () => props.build,
  (build) => {
    chart.value?.setOption(withMotion(build.option), true)
    // The height changes with the rows: let the DOM update, then resize.
    requestAnimationFrame(() => chart.value?.resize())
  },
)

onMounted(init)

onBeforeUnmount(() => {
  disposed = true
  observer?.disconnect()
  observer = null
  chart.value?.dispose()
  chart.value = null
})
</script>

<template>
  <div class="relative w-full">
    <div
      ref="el"
      class="w-full"
      :style="{ height: `${props.build.height}px` }"
      role="img"
      :aria-label="props.label"
      data-testid="viz-echart"
    ></div>
    <div v-if="loading" class="absolute inset-0 flex items-center justify-center" role="status">
      <BaseSpinner class="h-8 w-8 text-primary-600" />
      <span class="sr-only">{{ t('inquiry.viz.loadingChart') }}</span>
    </div>
    <p v-if="failed" class="absolute inset-0 flex items-center justify-center text-sm text-gray-600 px-4 text-center">
      {{ t('inquiry.viz.chartFailed') }}
    </p>
  </div>
</template>
