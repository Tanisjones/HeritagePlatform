<script setup lang="ts">
/** Create a research question in a city (optionally comparing other cities). */
import { computed, onMounted, reactive, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { questionService } from '@/services/inquiry'
import { learningGroupService } from '@/services/learning'
import { useCityStore } from '@/stores/city'
import { extractApiError } from '@/utils/apiError'
import { errorMessages } from '@/utils/inquiryViz'
import { unwrapResults } from '@/utils/pagination'
import type { InquiryVisibility, ResearchQuestion } from '@/types/inquiry'
import type { LearningGroup } from '@/types/learning'
import AppButton from '@/components/common/AppButton.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'

const props = defineProps<{ citySlug: string }>()
const emit = defineEmits<{ created: [question: ResearchQuestion]; cancel: [] }>()

const { t } = useI18n()
const uid = useId()
const cityStore = useCityStore()

const form = reactive({
  title: '',
  description: '',
  visibility: 'private' as InquiryVisibility,
  group: null as string | null,
  compare: [] as string[],
})
const groups = ref<LearningGroup[]>([])
const groupsLoaded = ref(false)
const saving = ref(false)
const fieldErrors = ref<Record<string, string[]>>({})
const error = ref<string | null>(null)

const otherCities = computed(() => cityStore.cities.filter((c) => c.slug !== props.citySlug))

async function loadGroups() {
  if (groupsLoaded.value) return
  groupsLoaded.value = true
  const seen = new Map<string, LearningGroup>()
  const [owned, member] = await Promise.allSettled([learningGroupService.list(), learningGroupService.mine()])
  for (const r of [owned, member]) {
    if (r.status === 'fulfilled') for (const g of unwrapResults<LearningGroup>(r.value.data)) seen.set(g.id, g)
  }
  groups.value = [...seen.values()]
}

watch(
  () => form.visibility,
  (v) => {
    if (v === 'group') void loadGroups()
    else form.group = null
  },
)

function toggleCity(slug: string, on: boolean) {
  const set = new Set(form.compare)
  if (on) set.add(slug)
  else set.delete(slug)
  form.compare = [...set].slice(0, 5)
}

async function submit() {
  fieldErrors.value = {}
  error.value = null
  if (!form.title.trim()) {
    fieldErrors.value = { title: [t('inquiry.questions.titleRequired')] }
    return
  }
  if (form.visibility === 'group' && !form.group) {
    fieldErrors.value = { group: [t('inquiry.questions.groupRequired')] }
    return
  }
  saving.value = true
  try {
    const q = await questionService.create(
      {
        title: form.title.trim(),
        description: form.description.trim(),
        visibility: form.visibility,
        group: form.visibility === 'group' ? form.group : null,
        compare_cities: form.compare,
      },
      props.citySlug,
    )
    emit('created', q)
  } catch (err) {
    const data = (err as { response?: { status?: number; data?: unknown } })?.response
    if (data?.status === 400 && data.data && typeof data.data === 'object') {
      const fields: Record<string, string[]> = {}
      for (const [k, v] of Object.entries(data.data as Record<string, unknown>)) fields[k] = errorMessages(v)
      fieldErrors.value = fields
      const other = Object.entries(fields).filter(([k]) => !['title', 'group'].includes(k)).flatMap(([, v]) => v)
      error.value = other.length ? other.join(' ') : null
    } else {
      error.value = extractApiError(err, t('inquiry.questions.createError'))
    }
  } finally {
    saving.value = false
  }
}

onMounted(() => cityStore.load())
</script>

<template>
  <form class="space-y-4" novalidate data-testid="question-form" @submit.prevent="submit">
    <div>
      <label :for="`${uid}-title`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.questions.questionLabel') }} *</label>
      <input
        :id="`${uid}-title`"
        v-model="form.title"
        type="text"
        maxlength="300"
        required
        :placeholder="t('inquiry.questions.questionPlaceholder')"
        class="w-full px-3 py-2 border rounded-lg min-h-[44px]"
        :class="fieldErrors.title?.length ? 'border-red-400' : 'border-gray-300'"
        :aria-invalid="!!fieldErrors.title?.length"
        :aria-describedby="fieldErrors.title?.length ? `${uid}-title-err` : undefined"
      />
      <p v-if="fieldErrors.title?.length" :id="`${uid}-title-err`" class="mt-1 text-xs text-red-700">{{ fieldErrors.title[0] }}</p>
    </div>
    <div>
      <label :for="`${uid}-desc`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.questions.descriptionLabel') }}</label>
      <textarea :id="`${uid}-desc`" v-model="form.description" rows="3" class="w-full px-3 py-2 border border-gray-300 rounded-lg"></textarea>
    </div>
    <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
      <div>
        <label :for="`${uid}-vis`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.visibility.label') }}</label>
        <select :id="`${uid}-vis`" v-model="form.visibility" class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px] bg-white">
          <option value="private">{{ t('inquiry.visibility.private') }}</option>
          <option value="group">{{ t('inquiry.visibility.group') }}</option>
          <option value="public">{{ t('inquiry.visibility.public') }}</option>
        </select>
      </div>
      <div v-if="form.visibility === 'group'">
        <label :for="`${uid}-group`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.questions.group') }}</label>
        <select
          :id="`${uid}-group`"
          v-model="form.group"
          class="w-full px-3 py-2 border rounded-lg min-h-[44px] bg-white"
          :class="fieldErrors.group?.length ? 'border-red-400' : 'border-gray-300'"
          :aria-describedby="`${uid}-group-help`"
        >
          <option :value="null">{{ t('inquiry.questions.chooseGroup') }}</option>
          <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.title }}</option>
        </select>
        <p :id="`${uid}-group-help`" class="mt-1 text-xs" :class="fieldErrors.group?.length ? 'text-red-700' : 'text-gray-500'">
          {{ fieldErrors.group?.[0] || (groupsLoaded && !groups.length ? t('inquiry.questions.noGroups') : t('inquiry.questions.groupHelp')) }}
        </p>
      </div>
    </div>
    <fieldset v-if="otherCities.length">
      <legend class="text-sm font-medium text-gray-700 mb-1">{{ t('inquiry.questions.compare') }}</legend>
      <div class="flex flex-wrap gap-x-4 gap-y-1">
        <label v-for="c in otherCities" :key="c.slug" class="inline-flex items-center gap-2 text-sm min-h-[32px]">
          <input type="checkbox" class="h-4 w-4" :checked="form.compare.includes(c.slug)" @change="toggleCity(c.slug, ($event.target as HTMLInputElement).checked)" />
          {{ c.name }}
        </label>
      </div>
    </fieldset>
    <ErrorBanner :message="error" :retryable="false" dense />
    <div class="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
      <AppButton variant="ghost" @click="emit('cancel')">{{ t('common.cancel') }}</AppButton>
      <AppButton type="submit" :loading="saving">{{ t('inquiry.questions.create') }}</AppButton>
    </div>
  </form>
</template>
