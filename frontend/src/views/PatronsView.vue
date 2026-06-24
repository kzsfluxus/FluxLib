<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { api } from '@/api/client'
import type { Reader } from '@/api/types'
import StatusBadge from '@/components/StatusBadge.vue'

const readers = ref<Reader[]>([])
const query = ref('')
const error = ref('')
const loading = ref(true)

const filtered = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (!q) return readers.value
  return readers.value.filter((r) =>
    [r.full_name, r.email].some((f) => f?.toLowerCase().includes(q)),
  )
})

onMounted(async () => {
  try {
    readers.value = await api.get<Reader[]>('/readers?limit=200')
  } catch {
    error.value = 'load'
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <section class="space-y-4">
    <h1 class="text-2xl font-semibold">{{ $t('patron.heading') }}</h1>

    <input v-model="query" class="input max-w-md" :placeholder="$t('ui.searchPlaceholder')" />

    <p v-if="loading" class="text-slate-500">{{ $t('common.loading') }}</p>
    <p v-else-if="error" class="text-red-600">{{ $t('ui.loadError') }}</p>
    <p v-else-if="filtered.length === 0" class="text-slate-500">{{ $t('ui.noResults') }}</p>

    <div v-else class="overflow-hidden rounded-lg border border-slate-200 bg-white">
      <table class="w-full text-sm">
        <thead class="bg-slate-50 text-left text-slate-500">
          <tr>
            <th class="px-4 py-2 font-medium">{{ $t('patron.fullName') }}</th>
            <th class="hidden px-4 py-2 font-medium sm:table-cell">{{ $t('patron.email') }}</th>
            <th class="px-4 py-2 font-medium">{{ $t('patron.membershipStatus') }}</th>
            <th class="px-4 py-2"></th>
          </tr>
        </thead>
        <tbody class="divide-y divide-slate-100">
          <tr v-for="r in filtered" :key="r.id" class="hover:bg-slate-50">
            <td class="px-4 py-2 font-medium">
              {{ r.full_name }}
              <span v-if="r.is_minor" class="ml-1 text-xs text-amber-700">
                ({{ $t('patron.minorNotice') }})
              </span>
            </td>
            <td class="hidden px-4 py-2 text-slate-600 sm:table-cell">{{ r.email ?? '—' }}</td>
            <td class="px-4 py-2">
              <StatusBadge type="membership" :status="r.membership_status" />
            </td>
            <td class="px-4 py-2 text-right">
              <RouterLink class="btn-secondary" :to="{ name: 'patron', params: { id: r.id } }">
                {{ $t('ui.open') }}
              </RouterLink>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
