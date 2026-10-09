<script setup lang="ts">
/**
 * Owner actions on a data story: publish / unpublish (the 400 explains which
 * visualizations must be public first — offered as a one-click fix for the
 * author's own ones), and "Convertir en unidad" for education authors (the
 * server creates a DRAFT learning unit; we open it in the plan editor).
 */
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { storyService, visualizationService } from '@/services/inquiry'
import { useAuthStore } from '@/stores/auth'
import { extractApiError } from '@/utils/apiError'
import { errorMessages } from '@/utils/inquiryViz'
import type { DataStory } from '@/types/inquiry'
import AppButton from '@/components/common/AppButton.vue'

const props = defineProps<{ story: DataStory }>()
const emit = defineEmits<{ updated: [story: DataStory] }>()

const { t } = useI18n()
const router = useRouter()
const authStore = useAuthStore()

const busy = ref<'publish' | 'unpublish' | 'unit' | 'fix' | null>(null)
const error = ref<string[]>([])

const published = computed(() => props.story.status === 'published')
const canMakeUnit = computed(() => authStore.isEducationAuthor && published.value)

/** The author's own story visualizations that are not public yet. */
const fixable = computed(() =>
  props.story.blocks
    .filter((b) => b.type === 'viz')
    .map((b) => props.story.visualizations?.[(b as { visualization: string }).visualization])
    .filter((v, i, all) => !!v && v.is_mine && v.visibility !== 'public' && all.indexOf(v) === i),
)

function fail(err: unknown, fallback: string, lead?: string) {
  const body = (err as { response?: { status?: number; data?: unknown } })?.response
  const msgs = body?.status === 400 ? errorMessages(body.data) : []
  error.value = msgs.length ? [...(lead ? [lead] : []), ...msgs] : [extractApiError(err, fallback)]
}

async function publish() {
  busy.value = 'publish'
  error.value = []
  try {
    emit('updated', await storyService.publish(props.story.id))
  } catch (err) {
    fail(err, t('inquiry.story.publishError'), t('inquiry.story.publishBlocked'))
  } finally {
    busy.value = null
  }
}

async function unpublish() {
  busy.value = 'unpublish'
  error.value = []
  try {
    emit('updated', await storyService.unpublish(props.story.id))
  } catch (err) {
    fail(err, t('inquiry.story.unpublishError'))
  } finally {
    busy.value = null
  }
}

async function makeVizPublic() {
  busy.value = 'fix'
  error.value = []
  try {
    for (const v of fixable.value) await visualizationService.update(v!.id, { visibility: 'public' })
    emit('updated', await storyService.get(props.story.id))
  } catch (err) {
    fail(err, t('inquiry.viz.updateError'))
  } finally {
    busy.value = null
  }
}

async function toUnit() {
  busy.value = 'unit'
  error.value = []
  try {
    const { lesson } = await storyService.toUnit(props.story.id)
    await router.push({ name: 'lesson-plan-edit', params: { id: lesson } })
  } catch (err) {
    fail(err, t('inquiry.story.toUnitError'))
  } finally {
    busy.value = null
  }
}
</script>

<template>
  <div class="space-y-2" data-testid="story-actions">
    <div class="flex flex-wrap gap-2">
      <AppButton v-if="!published" :loading="busy === 'publish'" :disabled="!!busy" @click="publish">{{ t('inquiry.story.publish') }}</AppButton>
      <AppButton v-else variant="ghost" :loading="busy === 'unpublish'" :disabled="!!busy" @click="unpublish">{{ t('inquiry.story.unpublish') }}</AppButton>
      <AppButton v-if="canMakeUnit" variant="secondary" :loading="busy === 'unit'" :disabled="!!busy" @click="toUnit">{{ t('inquiry.story.toUnit') }}</AppButton>
    </div>
    <p v-if="authStore.isEducationAuthor && !published" class="text-xs text-gray-600">{{ t('inquiry.story.toUnitHint') }}</p>
    <div v-if="error.length" role="alert" class="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800 space-y-2" data-testid="story-error">
      <p v-for="(m, i) in error" :key="i">{{ m }}</p>
      <AppButton v-if="fixable.length && !published" size="sm" variant="secondary" :loading="busy === 'fix'" :disabled="!!busy" @click="makeVizPublic">
        {{ t('inquiry.story.makeVizPublic', fixable.length) }}
      </AppButton>
    </div>
  </div>
</template>
