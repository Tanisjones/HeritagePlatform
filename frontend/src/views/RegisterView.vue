<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { authService } from '../services/api'
import { extractApiError } from '@/utils/apiError'
import AppButton from '../components/common/AppButton.vue'
import AppCard from '../components/common/AppCard.vue'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const router = useRouter()
const route = useRoute()

// Keep the page that sent the visitor here (e.g. a study's join page), so
// sign-up → login lands back on it. In-app paths only.
const redirect = typeof route.query.redirect === 'string' && /^\/(?!\/)/.test(route.query.redirect)
  ? route.query.redirect
  : undefined
const name = ref('')
const email = ref('')
const password = ref('')
const confirmPassword = ref('')
const loading = ref(false)
const error = ref('')

const handleRegister = async () => {
  if (!name.value || !email.value || !password.value || !confirmPassword.value) {
    error.value = t('auth.errors.fillAllFields')
    return
  }

  if (password.value !== confirmPassword.value) {
    error.value = t('auth.errors.passwordsDoNotMatch')
    return
  }

  try {
    loading.value = true
    error.value = ''
    
    await authService.register({
      display_name: name.value,
      email: email.value,
      password: password.value,
      password_confirm: confirmPassword.value,
      username: email.value
    })

    // Auto login or redirect to login
    router.push({ path: '/login', query: { registered: 'true', ...(redirect ? { redirect } : {}) } })
  } catch (err) {
    console.error('Registration error:', err)
    error.value = extractApiError(err, t('auth.errors.registerFailed'))
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="min-h-screen bg-gray-50 flex flex-col justify-center py-12 sm:px-6 lg:px-8">
    <div class="sm:mx-auto sm:w-full sm:max-w-md">
      <h1 class="mt-6 text-center text-3xl font-display font-bold text-gray-900">
        {{ t('auth.register.title') }}
      </h1>
      <p class="mt-2 text-center text-sm text-gray-600">
        {{ t('auth.register.alreadyHaveAccount') }}
        <router-link :to="{ path: '/login', query: redirect ? { redirect } : {} }" class="inline-block py-1 font-medium text-primary-700 hover:text-primary-600 underline">
          {{ t('auth.register.signIn') }}
        </router-link>
      </p>
    </div>

    <div class="mt-8 sm:mx-auto sm:w-full sm:max-w-md">
      <AppCard>
        <form class="space-y-6" @submit.prevent="handleRegister">
          <div>
            <label for="name" class="block text-sm font-medium text-gray-700">{{ t('auth.register.nameLabel') }}</label>
            <div class="mt-1">
              <input
                id="name"
                name="name"
                type="text"
                autocomplete="name"
                required
                v-model="name"
                class="appearance-none block w-full px-3 py-2 border border-gray-300 rounded-md shadow-sm placeholder-gray-400 focus:outline-none focus:ring-primary-500 focus:border-primary-500 sm:text-sm"
              />
            </div>
          </div>

          <div>
            <label for="email" class="block text-sm font-medium text-gray-700">{{ t('auth.register.emailLabel') }}</label>
            <div class="mt-1">
              <input
                id="email"
                name="email"
                type="email"
                autocomplete="email"
                required
                v-model="email"
                class="appearance-none block w-full px-3 py-2 border border-gray-300 rounded-md shadow-sm placeholder-gray-400 focus:outline-none focus:ring-primary-500 focus:border-primary-500 sm:text-sm"
              />
            </div>
          </div>

          <div>
            <label for="password" class="block text-sm font-medium text-gray-700">{{ t('auth.register.passwordLabel') }}</label>
            <div class="mt-1">
              <input
                id="password"
                name="password"
                type="password"
                autocomplete="new-password"
                required
                v-model="password"
                class="appearance-none block w-full px-3 py-2 border border-gray-300 rounded-md shadow-sm placeholder-gray-400 focus:outline-none focus:ring-primary-500 focus:border-primary-500 sm:text-sm"
              />
            </div>
          </div>

          <div>
            <label for="confirmPassword" class="block text-sm font-medium text-gray-700">{{ t('auth.register.confirmPasswordLabel') }}</label>
            <div class="mt-1">
              <input
                id="confirmPassword"
                name="confirmPassword"
                type="password"
                autocomplete="new-password"
                required
                v-model="confirmPassword"
                class="appearance-none block w-full px-3 py-2 border border-gray-300 rounded-md shadow-sm placeholder-gray-400 focus:outline-none focus:ring-primary-500 focus:border-primary-500 sm:text-sm"
              />
            </div>
          </div>

          <div v-if="error" class="text-red-700 text-sm text-center" role="alert">
            {{ error }}
          </div>

          <div>
            <AppButton
              type="submit"
              class="w-full flex justify-center py-2 px-4 shadow-sm text-sm font-medium"
              :disabled="loading"
            >
              {{ loading ? t('auth.register.loading') : t('auth.register.submit') }}
            </AppButton>
          </div>
          <!-- RGPD/LOPDP: inform at collection time. -->
          <p class="text-xs text-gray-600 text-center" data-testid="register-privacy-notice">
            {{ t('privacy.registerNotice') }}
            <router-link to="/privacidad" class="inline-block py-1 font-medium text-primary-700 underline">{{ t('privacy.policyLink') }}</router-link>
          </p>
        </form>
      </AppCard>
    </div>
  </div>
</template>
