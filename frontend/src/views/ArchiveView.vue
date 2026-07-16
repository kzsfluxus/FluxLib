<script setup lang="ts">
import { ref, watch, onMounted, onBeforeUnmount } from 'vue'
import { searchArchive, type ArchiveSearchMode } from '@/api/archive'
import type { ArchiveSearchHit } from '@/api/types'

// Különgyűjteményi kereső (4.6): természetes nyelvű, szemantikus keresés az
// archivált webes tartalmakban (4.5 végpontok). Az alapmód a szemantikus —
// a kutató kérdésként/leírásként fogalmaz —, a teljes szöveges mód kiegészítő.
const modes: ArchiveSearchMode[] = ['semantic', 'text']
const mode = ref<ArchiveSearchMode>('semantic')
const query = ref('')

const results = ref<ArchiveSearchHit[]>([])
const loading = ref(false)
const error = ref('')
const unavailable = ref(false) // 503: embedding-modell nem elérhető
const searched = ref(false)

let debounce: ReturnType<typeof setTimeout> | undefined
let seq = 0 // versenyhelyzet-védelem

async function load() {
  const mine = ++seq
  const q = query.value.trim()
  error.value = ''
  unavailable.value = false
  if (!q) {
    results.value = []
    searched.value = false
    loading.value = false
    return
  }
  loading.value = true
  try {
    const hits = await searchArchive(q, mode.value)
    if (mine !== seq) return
    results.value = hits
    searched.value = true
  } catch (e: unknown) {
    if (mine !== seq) return
    if ((e as { status?: number }).status === 503) unavailable.value = true
    else error.value = 'load'
  } finally {
    if (mine === seq) loading.value = false
  }
}

function setMode(m: ArchiveSearchMode) {
  if (mode.value !== m) mode.value = m
}

function similarity(hit: ArchiveSearchHit): string | null {
  return hit.score !== undefined ? `${Math.round(hit.score * 100)}%` : null
}

function day(timestamp: string): string {
  return timestamp.slice(0, 10)
}

watch(query, () => {
  if (debounce) clearTimeout(debounce)
  debounce = setTimeout(() => void load(), 300)
})
watch(mode, () => void load())

onMounted(load)
onBeforeUnmount(() => {
  if (debounce) clearTimeout(debounce)
})
</script>

<template>
  <section class="space-y-4">
    <div>
      <h1 class="text-2xl font-semibold">{{ $t('archive.heading') }}</h1>
      <p class="mt-1 text-sm text-slate-500">{{ $t('archive.intro') }}</p>
    </div>

    <div class="flex flex-wrap items-center gap-3">
      <!-- Mód-választó: szemantikus (alap) / teljes szöveges -->
      <div class="inline-flex overflow-hidden rounded-lg border border-slate-200 text-sm">
        <button
          v-for="m in modes"
          :key="m"
          class="px-3 py-1.5"
          :class="mode === m ? 'bg-blue-600 text-white' : 'bg-white text-slate-600 hover:bg-slate-50'"
          @click="setMode(m)"
        >
          {{ m === 'semantic' ? $t('search.semantic') : $t('archive.textMode') }}
        </button>
      </div>
      <input
        v-model="query"
        class="input max-w-xl flex-1"
        :placeholder="$t('archive.placeholder')"
      />
    </div>

    <div class="space-y-3">
      <p v-if="loading" class="text-slate-500">{{ $t('common.loading') }}</p>
      <p v-else-if="unavailable" class="text-amber-700">{{ $t('archive.unavailable') }}</p>
      <p v-else-if="error" class="text-red-600">{{ $t('ui.loadError') }}</p>
      <p v-else-if="!searched" class="text-slate-500">{{ $t('search.hint') }}</p>
      <p v-else-if="results.length === 0" class="text-slate-500">{{ $t('ui.noResults') }}</p>
      <ul v-else class="space-y-2">
        <li
          v-for="hit in results"
          :key="hit.id"
          class="rounded-lg border border-slate-200 bg-white p-4 hover:bg-slate-50"
        >
          <div class="flex flex-wrap items-baseline justify-between gap-2">
            <RouterLink
              class="font-medium text-blue-700 hover:underline"
              :to="{ name: 'archiveDocument', params: { id: hit.id } }"
            >
              {{ hit.title ?? hit.url }}
            </RouterLink>
            <span v-if="similarity(hit)" class="shrink-0 text-sm font-medium text-emerald-700">
              {{ $t('archive.score') }}: {{ similarity(hit) }}
            </span>
          </div>
          <p class="mt-1 truncate text-xs text-slate-400">{{ hit.url }}</p>
          <p class="mt-1 text-xs text-slate-500">
            <span
              class="mr-2 rounded bg-slate-100 px-1.5 py-0.5"
              :title="$t(`archiveStatus.${hit.status}`)"
            >
              {{ $t(`archiveStatus.${hit.status}`) }}
            </span>
            {{ $t('archive.archivedAt') }}: {{ day(hit.extracted_at) }}
          </p>
        </li>
      </ul>
    </div>
  </section>
</template>
