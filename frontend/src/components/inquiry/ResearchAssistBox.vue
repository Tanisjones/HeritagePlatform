<script setup lang="ts">
/**
 * "Pregúntale a la IA" — POST /ai/assist/research-visualization/: the
 * research question → a validated spec over PUBLIC data, already run, so
 * what is previewed is real data. "Guardar" hands the proposal to the
 * builder (prefilled, marked AI-assisted) instead of saving blindly.
 */
import { ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { inquiryAiService } from '@/services/inquiry'
import { useAiError } from '@/composables/useAiError'
import type { InquirySpec, ResearchAssistResponse } from '@/types/inquiry'
import AiActionButton from '@/components/common/AiActionButton.vue'
import AiBadge from '@/components/ai/AiBadge.vue'
import AppButton from '@/components/common/AppButton.vue'
import VizRenderer from './VizRenderer.vue'

const props = defineProps<{ question: string; citySlug?: string | null }>()
const emit = defineEmits<{ use: [proposal: { spec: InquirySpec; title: string; rationale: string; aiToken: string | null }] }>()

const { t, locale } = useI18n()
const { applyAIError } = useAiError()
const uid = useId()

const text = ref(props.question)
const loading = ref(false)
const error = ref('')
const result = ref<ResearchAssistResponse | null>(null)

async function ask() {
  const q = text.value.trim()
  if (q.length < 5) {
    error.value = t('inquiry.ai.tooShort')
    return
  }
  loading.value = true
  error.value = ''
  result.value = null
  try {
    result.value = await inquiryAiService.researchVisualization(q.slice(0, 1000), locale.value, props.citySlug)
  } catch (err) {
    applyAIError(err, error)
  } finally {
    loading.value = false
  }
}

function use() {
  const r = result.value
  if (!r?.spec) return
  emit('use', { spec: r.spec, title: r.title, rationale: r.rationale, aiToken: r.ai_token ?? null })
}
</script>

<template>
  <section class="rounded-xl border border-violet-200 bg-violet-50/50 p-4 space-y-3" :aria-labelledby="`${uid}-h`" data-testid="research-assist">
    <div class="flex flex-wrap items-center gap-2">
      <h3 :id="`${uid}-h`" class="text-base font-semibold text-gray-900">{{ t('inquiry.ai.askTitle') }}</h3>
      <AiBadge size="xs" />
    </div>
    <p class="text-sm text-gray-700">{{ t('inquiry.ai.askHelp') }}</p>
    <label :for="`${uid}-q`" class="sr-only">{{ t('inquiry.ai.questionLabel') }}</label>
    <textarea :id="`${uid}-q`" v-model="text" rows="2" maxlength="1000" class="w-full px-3 py-2 border border-gray-300 rounded-lg bg-white"></textarea>
    <AiActionButton
      :label="t('inquiry.ai.ask')"
      :loading-label="t('inquiry.ai.asking')"
      :loading="loading"
      :available="true"
      :error="error || null"
      @click="ask"
    />

    <div aria-live="polite">
      <div v-if="result" class="rounded-lg border border-gray-200 bg-white p-3 space-y-3" data-testid="assist-result">
        <div class="flex flex-wrap items-center gap-2">
          <AiBadge />
          <h4 v-if="result.title" class="font-semibold text-gray-900">{{ result.title }}</h4>
        </div>
        <p v-if="result.rationale" class="text-sm text-gray-700 whitespace-pre-line">{{ result.rationale }}</p>
        <p v-if="!result.spec" class="text-sm text-gray-600">{{ t('inquiry.ai.noSpec') }}</p>
        <template v-else>
          <VizRenderer :spec="result.spec" :data="result.data" :title="result.title" :city-slug="props.citySlug" />
          <p class="text-xs text-gray-600">{{ t('inquiry.ai.verifyHint') }}</p>
          <div class="flex justify-end">
            <AppButton @click="use">{{ t('inquiry.ai.useProposal') }}</AppButton>
          </div>
        </template>
      </div>
    </div>
  </section>
</template>
