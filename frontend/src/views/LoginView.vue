<script setup lang="ts">
import { ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useAuthStore } from '@/stores/auth'
import { ApiError } from '@/api/client'
import LanguageSwitcher from '@/components/LanguageSwitcher.vue'

const { t } = useI18n()
const auth = useAuthStore()
const router = useRouter()
const route = useRoute()

const username = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)

async function submit() {
  error.value = ''
  busy.value = true
  try {
    await auth.login(username.value, password.value)
    const redirect = (route.query.redirect as string) || '/catalog'
    router.push(redirect)
  } catch (e) {
    error.value =
      e instanceof ApiError && e.status === 401
        ? t('auth.invalidCredentials')
        : t('ui.actionError')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="flex min-h-screen items-center justify-center bg-slate-50 px-4">
    <div class="w-full max-w-sm">
      <div class="mb-4 flex items-center justify-between">
        <h1 class="text-xl font-semibold text-brand-700">{{ $t('app.title') }}</h1>
        <LanguageSwitcher />
      </div>
      <form class="card space-y-4" @submit.prevent="submit">
        <div>
          <label class="label" for="username">{{ $t('auth.username') }}</label>
          <input id="username" v-model="username" class="input" autocomplete="username" required />
        </div>
        <div>
          <label class="label" for="password">{{ $t('auth.password') }}</label>
          <input
            id="password"
            v-model="password"
            type="password"
            class="input"
            autocomplete="current-password"
            required
          />
        </div>
        <p v-if="error" class="text-sm text-red-600">{{ error }}</p>
        <button class="btn-primary w-full" type="submit" :disabled="busy">
          {{ $t('auth.signIn') }}
        </button>
      </form>
    </div>
  </div>
</template>
