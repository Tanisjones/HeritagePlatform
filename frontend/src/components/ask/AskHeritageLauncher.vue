<script setup lang="ts">
/**
 * "Pregúntale al patrimonio" entry point on city pages (city home, item
 * detail): a button that opens the chat in a drawer — a bottom sheet on a
 * phone, a side panel from `sm` up. Shown only when the AI is available and
 * the page has a concrete city (not the /all mode). Closing the drawer
 * unmounts the chat, which aborts a stream in flight.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useAIAvailability } from '@/services/aiAvailability'
import { useCityPath } from '@/composables/useCityPath'
import AskHeritageChat from './AskHeritageChat.vue'

const props = withDefaults(
  defineProps<{ citySlug: string | null | undefined; cityName: string; tone?: 'light' | 'dark'; size?: 'md' | 'lg' }>(),
  { tone: 'light', size: 'md' },
)

const { t } = useI18n()
const route = useRoute()
const { cityPathFor } = useCityPath()
const { isAvailable, isKnown, refresh } = useAIAvailability()

const open = ref(false)
const trigger = ref<HTMLButtonElement | null>(null)
const panel = ref<HTMLElement | null>(null)
const chat = ref<InstanceType<typeof AskHeritageChat> | null>(null)

const visible = computed(() => !!props.citySlug && props.citySlug !== 'all' && isAvailable.value)
const fullPage = computed(() => cityPathFor(props.citySlug, '/preguntale'))

onMounted(() => {
  if (!isKnown.value) void refresh()
})

async function show() {
  open.value = true
  await nextTick()
  chat.value?.focusComposer()
  if (document.activeElement === document.body) panel.value?.focus()
}

function close() {
  open.value = false
  void nextTick(() => trigger.value?.focus())
}

function onKey(event: KeyboardEvent) {
  if (!open.value) return
  if (event.key === 'Escape') {
    event.preventDefault()
    close()
    return
  }
  // Keep Tab inside the dialog.
  if (event.key === 'Tab' && panel.value) {
    const focusable = Array.from(
      panel.value.querySelectorAll<HTMLElement>('a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'),
    )
    if (!focusable.length) return
    const first = focusable[0]!
    const last = focusable[focusable.length - 1]!
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault()
      last.focus()
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault()
      first.focus()
    }
  }
}

// Navigating away (e.g. a cited item link) closes the drawer.
watch(() => route.fullPath, () => {
  if (open.value) open.value = false
})

watch(open, (value) => {
  document.documentElement.classList.toggle('overflow-hidden', value)
})
onBeforeUnmount(() => document.documentElement.classList.remove('overflow-hidden'))
</script>

<template>
  <template v-if="visible">
    <button
      ref="trigger"
      type="button"
      class="inline-flex items-center gap-2 rounded-lg font-semibold shadow-sm transition-colors"
      :class="[size === 'lg' ? 'min-h-14 px-8 text-lg' : 'min-h-11 px-4', tone === 'dark'
        ? 'border border-white/30 bg-white/10 text-white backdrop-blur-sm hover:bg-white/20'
        : 'border border-violet-200 bg-violet-50 text-violet-900 hover:bg-violet-100']"
      aria-haspopup="dialog"
      :aria-expanded="open"
      data-testid="ask-launcher"
      @click="show"
    >
      <svg class="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
        <path stroke-linecap="round" stroke-linejoin="round" d="M8 10h.01M12 10h.01M16 10h.01M21 12c0 4.418-4.03 8-9 8a9.86 9.86 0 01-4-.83L3 20l1.4-3.72A7.4 7.4 0 013 12c0-4.418 4.03-8 9-8s9 3.582 9 8z" />
      </svg>
      {{ t('ask.launcher') }}
    </button>

    <Teleport to="body">
      <div v-if="open" class="fixed inset-0 z-[70]" @keydown="onKey">
        <div class="absolute inset-0 bg-black/40" aria-hidden="true" @click="close"></div>
        <section
          ref="panel"
          role="dialog"
          aria-modal="true"
          aria-labelledby="ask-drawer-title"
          tabindex="-1"
          class="absolute inset-x-0 bottom-0 flex max-h-[88dvh] flex-col rounded-t-2xl bg-neutral-50 shadow-2xl focus:outline-none sm:inset-y-0 sm:left-auto sm:right-0 sm:max-h-none sm:w-[28rem] sm:rounded-none sm:rounded-l-2xl"
          style="padding-bottom: env(safe-area-inset-bottom)"
        >
          <header class="flex items-center gap-2 border-b border-gray-200 px-4 py-2">
            <h2 id="ask-drawer-title" class="min-w-0 flex-1 truncate font-display text-lg font-bold text-gray-900">
              {{ t('ask.title') }}
            </h2>
            <RouterLink :to="fullPage" class="inline-flex min-h-11 items-center px-2 text-sm font-medium text-primary-700 underline">
              {{ t('ask.openFullPage') }}
            </RouterLink>
            <button
              type="button"
              class="inline-flex h-11 w-11 items-center justify-center rounded-lg text-gray-700 hover:bg-gray-200"
              :aria-label="t('ask.close')"
              @click="close"
            >
              <span aria-hidden="true" class="text-2xl leading-none">×</span>
            </button>
          </header>
          <div class="flex min-h-0 flex-1 flex-col px-4 pt-3">
            <AskHeritageChat ref="chat" :city-slug="citySlug!" :city-name="cityName" compact input-id="ask-drawer-input" />
          </div>
        </section>
      </div>
    </Teleport>
  </template>
</template>
