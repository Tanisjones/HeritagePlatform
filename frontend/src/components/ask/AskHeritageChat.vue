<script setup lang="ts">
/**
 * "Pregúntale al patrimonio" chat body — shared by the full page
 * (/<city>/preguntale) and the drawer on city pages (AskHeritageLauncher).
 * Grounded on the PUBLISHED items of `citySlug`; signed-in users only (the
 * server's default). Unmounting aborts the stream in flight.
 */
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useAuthStore } from '@/stores/auth'
import { useAIAvailability } from '@/services/aiAvailability'
import { useAskHeritage, askStatusKey, ASK_MAX_MESSAGE_CHARS } from '@/composables/useAskHeritage'
import AskAnswer from './AskAnswer.vue'
import AiBadge from '@/components/ai/AiBadge.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'

const props = withDefaults(
  defineProps<{ citySlug: string; cityName: string; compact?: boolean; inputId?: string }>(),
  { compact: false, inputId: 'ask-input' },
)

const { t, locale } = useI18n()
const route = useRoute()
const authStore = useAuthStore()
const { isAvailable: aiAvailable, isKnown: aiKnown, refresh: refreshAi, askOpenToVisitors } = useAIAvailability()

const city = computed<string | null>(() => props.citySlug)
const language = computed(() => String(locale.value || 'es'))
const ask = useAskHeritage(city, language)
const { messages, phase, streaming, liveStatus, announcement, sessionExpired } = ask

// Signed-out visitors may chat when the server opens it (AI_ASK_HERITAGE_ANONYMOUS);
// their conversation then lives in memory only (no per-user storage key).
const signedIn = computed(() => authStore.isAuthenticated || askOpenToVisitors.value)
const loginTarget = computed(() => ({ path: '/login', query: { redirect: route.fullPath } }))

onMounted(() => {
  if (!aiKnown.value) void refreshAi()
})

const draft = ref('')
const composerEl = ref<HTMLTextAreaElement | null>(null)
const canSend = computed(
  () => !!draft.value.trim() && phase.value === 'idle' && aiAvailable.value && signedIn.value && !sessionExpired.value,
)

const examples = computed(() => [
  t('ask.examples.one', { city: props.cityName }),
  t('ask.examples.two', { city: props.cityName }),
  t('ask.examples.three', { city: props.cityName }),
])

async function send() {
  if (!canSend.value) return
  const text = draft.value
  draft.value = ''
  await ask.send(text)
  await nextTick()
  composerEl.value?.focus()
}

function onComposerKey(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    void send()
  }
}

function useExample(text: string) {
  draft.value = text
  void nextTick(() => composerEl.value?.focus())
}

const listEnd = ref<HTMLElement | null>(null)
watch(
  () => {
    const last = messages.value[messages.value.length - 1]
    return [messages.value.length, last?.content.length, last?.statuses.length, last?.citations?.length]
  },
  async () => {
    await nextTick()
    listEnd.value?.scrollIntoView?.({ block: 'end' })
  },
)

const liveText = computed(() => {
  const a = announcement.value
  return [a.key ? t(a.key) : '', a.text].filter(Boolean).join(' ')
})

defineExpose({ focusComposer: () => composerEl.value?.focus() })
</script>

<template>
  <div class="flex min-w-0 flex-col" :class="compact ? 'h-full min-h-0' : 'min-h-[60dvh]'">
    <!-- AI notice: always visible above the conversation. -->
    <p class="mb-3 flex flex-wrap items-center gap-2 rounded-lg border border-violet-200 bg-violet-50 px-3 py-2 text-xs text-violet-950" data-testid="ask-notice">
      <AiBadge />
      <span>{{ t('ask.notice') }}</span>
    </p>

    <!-- Screen readers: tool use, then the finished answer — never every token. -->
    <p class="sr-only" aria-live="polite" role="status" data-testid="ask-live">{{ liveText }}</p>

    <div v-if="!aiKnown" class="flex justify-center py-6"><BaseSpinner class="h-6 w-6 text-primary-600" /></div>

    <!-- An outage mid-conversation keeps the conversation on screen (composer disabled). -->
    <p
      v-else-if="!aiAvailable && !messages.length"
      class="rounded-lg border border-gray-200 bg-gray-50 px-4 py-3 text-sm text-gray-700"
      role="status"
      data-testid="ask-unavailable"
    >
      {{ t('ask.unavailable') }}
    </p>

    <div
      v-else-if="!signedIn && !sessionExpired"
      class="rounded-lg border border-gray-200 bg-white px-4 py-4 text-sm text-gray-700"
      data-testid="ask-signin"
    >
      <p>{{ t('ask.signInPrompt', { city: cityName }) }}</p>
      <RouterLink
        :to="loginTarget"
        class="mt-3 inline-flex min-h-11 items-center rounded-lg bg-primary-600 px-4 font-medium text-white hover:bg-primary-700"
      >
        {{ t('ask.signIn') }}
      </RouterLink>
    </div>

    <template v-else>
      <section v-if="!messages.length" class="mb-3 rounded-xl border border-gray-200 bg-white p-4">
        <h3 class="font-semibold text-gray-900">{{ t('ask.intro.title', { city: cityName }) }}</h3>
        <p class="mt-1 text-sm text-gray-700">{{ t('ask.intro.text') }}</p>
        <ul class="mt-3 flex flex-col gap-2">
          <li v-for="(ex, i) in examples" :key="i">
            <button
              type="button"
              class="min-h-11 w-full rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 text-left text-sm text-gray-800 hover:bg-primary-50"
              @click="useExample(ex)"
            >
              {{ ex }}
            </button>
          </li>
        </ul>
      </section>

      <ol
        class="flex-1 space-y-4"
        :class="compact ? 'min-h-0 overflow-y-auto' : ''"
        :aria-label="t('ask.conversation')"
        :aria-busy="streaming || undefined"
        data-testid="ask-log"
      >
        <li v-for="m in messages" :key="m.id" class="flex" :class="m.role === 'user' ? 'justify-end' : 'justify-start'">
          <div
            v-if="m.role === 'user'"
            class="max-w-[85%] whitespace-pre-wrap break-words rounded-2xl rounded-br-sm bg-primary-600 px-4 py-2.5 text-white"
          >
            <span class="sr-only">{{ t('ask.you') }}: </span>{{ m.content }}
          </div>
          <div v-else class="w-full min-w-0 space-y-2">
            <p class="sr-only">{{ t('ask.assistant') }}:</p>
            <div
              v-if="m.content || m.pending"
              class="rounded-2xl rounded-bl-sm border border-gray-200 bg-white px-4 py-3"
            >
              <AskAnswer :message="m" :city-slug="citySlug" />
              <p v-if="m.pending" class="mt-2 flex items-center gap-2 text-sm text-gray-500">
                <BaseSpinner class="h-4 w-4" />
                {{ liveStatus ? t(askStatusKey(liveStatus)) : t('ask.thinking') }}
              </p>
            </div>
            <div
              v-if="m.errorKey || m.interrupted"
              class="flex flex-wrap items-center gap-2 text-sm"
              :class="m.errorKey ? 'text-red-700' : 'text-gray-600'"
              data-testid="ask-turn-error"
            >
              <span>{{ m.errorKey ? t(m.errorKey) : t('ask.stopped') }}</span>
              <template v-if="m.id === messages[messages.length - 1]?.id">
                <RouterLink
                  v-if="sessionExpired"
                  :to="loginTarget"
                  class="inline-flex min-h-11 items-center rounded-lg bg-primary-600 px-3 font-medium text-white hover:bg-primary-700"
                >
                  {{ t('ask.signIn') }}
                </RouterLink>
                <button
                  v-else
                  type="button"
                  class="min-h-11 rounded-lg border border-gray-300 px-3 font-medium text-gray-800 hover:bg-gray-50 disabled:opacity-50"
                  :disabled="!aiAvailable || phase !== 'idle'"
                  @click="ask.retry()"
                >
                  {{ t('ask.retry') }}
                </button>
              </template>
            </div>
          </div>
        </li>
        <li ref="listEnd" aria-hidden="true" class="h-px"></li>
      </ol>

      <form
        class="mt-3 border-t border-gray-200 bg-white/95 pt-3"
        :class="compact ? '' : 'sticky bottom-[var(--hp-tabbar-space,0px)] -mx-4 px-4 pb-3 backdrop-blur'"
        @submit.prevent="send"
      >
        <p v-if="!aiAvailable" class="mb-2 text-sm text-gray-700" role="status">{{ t('ask.unavailable') }}</p>
        <label :for="inputId" class="mb-1 block text-sm font-medium text-gray-800">{{ t('ask.inputLabel') }}</label>
        <div class="flex items-end gap-2">
          <textarea
            :id="inputId"
            ref="composerEl"
            v-model="draft"
            rows="2"
            :maxlength="ASK_MAX_MESSAGE_CHARS"
            class="min-h-11 min-w-0 flex-1 resize-y rounded-xl border border-gray-300 bg-white px-3 py-2 text-base focus:border-transparent focus:ring-2 focus:ring-primary-500"
            :placeholder="t('ask.placeholder')"
            :disabled="sessionExpired"
            :aria-describedby="`${inputId}-hint`"
            @keydown="onComposerKey"
          ></textarea>
          <button
            v-if="streaming"
            type="button"
            class="min-h-11 min-w-11 rounded-xl bg-gray-800 px-4 font-semibold text-white hover:bg-gray-900"
            data-action="stop"
            @click="ask.stop()"
          >
            {{ t('ask.stop') }}
          </button>
          <button
            v-else
            type="submit"
            class="min-h-11 min-w-11 rounded-xl bg-primary-600 px-4 font-semibold text-white hover:bg-primary-700 disabled:opacity-50"
            :disabled="!canSend"
            data-action="send"
          >
            {{ t('ask.send') }}
          </button>
        </div>
        <div class="mt-1 flex flex-wrap items-center justify-between gap-2">
          <p :id="`${inputId}-hint`" class="text-xs" :class="sessionExpired ? 'text-red-700' : 'text-gray-500'">
            {{ sessionExpired ? t('ask.sessionExpiredHint') : t('ask.inputHint') }}
          </p>
          <button
            v-if="messages.length && !streaming"
            type="button"
            class="min-h-11 px-2 text-xs font-medium text-gray-600 underline hover:text-gray-900"
            @click="ask.reset()"
          >
            {{ t('ask.newConversation') }}
          </button>
        </div>
      </form>
    </template>
  </div>
</template>
