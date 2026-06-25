<script setup lang="ts">
import { ref, reactive, watch, onMounted, onBeforeUnmount } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '@/api/client'
import type { BrowseResponse, FacetBucket, FacetField } from '@/api/types'

// Fazettás böngészés (2.2): szerveroldali szűrés szerző / kiadási év / nyelv /
// elérhetőség szerint + opcionális ékezet-toleráns FTS (q), fazetta-számokkal.
const { t } = useI18n()

type Filters = {
  author: string
  publication_year: string
  language: string
  availability: string
}
const filters = reactive<Filters>({
  author: '',
  publication_year: '',
  language: '',
  availability: '',
})
const query = ref('')
const data = ref<BrowseResponse | null>(null)
const error = ref('')
const loading = ref(true)

let debounce: ReturnType<typeof setTimeout> | undefined
let seq = 0 // versenyhelyzet-védelem: csak a legutóbbi válasz számít

async function load() {
  const mine = ++seq
  loading.value = true
  error.value = ''
  const params = new URLSearchParams()
  const q = query.value.trim()
  if (q) params.set('q', q)
  for (const key of Object.keys(filters) as (keyof Filters)[]) {
    if (filters[key]) params.set(key, filters[key])
  }
  params.set('limit', '200')
  try {
    const res = await api.get<BrowseResponse>(`/catalog/browse?${params.toString()}`)
    if (mine === seq) data.value = res
  } catch {
    if (mine === seq) error.value = 'load'
  } finally {
    if (mine === seq) loading.value = false
  }
}

// A fazetta-érték kattintásra ki/bekapcsol (toggle).
function toggle(field: FacetField, value: string) {
  filters[field as keyof Filters] = filters[field as keyof Filters] === value ? '' : value
}

function isActive(field: FacetField, value: string) {
  return filters[field as keyof Filters] === value
}

const hasFilters = () =>
  !!(filters.author || filters.publication_year || filters.language || filters.availability)

function clearFilters() {
  filters.author = ''
  filters.publication_year = ''
  filters.language = ''
  filters.availability = ''
}

function facetLabel(field: FacetField, value: string) {
  if (field === 'availability') return value === 'available' ? t('facet.available') : t('facet.unavailable')
  return value
}

// A fazetta-csoportok megjelenítési sorrendje és fejléce.
const groups: { field: FacetField; heading: string }[] = [
  { field: 'author', heading: 'catalog.author' },
  { field: 'publication_year', heading: 'catalog.publicationYear' },
  { field: 'language', heading: 'catalog.language' },
  { field: 'availability', heading: 'catalog.availability' },
]
function buckets(field: FacetField): FacetBucket[] {
  return data.value?.facets[field] ?? []
}

watch(query, () => {
  if (debounce) clearTimeout(debounce)
  debounce = setTimeout(() => void load(), 300)
})
watch(filters, () => void load())

onMounted(load)
onBeforeUnmount(() => {
  if (debounce) clearTimeout(debounce)
})
</script>

<template>
  <section class="space-y-4">
    <div class="flex items-center justify-between">
      <h1 class="text-2xl font-semibold">{{ $t('catalog.heading') }}</h1>
    </div>

    <input v-model="query" class="input max-w-md" :placeholder="$t('ui.searchPlaceholder')" />

    <div class="grid gap-6 lg:grid-cols-[16rem_1fr]">
      <!-- Fazetta-oldalsáv -->
      <aside class="space-y-4">
        <div class="flex items-center justify-between">
          <h2 class="text-sm font-semibold uppercase tracking-wide text-slate-500">
            {{ $t('facet.heading') }}
          </h2>
          <button v-if="hasFilters()" class="text-xs text-blue-600 hover:underline" @click="clearFilters">
            {{ $t('facet.clear') }}
          </button>
        </div>

        <div v-for="g in groups" :key="g.field" class="space-y-1">
          <h3 class="text-xs font-medium text-slate-400">{{ $t(g.heading) }}</h3>
          <p v-if="buckets(g.field).length === 0" class="text-xs text-slate-300">—</p>
          <ul v-else class="space-y-0.5">
            <li v-for="b in buckets(g.field)" :key="b.value">
              <button
                class="flex w-full items-center justify-between rounded px-2 py-1 text-left text-sm hover:bg-slate-100"
                :class="isActive(g.field, b.value) ? 'bg-blue-50 font-medium text-blue-700' : 'text-slate-700'"
                @click="toggle(g.field, b.value)"
              >
                <span class="truncate">{{ facetLabel(g.field, b.value) }}</span>
                <span class="ml-2 shrink-0 text-xs text-slate-400">{{ b.count }}</span>
              </button>
            </li>
          </ul>
        </div>
      </aside>

      <!-- Találatok -->
      <div class="space-y-3">
        <p v-if="loading" class="text-slate-500">{{ $t('common.loading') }}</p>
        <p v-else-if="error" class="text-red-600">{{ $t('ui.loadError') }}</p>
        <template v-else>
          <p class="text-sm text-slate-500">{{ $t('facet.results', { count: data?.total ?? 0 }) }}</p>
          <p v-if="(data?.results.length ?? 0) === 0" class="text-slate-500">{{ $t('ui.noResults') }}</p>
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
                <tr v-for="r in data?.results" :key="r.id" class="hover:bg-slate-50">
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
        </template>
      </div>
    </div>
  </section>
</template>
