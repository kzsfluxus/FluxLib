<script setup lang="ts">
import { onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import AppHeader from '@/components/AppHeader.vue'

const auth = useAuthStore()
const route = useRoute()

// Oldalfrissítés után a meglévő tokenből betöltjük a felhasználót.
onMounted(() => {
  if (auth.isAuthenticated && !auth.user) auth.fetchMe().catch(() => auth.logout())
})
</script>

<template>
  <div class="min-h-screen bg-slate-50 text-slate-900">
    <AppHeader v-if="!route.meta.public" />
    <main class="mx-auto max-w-6xl px-4 py-6">
      <RouterView />
    </main>
  </div>
</template>
