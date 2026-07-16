<script setup lang="ts">
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import LanguageSwitcher from './LanguageSwitcher.vue'

const auth = useAuthStore()
const router = useRouter()

const links = [
  { name: 'catalog', key: 'nav.catalog' },
  { name: 'patrons', key: 'nav.patrons' },
  { name: 'circulation', key: 'nav.loans' },
  { name: 'archive', key: 'nav.archive' },
]

function logout() {
  auth.logout()
  router.push({ name: 'login' })
}
</script>

<template>
  <header class="border-b border-slate-200 bg-white">
    <div class="mx-auto flex max-w-6xl flex-wrap items-center gap-4 px-4 py-3">
      <RouterLink :to="{ name: 'catalog' }" class="text-lg font-semibold text-brand-700">
        {{ $t('app.title') }}
      </RouterLink>

      <nav class="flex items-center gap-1">
        <RouterLink
          v-for="link in links"
          :key="link.name"
          :to="{ name: link.name }"
          class="rounded-md px-3 py-1.5 text-sm font-medium text-slate-600 hover:bg-slate-100"
          active-class="bg-brand-50 text-brand-700"
        >
          {{ $t(link.key) }}
        </RouterLink>
      </nav>

      <div class="ml-auto flex items-center gap-3">
        <LanguageSwitcher />
        <span v-if="auth.user" class="hidden text-sm text-slate-500 sm:inline">
          {{ $t('auth.signedInAs', { name: auth.user.username }) }}
        </span>
        <button class="btn-secondary" @click="logout">{{ $t('nav.logout') }}</button>
      </div>
    </div>
  </header>
</template>
