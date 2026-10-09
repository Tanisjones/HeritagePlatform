<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useCityStore } from '@/stores/city'
import AppButton from '@/components/common/AppButton.vue'
import type { Study, StudyWrite } from '@/types/research'

/** Create/edit a study's settings (not its status — see the summary tab). */
const props = defineProps<{
  initial?: Partial<Study> | null
  submitting?: boolean
  error?: string | null
  submitLabel: string
}>()
const emit = defineEmits<{ submit: [payload: StudyWrite]; cancel: [] }>()
const { t } = useI18n()
const cityStore = useCityStore()

const form = reactive({
  title: props.initial?.title ?? '',
  research_question: props.initial?.research_question ?? '',
  description: props.initial?.description ?? '',
  cities: [...(props.initial?.cities ?? [])] as string[],
  ethics_reference: props.initial?.ethics_reference ?? '',
  starts_at: props.initial?.starts_at ?? '',
  ends_at: props.initial?.ends_at ?? '',
})
const localError = ref<string | null>(null)
const uid = Math.random().toString(36).slice(2, 8)

const valid = computed(() => form.title.trim() && form.research_question.trim() && form.cities.length)

function submit() {
  localError.value = null
  if (!valid.value) {
    localError.value = t('research.team.settings.missing')
    return
  }
  if (form.starts_at && form.ends_at && form.ends_at < form.starts_at) {
    localError.value = t('research.team.settings.datesOrder')
    return
  }
  emit('submit', {
    title: form.title.trim(),
    research_question: form.research_question.trim(),
    description: form.description.trim(),
    cities: form.cities,
    ethics_reference: form.ethics_reference.trim(),
    starts_at: form.starts_at || null,
    ends_at: form.ends_at || null,
  })
}

onMounted(() => void cityStore.load())
</script>

<template>
  <form class="space-y-4" novalidate @submit.prevent="submit">
    <div>
      <label :for="`st-title-${uid}`" class="block text-sm font-medium text-gray-900">{{ t('research.team.settings.title') }} *</label>
      <input :id="`st-title-${uid}`" v-model="form.title" type="text" maxlength="200" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3" />
    </div>
    <div>
      <label :for="`st-q-${uid}`" class="block text-sm font-medium text-gray-900">{{ t('research.team.settings.question') }} *</label>
      <textarea :id="`st-q-${uid}`" v-model="form.research_question" rows="2" class="mt-1 block w-full rounded-lg border border-gray-300 px-3 py-2" />
    </div>
    <div>
      <label :for="`st-desc-${uid}`" class="block text-sm font-medium text-gray-900">{{ t('research.team.settings.description') }}</label>
      <textarea :id="`st-desc-${uid}`" v-model="form.description" rows="4" class="mt-1 block w-full rounded-lg border border-gray-300 px-3 py-2" />
      <p class="mt-1 text-xs text-gray-500">{{ t('research.team.settings.descriptionHelp') }}</p>
    </div>
    <fieldset>
      <legend class="text-sm font-medium text-gray-900">{{ t('research.team.settings.cities') }} *</legend>
      <div class="mt-1 flex flex-wrap gap-x-4">
        <label v-for="city in cityStore.cities" :key="city.slug" :for="`st-city-${uid}-${city.slug}`" class="flex min-h-11 items-center gap-2">
          <input :id="`st-city-${uid}-${city.slug}`" v-model="form.cities" type="checkbox" :value="city.slug" class="h-5 w-5" />
          {{ city.name }}
        </label>
      </div>
    </fieldset>
    <div>
      <label :for="`st-eth-${uid}`" class="block text-sm font-medium text-gray-900">{{ t('research.team.settings.ethics') }}</label>
      <input :id="`st-eth-${uid}`" v-model="form.ethics_reference" type="text" maxlength="200" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3" />
    </div>
    <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
      <div>
        <label :for="`st-start-${uid}`" class="block text-sm font-medium text-gray-900">{{ t('research.team.settings.startsAt') }}</label>
        <input :id="`st-start-${uid}`" v-model="form.starts_at" type="date" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3" />
      </div>
      <div>
        <label :for="`st-end-${uid}`" class="block text-sm font-medium text-gray-900">{{ t('research.team.settings.endsAt') }}</label>
        <input :id="`st-end-${uid}`" v-model="form.ends_at" type="date" class="mt-1 block w-full min-h-11 rounded-lg border border-gray-300 px-3" />
      </div>
    </div>
    <p v-if="localError || error" role="alert" class="text-sm text-red-700">{{ localError || error }}</p>
    <div class="flex flex-wrap gap-2">
      <AppButton type="submit" class="min-h-11" :loading="submitting">{{ submitLabel }}</AppButton>
      <AppButton variant="ghost" class="min-h-11" @click="emit('cancel')">{{ t('common.cancel') }}</AppButton>
    </div>
  </form>
</template>
