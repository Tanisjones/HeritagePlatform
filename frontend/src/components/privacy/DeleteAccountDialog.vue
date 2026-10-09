<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { trapTabKey } from '@/utils/focusTrap'
import { DELETE_CONFIRM_WORD, classifyDeleteError, normalizeConfirmWord, privacyService } from '@/services/privacy'
import BaseSpinner from '@/components/common/BaseSpinner.vue'

/**
 * "Eliminar mi cuenta" confirmation (RGPD art. 17 / LOPDP art. 15). A modal
 * dialog: focus moves to the password field, Tab stays inside, Esc and
 * "Cancelar" close it and focus returns to the opener (the parent owns that).
 * Before confirming it spells out what is deleted and what stays (published,
 * CC-licensed content is kept without the person's name). The server checks
 * both the password and the confirmation word; emits `deleted` on 204.
 */
const emit = defineEmits<{ close: []; deleted: [] }>()
const { t } = useI18n()

const dialogEl = ref<HTMLElement | null>(null)
const passwordEl = ref<HTMLInputElement | null>(null)
const password = ref('')
const confirmWord = ref('')
const submitting = ref(false)
const attempted = ref(false)
const passwordError = ref('')
const confirmError = ref('')
const formError = ref('')
/** The server's own explanation of a blocked deletion (names the studies/groups). */
const formDetail = ref('')

// The field only looks upper-case (CSS): compare and send it normalized.
const confirmMatches = computed(() => normalizeConfirmWord(confirmWord.value) === DELETE_CONFIRM_WORD)
const passwordMissing = computed(() => !password.value)
const showPasswordError = computed(() => (attempted.value && passwordMissing.value) || !!passwordError.value)
const showConfirmError = computed(() => (attempted.value && !confirmMatches.value) || !!confirmError.value)

const passwordMessage = computed(() => passwordError.value || t('privacy.delete.errors.passwordRequired'))
const confirmMessage = computed(() => confirmError.value || t('privacy.delete.errors.confirmWord', { word: DELETE_CONFIRM_WORD }))

onMounted(async () => {
  await nextTick()
  passwordEl.value?.focus()
})

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && !submitting.value) {
    event.preventDefault()
    emit('close')
    return
  }
  trapTabKey(event, dialogEl.value)
}

// Background scroll stays put while the dialog is open.
document.documentElement.classList.add('overflow-hidden')
onBeforeUnmount(() => document.documentElement.classList.remove('overflow-hidden'))

async function submit() {
  if (submitting.value) return
  attempted.value = true
  passwordError.value = ''
  confirmError.value = ''
  formError.value = ''
  formDetail.value = ''
  if (passwordMissing.value) {
    passwordEl.value?.focus()
    return
  }
  if (!confirmMatches.value) {
    document.getElementById('delete-account-confirm')?.focus()
    return
  }
  submitting.value = true
  try {
    await privacyService.deleteAccount({ password: password.value, confirm: normalizeConfirmWord(confirmWord.value) })
    emit('deleted')
  } catch (err) {
    // Known errors are shown in the UI language (the server answers in
    // Spanish); a blocked deletion also shows the server's detail, which names
    // what is in the way.
    const e = classifyDeleteError(err)
    if (e.kind === 'password') {
      passwordError.value = t('privacy.delete.errors.wrongPassword')
      await nextTick()
      passwordEl.value?.focus()
    } else if (e.kind === 'confirm') {
      confirmError.value = t('privacy.delete.errors.confirmWord', { word: DELETE_CONFIRM_WORD })
    } else if (e.kind === 'blocked') {
      if (e.code === 'sole_study_lead') formError.value = t('privacy.delete.errors.soleStudyLead')
      else if (e.code === 'owns_groups') formError.value = t('privacy.delete.errors.ownsGroups')
      if (formError.value) formDetail.value = e.message
      else formError.value = e.message
    } else if (e.kind === 'throttled') {
      formError.value = t('privacy.delete.errors.throttled')
    } else {
      formError.value = e.message || t('privacy.delete.errors.generic')
    }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-[80] flex items-end sm:items-center justify-center bg-black/50 p-0 sm:p-4" @keydown="onKeydown">
      <section
        ref="dialogEl"
        role="dialog"
        aria-modal="true"
        aria-labelledby="delete-account-title"
        aria-describedby="delete-account-intro"
        tabindex="-1"
        class="w-full sm:max-w-lg max-h-[92dvh] overflow-y-auto rounded-t-2xl sm:rounded-2xl bg-white p-5 sm:p-6 shadow-2xl focus:outline-none"
        style="padding-bottom: max(1.25rem, env(safe-area-inset-bottom))"
        data-testid="delete-account-dialog"
      >
        <h2 id="delete-account-title" class="text-xl font-bold text-gray-900">{{ t('privacy.delete.title') }}</h2>
        <p id="delete-account-intro" class="mt-2 text-sm text-gray-700">{{ t('privacy.delete.intro') }}</p>

        <h3 class="mt-4 text-sm font-semibold font-sans text-gray-900">{{ t('privacy.delete.deletedTitle') }}</h3>
        <ul class="mt-1 list-disc pl-5 text-sm text-gray-700 space-y-1">
          <li>{{ t('privacy.delete.effects.account') }}</li>
          <li>{{ t('privacy.delete.effects.research') }}</li>
          <li>{{ t('privacy.delete.effects.groups') }}</li>
          <li>{{ t('privacy.delete.effects.personal') }}</li>
          <li>{{ t('privacy.delete.effects.drafts') }}</li>
        </ul>
        <h3 class="mt-3 text-sm font-semibold font-sans text-gray-900">{{ t('privacy.delete.keptTitle') }}</h3>
        <ul class="mt-1 list-disc pl-5 text-sm text-gray-700 space-y-1">
          <li>{{ t('privacy.delete.effects.contributions') }}</li>
          <li>{{ t('privacy.delete.effects.inquiry') }}</li>
        </ul>
        <p class="mt-3 text-sm font-medium text-red-800">{{ t('privacy.delete.irreversible') }}</p>

        <form class="mt-4 space-y-4" novalidate @submit.prevent="submit">
          <div>
            <label for="delete-account-password" class="block text-sm font-medium text-gray-800">{{ t('privacy.delete.password') }}</label>
            <input
              id="delete-account-password"
              ref="passwordEl"
              v-model="password"
              type="password"
              autocomplete="current-password"
              required
              aria-required="true"
              :aria-invalid="showPasswordError ? 'true' : 'false'"
              :aria-describedby="showPasswordError ? 'delete-account-password-error' : undefined"
              class="mt-1 w-full min-h-11 rounded-lg border px-3 py-2 focus:outline-none focus:ring-2 focus:ring-primary-500"
              :class="showPasswordError ? 'border-red-600' : 'border-gray-300'"
            />
            <p v-if="showPasswordError" id="delete-account-password-error" class="mt-1 text-sm text-red-700" data-testid="delete-password-error">
              {{ passwordMessage }}
            </p>
          </div>
          <div>
            <label for="delete-account-confirm" class="block text-sm font-medium text-gray-800">
              {{ t('privacy.delete.confirmLabel', { word: DELETE_CONFIRM_WORD }) }}
            </label>
            <input
              id="delete-account-confirm"
              v-model="confirmWord"
              type="text"
              autocomplete="off"
              autocapitalize="characters"
              spellcheck="false"
              required
              aria-required="true"
              :aria-invalid="showConfirmError ? 'true' : 'false'"
              :aria-describedby="showConfirmError ? 'delete-account-confirm-hint delete-account-confirm-error' : 'delete-account-confirm-hint'"
              class="mt-1 w-full min-h-11 rounded-lg border px-3 py-2 font-mono uppercase focus:outline-none focus:ring-2 focus:ring-primary-500"
              :class="showConfirmError ? 'border-red-600' : 'border-gray-300'"
            />
            <p id="delete-account-confirm-hint" class="mt-1 text-xs text-gray-600">{{ t('privacy.delete.confirmHint', { word: DELETE_CONFIRM_WORD }) }}</p>
            <p v-if="showConfirmError" id="delete-account-confirm-error" class="mt-1 text-sm text-red-700" data-testid="delete-confirm-error">
              {{ confirmMessage }}
            </p>
          </div>

          <div v-if="formError" class="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800" role="alert" data-testid="delete-form-error">
            <p>{{ formError }}</p>
            <p v-if="formDetail" class="mt-1 text-red-900" data-testid="delete-form-detail">{{ formDetail }}</p>
          </div>

          <div class="flex flex-col-reverse sm:flex-row sm:justify-end gap-2 pt-2">
            <button
              type="button"
              class="min-h-11 px-4 rounded-lg border border-gray-300 bg-white font-medium text-gray-800 hover:bg-gray-50"
              :disabled="submitting"
              data-testid="delete-cancel"
              @click="emit('close')"
            >
              {{ t('common.cancel') }}
            </button>
            <button
              type="submit"
              class="min-h-11 px-4 rounded-lg bg-red-700 font-semibold text-white hover:bg-red-800 disabled:opacity-60 inline-flex items-center justify-center gap-2"
              :disabled="submitting"
              :aria-busy="submitting ? 'true' : 'false'"
              data-testid="delete-submit"
            >
              <BaseSpinner v-if="submitting" class="h-4 w-4 text-white" />
              {{ submitting ? t('privacy.delete.deleting') : t('privacy.delete.submit') }}
            </button>
          </div>
        </form>
      </section>
    </div>
  </Teleport>
</template>
