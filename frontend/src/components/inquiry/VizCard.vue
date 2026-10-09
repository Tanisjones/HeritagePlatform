<script setup lang="ts">
/**
 * VizCard — a saved visualization: title, provenance badges, the live chart
 * (VizRenderer fetches /data/), its reading, and the owner/AI actions
 * (make public, approve study publication, embed code, interpret, delete).
 */
import { computed, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { visualizationService } from '@/services/inquiry'
import { useInquiryAi } from '@/composables/useInquiryAi'
import { useResearchRole } from '@/composables/useResearchRole'
import { useConfirm, useToast } from '@/composables/useDialogs'
import { extractApiError } from '@/utils/apiError'
import type { Visualization } from '@/types/inquiry'
import VizRenderer from './VizRenderer.vue'
import VizInterpretPanel from './VizInterpretPanel.vue'
import AiBadge from '@/components/ai/AiBadge.vue'
import AppButton from '@/components/common/AppButton.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'

const props = defineProps<{ visualization: Visualization; headingLevel?: 2 | 3 }>()
const emit = defineEmits<{ changed: [visualization: Visualization]; removed: [id: string] }>()

const { t } = useI18n()
const uid = useId()
const ai = useInquiryAi()
const { canSeeTeamArea } = useResearchRole()
const toast = useToast()
const { confirm } = useConfirm()

const viz = computed(() => props.visualization)
const busy = ref(false)
const actionError = ref<string | null>(null)
const showInterpret = ref(false)

const embedUrl = computed(() => `${window.location.origin}/embed/viz/${viz.value.id}`)
const embedCode = computed(
  () => `<iframe src="${embedUrl.value}" title="${viz.value.title.replace(/"/g, '&quot;')}" width="100%" height="520" style="border:0" loading="lazy"></iframe>`,
)

async function act(fn: () => Promise<Visualization | void>, fallback: string) {
  busy.value = true
  actionError.value = null
  try {
    const out = await fn()
    if (out) emit('changed', out)
  } catch (err) {
    actionError.value = extractApiError(err, fallback)
  } finally {
    busy.value = false
  }
}

const makePublic = () => act(() => visualizationService.update(viz.value.id, { visibility: 'public' }), t('inquiry.viz.updateError'))
const approve = () => act(() => visualizationService.approvePublication(viz.value.id), t('inquiry.viz.approveError'))

async function remove() {
  if (!(await confirm({ message: t('inquiry.viz.confirmDelete'), danger: true }))) return
  await act(async () => {
    await visualizationService.remove(viz.value.id)
    emit('removed', viz.value.id)
  }, t('inquiry.viz.deleteError'))
}

async function copyEmbed() {
  try {
    await navigator.clipboard.writeText(embedCode.value)
    toast.success(t('inquiry.viz.embedCopied'))
  } catch {
    toast.error(t('inquiry.viz.embedCopyFailed'))
  }
}
</script>

<template>
  <article class="rounded-xl border border-gray-200 bg-white p-4 sm:p-5 space-y-3 min-w-0" :aria-labelledby="`${uid}-t`" data-testid="viz-card">
    <header class="space-y-1">
      <div class="flex flex-wrap items-center gap-2 text-xs">
        <span class="rounded-full bg-gray-100 px-2 py-0.5 text-gray-700">{{ t(`inquiry.visibility.${viz.visibility}`) }}</span>
        <AiBadge v-if="viz.ai_assisted" size="xs" />
        <span v-if="viz.is_study_data" class="rounded-full px-2 py-0.5" :class="viz.publication_approved ? 'bg-green-100 text-green-800' : 'bg-amber-100 text-amber-900'">
          {{ viz.publication_approved ? t('inquiry.viz.studyApproved') : t('inquiry.viz.studyPending') }}
        </span>
      </div>
      <component :is="props.headingLevel === 2 ? 'h2' : 'h3'" :id="`${uid}-t`" class="text-lg font-semibold text-gray-900">{{ viz.title }}</component>
      <p class="text-xs text-gray-500">{{ t('inquiry.byAuthor', { name: viz.author.name }) }}</p>
    </header>

    <VizRenderer :visualization-id="viz.id" :title="viz.title" :city-slug="viz.city" />

    <p v-if="viz.description" class="text-sm text-gray-800 whitespace-pre-line">{{ viz.description }}</p>

    <ErrorBanner :message="actionError" :retryable="false" dense />

    <div class="flex flex-wrap gap-2">
      <AppButton v-if="viz.is_mine && viz.visibility !== 'public'" size="sm" variant="secondary" :loading="busy" @click="makePublic">
        {{ t('inquiry.viz.makePublic') }}
      </AppButton>
      <AppButton v-if="viz.is_study_data && !viz.publication_approved && canSeeTeamArea" size="sm" variant="secondary" :loading="busy" @click="approve">
        {{ t('inquiry.viz.approve') }}
      </AppButton>
      <AppButton v-if="ai.show.value && !showInterpret" size="sm" variant="ghost" @click="showInterpret = true">
        {{ t('inquiry.ai.interpret') }}
      </AppButton>
      <AppButton v-if="viz.is_mine" size="sm" variant="ghost" :disabled="busy" @click="remove">{{ t('common.delete') }}</AppButton>
    </div>

    <VizInterpretPanel v-if="showInterpret" :visualization-id="viz.id" />

    <details v-if="viz.visibility === 'public' && (!viz.is_study_data || viz.publication_approved)" class="text-sm">
      <summary class="cursor-pointer min-h-[44px] flex items-center text-primary-700 font-medium">{{ t('inquiry.viz.embed') }}</summary>
      <div class="space-y-2 pt-1">
        <label :for="`${uid}-embed`" class="block text-xs text-gray-600">{{ t('inquiry.viz.embedHelp') }}</label>
        <textarea :id="`${uid}-embed`" readonly rows="3" class="w-full px-3 py-2 border border-gray-300 rounded-lg font-mono text-xs bg-gray-50" :value="embedCode" @focus="($event.target as HTMLTextAreaElement).select()"></textarea>
        <AppButton size="sm" variant="ghost" @click="copyEmbed">{{ t('inquiry.viz.copyEmbed') }}</AppButton>
      </div>
    </details>
  </article>
</template>
