<script setup lang="ts">
/** "Interpretar" — an AI reading of a saved visualization, with caveats. */
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { inquiryAiService } from '@/services/inquiry'
import { useAiError } from '@/composables/useAiError'
import type { InterpretResponse } from '@/types/inquiry'
import AiActionButton from '@/components/common/AiActionButton.vue'
import AiBadge from '@/components/ai/AiBadge.vue'

const props = defineProps<{ visualizationId: string }>()
const { t, locale } = useI18n()
const { applyAIError } = useAiError()

const loading = ref(false)
const error = ref('')
const result = ref<InterpretResponse | null>(null)

async function interpret() {
  loading.value = true
  error.value = ''
  try {
    result.value = await inquiryAiService.interpretVisualization(props.visualizationId, locale.value)
  } catch (err) {
    applyAIError(err, error)
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="space-y-2" data-testid="viz-interpret">
    <AiActionButton
      v-if="!result"
      :label="t('inquiry.ai.interpret')"
      :loading-label="t('inquiry.ai.interpreting')"
      :loading="loading"
      :available="true"
      :error="error || null"
      @click="interpret"
    />
    <div aria-live="polite">
      <div v-if="result" class="rounded-lg border border-violet-200 bg-violet-50/60 p-3 space-y-2">
        <div class="flex items-center gap-2">
          <AiBadge />
          <span class="text-sm font-semibold text-gray-900">{{ t('inquiry.ai.reading') }}</span>
        </div>
        <p class="text-sm text-gray-800 whitespace-pre-line">{{ result.reading }}</p>
        <div v-if="result.caveats.length">
          <p class="text-sm font-medium text-gray-800">{{ t('inquiry.ai.caveats') }}</p>
          <ul class="list-disc pl-5 text-sm text-gray-700 space-y-0.5">
            <li v-for="(c, i) in result.caveats" :key="i">{{ c }}</li>
          </ul>
        </div>
        <p class="text-xs text-gray-600">{{ t('inquiry.ai.interpretHint') }}</p>
      </div>
    </div>
  </div>
</template>
