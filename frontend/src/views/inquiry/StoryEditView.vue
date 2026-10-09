<script setup lang="ts">
/**
 * /:citySlug/historias/nueva and /:citySlug/historias/:id/editar — the data
 * story editor: title, summary, licence, question, and an ordered list of
 * blocks (text as plain paragraphs, or one of my / the public
 * visualizations). Publishing lives in StoryActions (once saved).
 */
import { markInPlaceNavigation } from '@/composables/useRouteAnnouncer'
import { computed, nextTick, onMounted, reactive, ref, useId } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { questionService, storyService, visualizationService } from '@/services/inquiry'
import { useCityPath } from '@/composables/useCityPath'
import { extractApiError } from '@/utils/apiError'
import { errorMessages } from '@/utils/inquiryViz'
import { htmlToText, isSimpleHtml, textToHtml } from '@/utils/inquiryStory'
import { LICENSE_OPTIONS } from '@/utils/licenses'
import type { DataStory, ResearchQuestion, StoryBlock, Visualization } from '@/types/inquiry'
import VizBuilder from '@/components/inquiry/VizBuilder.vue'
import VizRenderer from '@/components/inquiry/VizRenderer.vue'
import StoryActions from '@/components/inquiry/StoryActions.vue'
import AppButton from '@/components/common/AppButton.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'

type EditorBlock =
  | { key: number; type: 'text'; text: string; html: string; dirty: boolean }
  | { key: number; type: 'viz'; visualization: string; caption: string }

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const uid = useId()
const { citySegment, cityPathFor } = useCityPath()

const storyId = computed(() => (route.params.id ? String(route.params.id) : null))
const story = ref<DataStory | null>(null)
const loading = ref(true)
const loadError = ref<string | null>(null)
const forbidden = ref(false)

const form = reactive({ title: '', summary: '', license: 'CC-BY-4.0', question: null as string | null })
const blocks = ref<EditorBlock[]>([])
let nextKey = 1

const questions = ref<ResearchQuestion[]>([])
const vizOptions = ref<Visualization[]>([])
const vizLoading = ref(false)
const builderOpen = ref(false)

const saving = ref(false)
const saveError = ref<string[]>([])
const titleError = ref<string | null>(null)
const announce = ref('')
const savedSnapshot = ref('')

const storyCity = computed(() => story.value?.city ?? citySegment.value)

function toEditor(b: StoryBlock): EditorBlock {
  if (b.type === 'text') return { key: nextKey++, type: 'text', text: htmlToText(b.html), html: b.html, dirty: false }
  return { key: nextKey++, type: 'viz', visualization: b.visualization, caption: b.caption || '' }
}

function toPayloadBlocks(): StoryBlock[] {
  return blocks.value
    .map((b): StoryBlock | null => {
      if (b.type === 'text') {
        // Untouched rich HTML (e.g. from another editor) is kept as is.
        const html = b.dirty || isSimpleHtml(b.html) ? textToHtml(b.text) : b.html
        return html ? { type: 'text', html } : null
      }
      return b.visualization ? { type: 'viz', visualization: b.visualization, caption: b.caption.trim() } : null
    })
    .filter((b): b is StoryBlock => b !== null)
}

const snapshot = () => JSON.stringify({ ...form, blocks: toPayloadBlocks() })
const dirty = computed(() => snapshot() !== savedSnapshot.value)

const vizById = computed(() => new Map(vizOptions.value.map((v) => [v.id, v])))
const myViz = computed(() => vizOptions.value.filter((v) => v.is_mine))
const publicViz = computed(() => vizOptions.value.filter((v) => !v.is_mine && v.visibility === 'public'))

function addText() {
  blocks.value.push({ key: nextKey++, type: 'text', text: '', html: '', dirty: true })
  void focusBlock(blocks.value.length - 1)
}

function addViz(id = '') {
  blocks.value.push({ key: nextKey++, type: 'viz', visualization: id, caption: '' })
  void focusBlock(blocks.value.length - 1)
}

async function focusBlock(index: number) {
  await nextTick()
  document.getElementById(`${uid}-block-${blocks.value[index]?.key}`)?.focus()
}

function move(index: number, delta: number) {
  const to = index + delta
  if (to < 0 || to >= blocks.value.length) return
  const list = [...blocks.value]
  const [b] = list.splice(index, 1)
  list.splice(to, 0, b!)
  blocks.value = list
  announce.value = t('inquiry.editor.moved', { n: to + 1, total: list.length })
  void nextTick(() => document.getElementById(`${uid}-move-${delta < 0 ? 'up' : 'down'}-${b!.key}`)?.focus())
}

function remove(index: number) {
  blocks.value.splice(index, 1)
  announce.value = t('inquiry.editor.removed')
}

async function loadOptions() {
  vizLoading.value = true
  const city = storyCity.value === 'all' ? null : storyCity.value
  try {
    const [mine, visible] = await Promise.all([
      visualizationService.listAll({ mine: true, city }),
      visualizationService.listAll({ city }),
    ])
    const merged = new Map<string, Visualization>()
    for (const v of [...mine, ...visible]) if (v.is_mine || v.visibility === 'public') merged.set(v.id, v)
    // Blocks bound to a visualization outside these lists stay selectable.
    for (const v of Object.values(story.value?.visualizations ?? {})) if (!merged.has(v.id)) merged.set(v.id, v)
    vizOptions.value = [...merged.values()]
  } catch {
    vizOptions.value = Object.values(story.value?.visualizations ?? {})
  } finally {
    vizLoading.value = false
  }
  try {
    const own = (await questionService.list({ mine: true, city })).results
    const wanted = form.question
    if (wanted && !own.some((q) => q.id === wanted)) {
      try {
        own.unshift(await questionService.get(wanted))
      } catch {
        form.question = null
      }
    }
    questions.value = own
  } catch {
    questions.value = []
  }
}

async function load() {
  loading.value = true
  loadError.value = null
  forbidden.value = false
  try {
    if (storyId.value) {
      const s = await storyService.get(storyId.value)
      if (!s.is_mine) {
        forbidden.value = true
        return
      }
      story.value = s
      form.title = s.title
      form.summary = s.summary
      form.license = s.license || 'CC-BY-4.0'
      form.question = s.question
      blocks.value = s.blocks.map(toEditor)
    } else {
      form.question = typeof route.query.question === 'string' ? route.query.question : null
      blocks.value = [{ key: nextKey++, type: 'text', text: '', html: '', dirty: true }]
    }
    savedSnapshot.value = storyId.value ? snapshot() : ''
    void loadOptions()
  } catch (err) {
    loadError.value = extractApiError(err, t('inquiry.story.loadError'))
  } finally {
    loading.value = false
  }
}

async function save() {
  titleError.value = null
  saveError.value = []
  if (!form.title.trim()) {
    titleError.value = t('inquiry.editor.titleRequired')
    document.getElementById(`${uid}-title`)?.focus()
    return
  }
  saving.value = true
  const payload = {
    title: form.title.trim(),
    summary: form.summary.trim(),
    license: form.license,
    question: form.question,
    blocks: toPayloadBlocks(),
  }
  try {
    const saved = storyId.value
      ? await storyService.update(storyId.value, payload)
      : await storyService.create(payload, citySegment.value === 'all' ? null : citySegment.value)
    story.value = saved
    blocks.value = saved.blocks.map(toEditor)
    savedSnapshot.value = snapshot()
    announce.value = t('inquiry.editor.saved')
    if (!storyId.value) {
      // Same editor, now addressed by id: not a page change for the announcer.
      markInPlaceNavigation()
      await router.replace(cityPathFor(saved.city, `/historias/${saved.id}/editar`))
    }
  } catch (err) {
    const res = (err as { response?: { status?: number; data?: unknown } })?.response
    if (res?.status === 400 && res.data && typeof res.data === 'object') {
      const data = res.data as Record<string, unknown>
      if (data.title) titleError.value = errorMessages(data.title)[0] ?? null
      saveError.value = Object.entries(data)
        .filter(([k]) => k !== 'title')
        .flatMap(([k, v]) => errorMessages(v).map((m) => (k === 'blocks' ? `${t('inquiry.editor.blocks')}: ${m}` : m)))
    } else {
      saveError.value = [extractApiError(err, t('inquiry.editor.saveError'))]
    }
  } finally {
    saving.value = false
  }
}

function onVizCreated(viz: Visualization) {
  builderOpen.value = false
  vizOptions.value = [viz, ...vizOptions.value]
  addViz(viz.id)
}

function onStoryUpdated(s: DataStory) {
  story.value = s
}

onMounted(load)
</script>

<template>
  <div class="mx-auto max-w-3xl px-4 py-6 sm:py-10 space-y-6">
    <div v-if="loading" class="flex justify-center py-12" role="status">
      <BaseSpinner class="h-10 w-10 text-primary-600" />
      <span class="sr-only">{{ t('common.loading') }}</span>
    </div>
    <EmptyState v-else-if="forbidden" :title="t('inquiry.editor.notYours')" />
    <ErrorBanner v-else-if="loadError" :message="loadError" @retry="load" />

    <template v-else>
      <header class="space-y-1">
        <h1 class="text-2xl sm:text-3xl font-bold text-gray-900">{{ storyId ? t('inquiry.editor.editTitle') : t('inquiry.editor.newTitle') }}</h1>
        <p class="text-gray-700">{{ t('inquiry.editor.intro') }}</p>
        <RouterLink v-if="story" :to="cityPathFor(story.city, `/historias/${story.id}`)" class="inline-flex items-center text-sm text-primary-700 underline min-h-[44px]">
          {{ t('inquiry.editor.view') }}
        </RouterLink>
      </header>

      <p class="sr-only" aria-live="polite">{{ announce }}</p>

      <form class="space-y-6" novalidate @submit.prevent="save">
        <section class="rounded-xl border border-gray-200 bg-white p-4 space-y-4">
          <div>
            <label :for="`${uid}-title`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.editor.title') }} *</label>
            <input
              :id="`${uid}-title`"
              v-model="form.title"
              type="text"
              maxlength="200"
              required
              class="w-full px-3 py-2 border rounded-lg min-h-[44px]"
              :class="titleError ? 'border-red-400' : 'border-gray-300'"
              :aria-invalid="!!titleError"
              :aria-describedby="titleError ? `${uid}-title-err` : undefined"
            />
            <p v-if="titleError" :id="`${uid}-title-err`" class="mt-1 text-xs text-red-700">{{ titleError }}</p>
          </div>
          <div>
            <label :for="`${uid}-summary`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.editor.summary') }}</label>
            <textarea :id="`${uid}-summary`" v-model="form.summary" rows="2" class="w-full px-3 py-2 border border-gray-300 rounded-lg"></textarea>
          </div>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label :for="`${uid}-question`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.editor.question') }}</label>
              <select :id="`${uid}-question`" v-model="form.question" class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px] bg-white">
                <option :value="null">{{ t('inquiry.builder.noQuestion') }}</option>
                <option v-for="q in questions" :key="q.id" :value="q.id">{{ q.title }}</option>
              </select>
            </div>
            <div>
              <label :for="`${uid}-license`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.editor.license') }}</label>
              <select :id="`${uid}-license`" v-model="form.license" class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px] bg-white">
                <option v-for="l in LICENSE_OPTIONS" :key="l.value" :value="l.value">{{ 'label' in l ? l.label : t(l.labelKey) }}</option>
              </select>
            </div>
          </div>
        </section>

        <section class="space-y-3" :aria-labelledby="`${uid}-blocks-h`">
          <h2 :id="`${uid}-blocks-h`" class="text-xl font-semibold text-gray-900">{{ t('inquiry.editor.blocks') }}</h2>
          <p v-if="!blocks.length" class="text-sm text-gray-600 border border-dashed border-gray-300 rounded-lg px-4 py-6 text-center">{{ t('inquiry.editor.noBlocks') }}</p>
          <ol class="space-y-3">
            <li v-for="(b, i) in blocks" :key="b.key" class="rounded-xl border border-gray-200 bg-white p-4 space-y-3" data-testid="story-block">
              <div class="flex flex-wrap items-center gap-2">
                <span class="text-sm font-medium text-gray-700">{{ t('inquiry.editor.blockLabel', { n: i + 1, kind: t(`inquiry.editor.kinds.${b.type}`) }) }}</span>
                <div class="ml-auto flex gap-1">
                  <button
                    :id="`${uid}-move-up-${b.key}`"
                    type="button"
                    class="h-11 w-11 rounded-lg border border-gray-300 text-gray-700 disabled:opacity-40"
                    :disabled="i === 0"
                    :aria-label="t('inquiry.editor.moveUp', { n: i + 1 })"
                    @click="move(i, -1)"
                  >↑</button>
                  <button
                    :id="`${uid}-move-down-${b.key}`"
                    type="button"
                    class="h-11 w-11 rounded-lg border border-gray-300 text-gray-700 disabled:opacity-40"
                    :disabled="i === blocks.length - 1"
                    :aria-label="t('inquiry.editor.moveDown', { n: i + 1 })"
                    @click="move(i, 1)"
                  >↓</button>
                  <button
                    type="button"
                    class="h-11 px-3 rounded-lg border border-red-200 text-red-700"
                    :aria-label="t('inquiry.editor.removeBlock', { n: i + 1 })"
                    @click="remove(i)"
                  >{{ t('common.delete') }}</button>
                </div>
              </div>

              <template v-if="b.type === 'text'">
                <label :for="`${uid}-block-${b.key}`" class="sr-only">{{ t('inquiry.editor.textLabel', { n: i + 1 }) }}</label>
                <textarea
                  :id="`${uid}-block-${b.key}`"
                  v-model="b.text"
                  rows="5"
                  class="w-full px-3 py-2 border border-gray-300 rounded-lg"
                  :aria-describedby="`${uid}-texthelp`"
                  @input="b.dirty = true"
                ></textarea>
              </template>
              <template v-else>
                <div>
                  <label :for="`${uid}-block-${b.key}`" class="block text-sm text-gray-700 mb-1">{{ t('inquiry.editor.pickViz') }}</label>
                  <select :id="`${uid}-block-${b.key}`" v-model="b.visualization" class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px] bg-white">
                    <option value="">{{ vizLoading ? t('common.loading') : t('inquiry.editor.chooseViz') }}</option>
                    <optgroup v-if="myViz.length" :label="t('inquiry.editor.myViz')">
                      <option v-for="v in myViz" :key="v.id" :value="v.id">{{ v.title }}{{ v.visibility !== 'public' ? ` (${t(`inquiry.visibility.${v.visibility}`)})` : '' }}</option>
                    </optgroup>
                    <optgroup v-if="publicViz.length" :label="t('inquiry.editor.publicViz')">
                      <option v-for="v in publicViz" :key="v.id" :value="v.id">{{ v.title }}</option>
                    </optgroup>
                  </select>
                </div>
                <div>
                  <label :for="`${uid}-caption-${b.key}`" class="block text-sm text-gray-700 mb-1">{{ t('inquiry.editor.caption') }}</label>
                  <input :id="`${uid}-caption-${b.key}`" v-model="b.caption" type="text" maxlength="500" class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px]" />
                </div>
                <details v-if="b.visualization" class="text-sm">
                  <summary class="cursor-pointer min-h-[44px] flex items-center text-primary-700">{{ t('inquiry.editor.previewViz') }}</summary>
                  <VizRenderer :visualization-id="b.visualization" :title="vizById.get(b.visualization)?.title" :city-slug="vizById.get(b.visualization)?.city" />
                </details>
              </template>
            </li>
          </ol>
          <p :id="`${uid}-texthelp`" class="text-xs text-gray-500">{{ t('inquiry.editor.textHelp') }}</p>
          <div class="flex flex-wrap gap-2">
            <AppButton variant="ghost" class="border border-gray-300" @click="addText">+ {{ t('inquiry.editor.addText') }}</AppButton>
            <AppButton variant="ghost" class="border border-gray-300" @click="addViz()">+ {{ t('inquiry.editor.addViz') }}</AppButton>
            <AppButton v-if="!builderOpen && citySegment !== 'all'" variant="ghost" class="border border-gray-300" @click="builderOpen = true">+ {{ t('inquiry.editor.createViz') }}</AppButton>
          </div>
          <VizBuilder v-if="builderOpen" :city-slug="storyCity === 'all' ? null : storyCity" @saved="onVizCreated" @cancel="builderOpen = false" />
        </section>

        <div v-if="saveError.length" role="alert" class="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
          <p v-for="(m, i) in saveError" :key="i">{{ m }}</p>
        </div>

        <div class="flex flex-wrap items-center gap-3">
          <AppButton type="submit" :loading="saving" :disabled="saving">{{ t('inquiry.editor.save') }}</AppButton>
          <span v-if="story && !dirty" class="text-sm text-gray-600">{{ t('inquiry.editor.upToDate') }}</span>
          <span v-else-if="story && dirty" class="text-sm text-amber-800">{{ t('inquiry.editor.unsaved') }}</span>
        </div>
      </form>

      <section v-if="story" class="rounded-xl border border-gray-200 bg-white p-4 space-y-2" :aria-labelledby="`${uid}-pub-h`">
        <h2 :id="`${uid}-pub-h`" class="text-lg font-semibold text-gray-900">
          {{ t('inquiry.editor.publication') }}
          <span class="ml-2 rounded-full px-2 py-0.5 text-xs font-medium" :class="story.status === 'published' ? 'bg-green-100 text-green-800' : 'bg-gray-100 text-gray-700'">{{ t(`inquiry.story.status.${story.status}`) }}</span>
        </h2>
        <p v-if="dirty" class="text-sm text-gray-600">{{ t('inquiry.editor.saveBeforePublish') }}</p>
        <StoryActions v-else :story="story" @updated="onStoryUpdated" />
      </section>
    </template>
  </div>
</template>
