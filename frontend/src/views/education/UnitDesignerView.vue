<script setup lang="ts">
import { scrollBehaviorPreference } from '@/utils/a11y'
/**
 * UnitDesignerView.vue  (route: /teach/disenar, guard: requiresTeacher)
 *
 * V3 Fase 2 — the AI unit designer. The teacher describes a unit in plain
 * words; the assistant (grounded on the city's PUBLISHED catalogue, with tools
 * to look items, routes and curriculum up) streams its answer and eventually
 * a proposal card. "Crear borrador" saves it as a DRAFT plan (ai_assisted)
 * and opens the editor; "Pedir cambios" just continues the conversation.
 *
 * Unprefixed management page: the city it designs for is chosen here
 * (defaults to the user's active city) and travels as `?city=`.
 */
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useCityStore } from '@/stores/city'
import { ALL_CITIES } from '@/services/api'
import { useAIAvailability } from '@/services/aiAvailability'
import { useUnitDesigner, statusKey } from '@/composables/useUnitDesigner'
import { useToast } from '@/composables/useDialogs'
import { resolveAiError } from '@/composables/useAiError'
import { firstApiMessage } from '@/utils/apiError'
import { parseChatText } from '@/utils/chatText'
import UnitProposalCard from '@/components/ai/UnitProposalCard.vue'
import AiBadge from '@/components/ai/AiBadge.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'

const { t, locale } = useI18n()
const router = useRouter()
const toast = useToast()
const cityStore = useCityStore()
const { isAvailable: aiAvailable, isKnown: aiKnown, refresh: refreshAi } = useAIAvailability()

// --- city the unit is designed for -----------------------------------------
const designCity = ref<string | null>(null)
function pickDefaultCity() {
  if (designCity.value) return
  const active = cityStore.activeCitySlug
  if (active && active !== ALL_CITIES) designCity.value = active
  else designCity.value = cityStore.cities[0]?.slug ?? null
}
watch(() => [cityStore.activeCitySlug, cityStore.cities.length], pickDefaultCity, { immediate: true })
const designCityName = computed(
  () => cityStore.cities.find((c) => c.slug === designCity.value)?.name ?? designCity.value ?? '',
)

const language = computed(() => String(locale.value || 'es'))
const designer = useUnitDesigner(designCity, language)
const { messages, phase, streaming, liveStatus, createdPlanId, announcement, sessionExpired } = designer

/** Back here after signing in again (the conversation is kept for the same user). */
const loginTarget = { path: '/login', query: { redirect: '/teach/disenar' } }

onMounted(() => {
  void refreshAi()
  void cityStore.load()
})

// --- composer ---------------------------------------------------------------
const draft = ref('')
const composerEl = ref<HTMLTextAreaElement | null>(null)
const changesMode = ref(false)
const canSend = computed(
  () =>
    !!draft.value.trim() && phase.value === 'idle' && aiAvailable.value && !!designCity.value && !sessionExpired.value,
)

const examples = computed(() => [
  t('ai.designer.examples.one', { city: designCityName.value }),
  t('ai.designer.examples.two', { city: designCityName.value }),
  t('ai.designer.examples.three', { city: designCityName.value }),
])

async function send() {
  if (!canSend.value) return
  const text = draft.value
  draft.value = ''
  changesMode.value = false
  await designer.send(text)
}

function onComposerKey(event: KeyboardEvent) {
  // Enter sends, Shift+Enter is a new line (IME composition is left alone).
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    void send()
  }
}

function useExample(text: string) {
  draft.value = text
  void nextTick(() => composerEl.value?.focus())
}

async function requestChanges() {
  changesMode.value = true
  await nextTick()
  composerEl.value?.focus()
  composerEl.value?.scrollIntoView?.({ block: 'center', behavior: scrollBehaviorPreference() })
}

// Keep the newest turn in view while it streams.
const listEnd = ref<HTMLElement | null>(null)
watch(
  () => {
    const last = messages.value[messages.value.length - 1]
    return [messages.value.length, last?.content.length, last?.statuses.length, !!last?.proposal]
  },
  async () => {
    await nextTick()
    listEnd.value?.scrollIntoView?.({ block: 'end' })
  },
)

const liveText = computed(() => {
  const a = announcement.value
  return [a.text, a.key ? t(a.key) : ''].filter(Boolean).join(' ')
})

// --- create draft -------------------------------------------------------------
const createError = ref('')
async function createDraft() {
  createError.value = ''
  try {
    const res = await designer.createDraft()
    if (!res) return
    toast.success(
      res.warnings.length
        ? t('ai.designer.createdWithWarnings', { count: res.warnings.length })
        : t('ai.designer.created'),
    )
    await router.push({ name: 'lesson-plan-edit', params: { id: res.id } })
  } catch (err) {
    const status = (err as { response?: { status?: number } } | null)?.response?.status
    if (status === 401) createError.value = t('ai.designer.errors.sessionExpired')
    // The server's own words for a rejected unit (missing/invalid proposal
    // token, too many activities or questions, points out of range…).
    else if (status === 400) createError.value = firstApiMessage(err) ?? t('ai.designer.errors.create')
    else if (status === 429 || status === 503) createError.value = t(resolveAiError(err).key)
    else createError.value = firstApiMessage(err) ?? t('ai.designer.errors.create')
  }
}

function openDraft(id: string) {
  void router.push({ name: 'lesson-plan-edit', params: { id } })
}

function newConversation() {
  designer.reset()
  draft.value = ''
  changesMode.value = false
  createError.value = ''
}

const latestProposalMessageId = computed(
  () => [...messages.value].reverse().find((m) => m.proposal)?.id ?? null,
)
</script>

<template>
  <div class="max-w-3xl mx-auto px-4 py-6 sm:py-8 flex flex-col min-h-[calc(100vh-8rem)]">
    <header class="mb-4">
      <RouterLink to="/teach" class="inline-flex items-center min-h-11 text-sm text-primary-700 hover:underline">
        ← {{ t('ai.designer.back') }}
      </RouterLink>
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 class="text-2xl sm:text-3xl font-display font-bold text-gray-900 flex flex-wrap items-center gap-2">
            {{ t('ai.designer.title') }} <AiBadge />
          </h1>
          <p class="mt-1 text-gray-600 max-w-2xl">{{ t('ai.designer.subtitle') }}</p>
        </div>
        <button
          v-if="messages.length"
          type="button"
          class="min-h-11 px-4 rounded-lg border border-gray-300 text-gray-800 text-sm font-medium hover:bg-gray-50 disabled:opacity-50"
          :disabled="phase === 'creating'"
          @click="newConversation"
        >
          {{ t('ai.designer.newConversation') }}
        </button>
      </div>

      <div class="mt-3 flex flex-wrap items-center gap-2 text-sm">
        <label for="designer-city" class="text-gray-700">{{ t('ai.designer.cityLabel') }}</label>
        <select
          v-if="cityStore.cities.length > 1"
          id="designer-city"
          v-model="designCity"
          class="min-h-11 px-3 border border-gray-300 rounded-lg bg-white"
          :disabled="phase !== 'idle'"
        >
          <option v-for="c in cityStore.cities" :key="c.slug" :value="c.slug">{{ c.name }}</option>
        </select>
        <strong v-else id="designer-city" class="text-gray-900">{{ designCityName }}</strong>
        <span class="text-xs text-gray-500">{{ t('ai.designer.cityHint') }}</span>
      </div>
    </header>

    <p
      v-if="aiKnown && !aiAvailable"
      class="mb-4 rounded-lg border border-gray-200 bg-gray-50 px-4 py-3 text-sm text-gray-700"
      role="status"
    >
      {{ t('ai.designer.unavailable') }}
      <RouterLink :to="{ name: 'lesson-plan-new' }" class="ml-1 font-medium text-primary-700 underline">
        {{ t('ai.designer.manualPlan') }}
      </RouterLink>
    </p>

    <!-- Screen readers: tool use, then the finished reply — not every token. -->
    <p class="sr-only" aria-live="polite" role="status" data-testid="designer-live">{{ liveText }}</p>

    <!-- Empty conversation: what to ask -->
    <section v-if="!messages.length" class="rounded-xl border border-violet-200 bg-violet-50/60 p-4 sm:p-5 mb-4">
      <h2 class="font-semibold text-violet-950">{{ t('ai.designer.intro.title') }}</h2>
      <p class="mt-1 text-sm text-gray-700">{{ t('ai.designer.intro.text') }}</p>
      <ul class="mt-3 flex flex-col gap-2">
        <li v-for="(ex, i) in examples" :key="i">
          <button
            type="button"
            class="w-full text-left min-h-11 px-3 py-2 rounded-lg bg-white border border-violet-200 text-sm text-gray-800 hover:bg-violet-50 disabled:opacity-50"
            :disabled="!aiAvailable"
            @click="useExample(ex)"
          >
            {{ ex }}
          </button>
        </li>
      </ul>
    </section>

    <!-- Conversation -->
    <ol
      class="flex-1 space-y-4"
      :aria-label="t('ai.designer.conversation')"
      :aria-busy="streaming || undefined"
      data-testid="designer-log"
    >
      <li
        v-for="m in messages"
        :key="m.id"
        class="flex"
        :class="m.role === 'user' ? 'justify-end' : 'justify-start'"
      >
        <div
          v-if="m.role === 'user'"
          class="max-w-[85%] rounded-2xl rounded-br-sm bg-primary-600 text-white px-4 py-2.5 whitespace-pre-wrap break-words"
        >
          <span class="sr-only">{{ t('ai.designer.you') }}: </span>{{ m.content }}
        </div>

        <div v-else class="w-full sm:max-w-[92%] space-y-2">
          <p class="sr-only">{{ t('ai.designer.assistant') }}:</p>
          <ul v-if="m.statuses.length" class="flex flex-wrap gap-1.5" :aria-label="t('ai.designer.toolsUsed')">
            <li
              v-for="(s, i) in m.statuses"
              :key="i"
              class="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs"
              :class="m.pending && i === m.statuses.length - 1 ? 'bg-violet-100 text-violet-900' : 'bg-gray-100 text-gray-600'"
            >
              <BaseSpinner v-if="m.pending && i === m.statuses.length - 1" class="h-3 w-3" />
              {{ t(statusKey(s)) }}
            </li>
          </ul>

          <div
            v-if="m.content || m.pending"
            class="rounded-2xl rounded-bl-sm bg-white border border-gray-200 px-4 py-3 text-gray-800 break-words space-y-2"
          >
            <template v-for="(b, bi) in parseChatText(m.content)" :key="bi">
              <h3 v-if="b.kind === 'h'" class="font-semibold text-gray-900">
                <template v-for="(s, si) in b.inline" :key="si"><strong v-if="s.strong">{{ s.text }}</strong><template v-else>{{ s.text }}</template></template>
              </h3>
              <p v-else-if="b.kind === 'p'" class="whitespace-pre-line">
                <template v-for="(s, si) in b.inline" :key="si"><strong v-if="s.strong">{{ s.text }}</strong><template v-else>{{ s.text }}</template></template>
              </p>
              <component :is="b.kind" v-else :class="b.kind === 'ul' ? 'list-disc pl-5 space-y-0.5' : 'list-decimal pl-5 space-y-0.5'">
                <li v-for="(item, ii) in b.items" :key="ii">
                  <template v-for="(s, si) in item" :key="si"><strong v-if="s.strong">{{ s.text }}</strong><template v-else>{{ s.text }}</template></template>
                </li>
              </component>
            </template>
            <p v-if="m.pending" class="flex items-center gap-2 text-sm text-gray-500">
              <BaseSpinner class="h-4 w-4" />
              {{ liveStatus ? t(statusKey(liveStatus)) : t('ai.designer.thinking') }}
            </p>
          </div>

          <UnitProposalCard
            v-if="m.proposal"
            :proposal="m.proposal"
            :city-slug="designCity"
            :actionable="m.id === latestProposalMessageId"
            :creating="phase === 'creating'"
            :created-plan-id="m.id === latestProposalMessageId ? createdPlanId : null"
            :disabled="streaming || sessionExpired"
            @create="createDraft"
            @request-changes="requestChanges"
            @open="openDraft"
          />
          <p
            v-if="m.proposal && m.id === latestProposalMessageId && createError"
            class="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2"
            role="alert"
            data-testid="create-error"
          >
            {{ createError }}
            <RouterLink v-if="sessionExpired" :to="loginTarget" class="ml-1 font-medium underline">
              {{ t('ai.designer.login') }}
            </RouterLink>
          </p>

          <!-- Announced once, through the designer-live region (no role=alert here). -->
          <div
            v-if="m.errorKey || m.interrupted"
            class="flex flex-wrap items-center gap-2 text-sm"
            :class="m.errorKey ? 'text-red-700' : 'text-gray-600'"
            data-testid="turn-error"
          >
            <span>{{ m.errorKey ? t(m.errorKey) : t('ai.designer.stopped') }}</span>
            <template v-if="m.id === messages[messages.length - 1]?.id">
              <RouterLink
                v-if="sessionExpired"
                :to="loginTarget"
                class="inline-flex items-center min-h-11 px-3 rounded-lg bg-primary-600 text-white font-medium hover:bg-primary-700"
                data-action="login"
              >
                {{ t('ai.designer.login') }}
              </RouterLink>
              <button
                v-else
                type="button"
                class="min-h-11 px-3 rounded-lg border border-gray-300 text-gray-800 font-medium hover:bg-gray-50 disabled:opacity-50"
                :disabled="!aiAvailable || phase !== 'idle'"
                data-action="retry"
                @click="designer.retry()"
              >
                {{ t('ai.designer.retry') }}
              </button>
            </template>
          </div>
        </div>
      </li>
    </ol>
    <div ref="listEnd" aria-hidden="true"></div>

    <!-- Composer: sticky so thumbs reach it on a phone -->
    <form
      class="sticky bottom-0 mt-4 -mx-4 px-4 pt-3 bg-neutral-50/95 backdrop-blur border-t border-gray-200"
      style="padding-bottom: max(0.75rem, env(safe-area-inset-bottom))"
      @submit.prevent="send"
    >
      <label for="designer-input" class="block text-sm font-medium text-gray-800 mb-1">
        {{ changesMode ? t('ai.designer.changesLabel') : t('ai.designer.inputLabel') }}
      </label>
      <div class="flex items-end gap-2">
        <textarea
          id="designer-input"
          ref="composerEl"
          v-model="draft"
          rows="2"
          maxlength="6000"
          class="flex-1 min-h-11 px-3 py-2 border border-gray-300 rounded-xl bg-white focus:ring-2 focus:ring-primary-500 focus:border-transparent resize-y"
          :placeholder="changesMode ? t('ai.designer.changesPlaceholder') : t('ai.designer.placeholder')"
          :disabled="!aiAvailable || sessionExpired"
          aria-describedby="designer-input-hint"
          @keydown="onComposerKey"
        ></textarea>
        <button
          v-if="streaming"
          type="button"
          class="min-h-11 min-w-11 px-4 rounded-xl bg-gray-800 text-white font-semibold hover:bg-gray-900"
          data-action="stop"
          @click="designer.stop()"
        >
          {{ t('ai.designer.stop') }}
        </button>
        <button
          v-else
          type="submit"
          class="min-h-11 min-w-11 px-4 rounded-xl bg-primary-600 text-white font-semibold hover:bg-primary-700 disabled:opacity-50"
          :disabled="!canSend"
          data-action="send"
        >
          {{ t('ai.designer.send') }}
        </button>
      </div>
      <p id="designer-input-hint" class="mt-1 text-xs" :class="sessionExpired ? 'text-red-700' : 'text-gray-500'">
        {{ sessionExpired ? t('ai.designer.sessionExpiredHint') : t('ai.designer.inputHint') }}
      </p>
    </form>
  </div>
</template>
