<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '@/api/client'
import type { BibRecordDetail } from '@/api/types'
import StatusBadge from '@/components/StatusBadge.vue'

const route = useRoute()
const record = ref<BibRecordDetail | null>(null)
const error = ref('')
const loading = ref(true)

onMounted(async () => {
  try {
    record.value = await api.get<BibRecordDetail>(`/catalog/records/${route.params.id}`)
  } catch {
    error.value = 'load'
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <section class="space-y-5">
    <RouterLink class="text-sm text-brand-700" :to="{ name: 'catalog' }">
      ← {{ $t('catalog.heading') }}
    </RouterLink>

    <p v-if="loading" class="text-slate-500">{{ $t('common.loading') }}</p>
    <p v-else-if="error || !record" class="text-red-600">{{ $t('ui.loadError') }}</p>

    <template v-else>
      <div>
        <h1 class="text-2xl font-semibold">{{ record.title }}</h1>
        <p class="text-slate-600">{{ record.author ?? '—' }}</p>
      </div>

      <dl class="card grid grid-cols-1 gap-x-8 gap-y-2 sm:grid-cols-2">
        <div class="flex justify-between gap-4">
          <dt class="text-slate-500">{{ $t('catalog.publisher') }}</dt>
          <dd>{{ record.publisher ?? '—' }}</dd>
        </div>
        <div class="flex justify-between gap-4">
          <dt class="text-slate-500">{{ $t('catalog.publicationYear') }}</dt>
          <dd>{{ record.publication_year ?? '—' }}</dd>
        </div>
        <div class="flex justify-between gap-4">
          <dt class="text-slate-500">{{ $t('catalog.isbn') }}</dt>
          <dd>{{ record.isbn ?? '—' }}</dd>
        </div>
        <div class="flex justify-between gap-4">
          <dt class="text-slate-500">{{ $t('catalog.language') }}</dt>
          <dd>{{ record.language ?? '—' }}</dd>
        </div>
      </dl>

      <p v-if="record.description" class="text-slate-700">{{ record.description }}</p>

      <div>
        <h2 class="mb-2 text-lg font-semibold">{{ $t('catalog.copies') }}</h2>
        <p v-if="record.instances.length === 0" class="text-slate-500">{{ $t('ui.noCopies') }}</p>
        <div v-else class="overflow-hidden rounded-lg border border-slate-200 bg-white">
          <table class="w-full text-sm">
            <thead class="bg-slate-50 text-left text-slate-500">
              <tr>
                <th class="px-4 py-2 font-medium">{{ $t('catalog.barcode') }}</th>
                <th class="px-4 py-2 font-medium">{{ $t('common.status') }}</th>
                <th class="px-4 py-2"></th>
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-100">
              <tr v-for="c in record.instances" :key="c.id">
                <td class="px-4 py-2 font-mono">{{ c.barcode }}</td>
                <td class="px-4 py-2"><StatusBadge type="copy" :status="c.status" /></td>
                <td class="px-4 py-2 text-right">
                  <RouterLink
                    v-if="c.status === 'available'"
                    class="btn-primary"
                    :to="{ name: 'circulation', query: { instance: c.id, barcode: c.barcode } }"
                  >
                    {{ $t('loan.checkOut') }}
                  </RouterLink>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </section>
</template>
