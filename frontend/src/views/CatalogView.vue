<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { api } from '@/api/client'
import type { BibRecord } from '@/api/types'

const records = ref<BibRecord[]>([])
const query = ref('')
const error = ref('')
const loading = ref(true)

// Kliensoldali szűrés (a szerveroldali teljes szöveges keresés a 2.1 fázis).
const filtered = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (!q) return records.value
  return records.value.filter((r) =>
    [r.title, r.author, r.isbn].some((f) => f?.toLowerCase().includes(q)),
  )
})

onMounted(async () => {
  try {
    records.value = await api.get<BibRecord[]>('/catalog/records?limit=200')
  } catch {
    error.value = 'load'
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <section class="space-y-4">
    <div class="flex items-center justify-between">
      <h1 class="text-2xl font-semibold">{{ $t('catalog.heading') }}</h1>
    </div>

    <input v-model="query" class="input max-w-md" :placeholder="$t('ui.searchPlaceholder')" />

    <p v-if="loading" class="text-slate-500">{{ $t('common.loading') }}</p>
    <p v-else-if="error" class="text-red-600">{{ $t('ui.loadError') }}</p>
    <p v-else-if="filtered.length === 0" class="text-slate-500">{{ $t('ui.noResults') }}</p>

    <div v-else class="overflow-hidden rounded-lg border border-slate-200 bg-white">
      <table class="w-full text-sm">
        <thead class="bg-slate-50 text-left text-slate-500">
          <tr>
            <th class="px-4 py-2 font-medium">{{ $t('catalog.title') }}</th>
            <th class="px-4 py-2 font-medium">{{ $t('catalog.author') }}</th>
            <th class="hidden px-4 py-2 font-medium sm:table-cell">{{ $t('catalog.isbn') }}</th>
            <th class="hidden px-4 py-2 font-medium sm:table-cell">
              {{ $t('catalog.publicationYear') }}
            </th>
            <th class="px-4 py-2"></th>
          </tr>
        </thead>
        <tbody class="divide-y divide-slate-100">
          <tr v-for="r in filtered" :key="r.id" class="hover:bg-slate-50">
            <td class="px-4 py-2 font-medium">{{ r.title }}</td>
            <td class="px-4 py-2 text-slate-600">{{ r.author ?? '—' }}</td>
            <td class="hidden px-4 py-2 text-slate-600 sm:table-cell">{{ r.isbn ?? '—' }}</td>
            <td class="hidden px-4 py-2 text-slate-600 sm:table-cell">
              {{ r.publication_year ?? '—' }}
            </td>
            <td class="px-4 py-2 text-right">
              <RouterLink class="btn-secondary" :to="{ name: 'record', params: { id: r.id } }">
                {{ $t('ui.open') }}
              </RouterLink>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
