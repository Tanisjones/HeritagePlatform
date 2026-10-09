<script setup lang="ts">
/**
 * V3 Fase 4 — one "Exportar" menu for a lesson plan (WAI-ARIA menu button).
 *
 * Groups: LMS packages (SCORM 1.2/2004/cmi5 → the existing PackageExportDialog
 * via `@scorm`; Common Cartridge), quizzes (Moodle XML, GIFT, QTI 3.0) and
 * documents (teacher PDF, participant PDF). Formats with the answer key are
 * shown only when `canExportKey` (education authors / the plan's editors —
 * the server enforces it anyway); the participant PDF is for everyone.
 *
 * Keyboard: Enter/Space/↓ open on the first item, ↑ on the last; ↑/↓ move,
 * Home/End jump, Esc closes and returns focus to the button, Tab closes.
 */
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { usePlanExport } from '@/composables/usePlanExport'
import { useToast } from '@/composables/useDialogs'
import { PLAN_EXPORTS, type PlanExportFormat } from '@/services/exports'

type ItemKey = PlanExportFormat | 'scorm'
interface MenuItem {
  key: ItemKey
  disabled: boolean
}
interface MenuGroup {
  key: 'lms' | 'quiz' | 'documents'
  items: MenuItem[]
}

const props = withDefaults(
  defineProps<{ planId: string; planTitle?: string; canExportKey?: boolean; hasQuestions?: boolean }>(),
  { planTitle: '', canExportKey: false, hasQuestions: true },
)
const emit = defineEmits<{ scorm: [] }>()

const { t } = useI18n()
const toast = useToast()
const uid = useId()
const { downloading, error, download } = usePlanExport()

const open = ref(false)
const rootRef = ref<HTMLElement | null>(null)
const buttonRef = ref<HTMLButtonElement | null>(null)
const menuRef = ref<HTMLElement | null>(null)

const groups = computed<MenuGroup[]>(() => {
  const quizDisabled = !props.hasQuestions
  const all: MenuGroup[] = [
    { key: 'lms', items: [{ key: 'scorm', disabled: false }, { key: 'cc', disabled: false }] },
    {
      key: 'quiz',
      items: (['moodleXml', 'gift', 'qti3'] as const).map((key) => ({ key, disabled: quizDisabled })),
    },
    {
      key: 'documents',
      items: [{ key: 'pdfTeacher', disabled: false }, { key: 'pdfParticipant', disabled: false }],
    },
  ]
  if (props.canExportKey) return all
  return all
    .map((g) => ({ ...g, items: g.items.filter((i) => i.key !== 'scorm' && !PLAN_EXPORTS[i.key as PlanExportFormat].answerKey) }))
    .filter((g) => g.items.length)
})

function hasAnswerKey(key: ItemKey) {
  return key === 'scorm' || PLAN_EXPORTS[key].answerKey
}

function items(): HTMLElement[] {
  return Array.from(menuRef.value?.querySelectorAll<HTMLElement>('[role="menuitem"]:not([aria-disabled="true"])') ?? [])
}

async function openMenu(focus: 'first' | 'last' = 'first') {
  open.value = true
  await nextTick()
  const list = items()
  ;(focus === 'first' ? list[0] : list[list.length - 1])?.focus()
}

function closeMenu(returnFocus = true) {
  if (!open.value) return
  open.value = false
  if (returnFocus) buttonRef.value?.focus()
}

function toggle() {
  if (open.value) closeMenu()
  else void openMenu('first')
}

// Enter/Space reach toggle() through the native button click.
function onButtonKeydown(event: KeyboardEvent) {
  if (event.key === 'ArrowDown') {
    event.preventDefault()
    void openMenu('first')
  } else if (event.key === 'ArrowUp') {
    event.preventDefault()
    void openMenu('last')
  }
}

function onMenuKeydown(event: KeyboardEvent) {
  const list = items()
  if (!list.length) return
  const index = list.indexOf(document.activeElement as HTMLElement)
  const move = (to: number) => {
    event.preventDefault()
    list[(to + list.length) % list.length]?.focus()
  }
  switch (event.key) {
    case 'ArrowDown': move(index + 1); break
    case 'ArrowUp': move(index < 0 ? list.length - 1 : index - 1); break
    case 'Home': move(0); break
    case 'End': move(list.length - 1); break
    case 'Escape':
      event.preventDefault()
      closeMenu()
      break
    case 'Tab':
      closeMenu(false)
      break
  }
}

function onDocumentPointer(event: Event) {
  if (rootRef.value && !rootRef.value.contains(event.target as Node)) closeMenu(false)
}

watch(open, (isOpen) => {
  if (isOpen) document.addEventListener('pointerdown', onDocumentPointer)
  else document.removeEventListener('pointerdown', onDocumentPointer)
})
onBeforeUnmount(() => document.removeEventListener('pointerdown', onDocumentPointer))

async function activate(item: MenuItem) {
  if (item.disabled) return
  closeMenu()
  if (item.key === 'scorm') {
    emit('scorm')
    return
  }
  // One download at a time: say so instead of silently closing.
  if (downloading.value) {
    toast.info(t('exports.busy'))
    return
  }
  const name = await download(props.planId, item.key, props.planTitle)
  if (name) toast.success(t('exports.done', { name }))
  else if (error.value) toast.error(error.value)
}
</script>

<template>
  <div ref="rootRef" class="relative inline-block text-left" data-testid="plan-export-menu">
    <button
      :id="`${uid}-button`"
      ref="buttonRef"
      type="button"
      class="inline-flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium rounded-lg text-gray-700 hover:bg-gray-100 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-gray-500 min-h-[36px]"
      aria-haspopup="menu"
      :aria-expanded="open ? 'true' : 'false'"
      :aria-controls="`${uid}-menu`"
      :aria-busy="downloading ? 'true' : 'false'"
      @click="toggle"
      @keydown="onButtonKeydown"
    >
      <svg
        v-if="downloading"
        class="animate-spin h-4 w-4"
        xmlns="http://www.w3.org/2000/svg"
        fill="none"
        viewBox="0 0 24 24"
        aria-hidden="true"
      >
        <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
        <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"></path>
      </svg>
      <span>{{ downloading ? t('exports.downloading') : t('exports.button') }}</span>
      <span aria-hidden="true" class="text-xs">▾</span>
    </button>

    <div
      v-show="open"
      :id="`${uid}-menu`"
      ref="menuRef"
      role="menu"
      :aria-labelledby="`${uid}-button`"
      class="absolute right-0 z-40 mt-1 w-72 max-w-[calc(100vw-2rem)] origin-top-right rounded-xl border border-gray-200 bg-white py-1 shadow-lg"
      @keydown="onMenuKeydown"
    >
      <div
        v-for="(group, gi) in groups"
        :key="group.key"
        role="group"
        :aria-label="t(`exports.groups.${group.key}`)"
        :class="gi > 0 ? 'border-t border-gray-100 mt-1 pt-1' : ''"
      >
        <p aria-hidden="true" class="px-3 pt-1.5 pb-0.5 text-[11px] font-semibold uppercase tracking-wide text-gray-500">
          {{ t(`exports.groups.${group.key}`) }}
        </p>
        <button
          v-for="item in group.items"
          :key="item.key"
          type="button"
          role="menuitem"
          tabindex="-1"
          :data-format="item.key"
          :aria-disabled="item.disabled ? 'true' : undefined"
          class="flex w-full flex-col items-start px-3 py-2 text-left min-h-[44px] focus:outline-none focus:bg-primary-50 hover:bg-gray-50"
          :class="item.disabled ? 'cursor-not-allowed opacity-50' : ''"
          @click="activate(item)"
        >
          <span class="text-sm font-medium text-gray-900">{{ t(`exports.formats.${item.key}`) }}</span>
          <span class="text-xs text-gray-500">
            {{ item.disabled ? t('exports.noQuestions') : t(`exports.hints.${item.key}`) }}
            <template v-if="hasAnswerKey(item.key) && !item.disabled"> · {{ t('exports.answerKeyNote') }}</template>
          </span>
        </button>
      </div>
    </div>
  </div>
</template>
