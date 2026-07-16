<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { getArchiveDocument } from '@/api/archive'
import type { ArchiveDocument } from '@/api/types'

// Archivált dokumentum nézete (4.6): a kinyert szöveg a hozzá társított
// AI-metaadattal — kulcsszavak, névelemek, téma (4.4) és Dublin Core (4.5).
const route = useRoute()
const doc = ref<ArchiveDocument | null>(null)
const loading = ref(true)
const error = ref('')

onMounted(async () => {
  try {
    doc.value = await getArchiveDocument(route.params.id as string)
  } catch {
    error.value = 'load'
  } finally {
    loading.value = false
  }
})

function day(timestamp: string): string {
  return timestamp.slice(0, 10)
}

// A DCMI-elemek megjelenítési sorrendje (a kitöltetlenek kimaradnak).
const dcOrder = [
  'title', 'creator', 'date', 'language', 'publisher', 'description',
  'subject', 'coverage', 'source', 'identifier', 'format', 'type',
]

function dcEntries(dc: Record<string, string[]>): [string, string][] {
  return dcOrder
    .filter((key) => dc[key]?.length)
    .map((key) => [key, dc[key].join('; ')])
}
</script>

<template>
  <section class="space-y-4">
    <RouterLink class="text-sm text-blue-600 hover:underline" :to="{ name: 'archive' }">
      ← {{ $t('common.back') }}
    </RouterLink>

    <p v-if="loading" class="text-slate-500">{{ $t('common.loading') }}</p>
    <p v-else-if="error || !doc" class="text-red-600">{{ $t('ui.loadError') }}</p>

    <template v-else>
      <div>
        <h1 class="text-2xl font-semibold">{{ doc.title ?? doc.url }}</h1>
        <p class="mt-1 text-sm text-slate-500">
          <span class="mr-2 rounded bg-slate-100 px-1.5 py-0.5 text-xs">
            {{ $t(`archiveStatus.${doc.status}`) }}
          </span>
          {{ $t('archive.archivedAt') }}: {{ day(doc.extracted_at) }} ·
          <a class="text-blue-600 hover:underline" :href="doc.url" target="_blank" rel="noopener">
            {{ $t('archive.openOriginal') }}
          </a>
        </p>
      </div>

      <!-- Kulcsszavak + téma (4.4) -->
      <div v-if="doc.keywords?.length || doc.topic" class="space-y-2">
        <h2 class="text-sm font-semibold uppercase tracking-wide text-slate-500">
          {{ $t('archive.keywords') }}
        </h2>
        <div class="flex flex-wrap gap-1.5">
          <span
            v-for="k in doc.keywords ?? []"
            :key="k.keyword"
            class="rounded-full bg-blue-50 px-2.5 py-0.5 text-sm text-blue-700"
            :title="`${Math.round(k.score * 100)}%`"
          >
            {{ k.keyword }}
          </span>
          <span
            v-if="doc.topic"
            class="rounded-full bg-violet-50 px-2.5 py-0.5 text-sm text-violet-700"
          >
            {{ $t('archive.topic') }}: {{ doc.topic.label }}
          </span>
        </div>
      </div>

      <!-- Névelemek (4.4) -->
      <div v-if="doc.entities?.length" class="space-y-2">
        <h2 class="text-sm font-semibold uppercase tracking-wide text-slate-500">
          {{ $t('archive.entities') }}
        </h2>
        <div class="flex flex-wrap gap-1.5">
          <span
            v-for="e in doc.entities"
            :key="`${e.label}:${e.text}`"
            class="rounded bg-slate-100 px-2 py-0.5 text-sm text-slate-700"
          >
            {{ e.text }} <span class="text-xs text-slate-400">{{ e.label }}</span>
          </span>
        </div>
      </div>

      <!-- Dublin Core (4.5) -->
      <div v-if="doc.dublin_core" class="space-y-2">
        <h2 class="text-sm font-semibold uppercase tracking-wide text-slate-500">
          {{ $t('archive.dublinCore') }}
        </h2>
        <dl class="overflow-hidden rounded-lg border border-slate-200 bg-white text-sm">
          <div
            v-for="[key, value] in dcEntries(doc.dublin_core)"
            :key="key"
            class="flex gap-4 border-b border-slate-100 px-4 py-2 last:border-b-0"
          >
            <dt class="w-28 shrink-0 font-medium text-slate-500">{{ key }}</dt>
            <dd class="text-slate-700">{{ value }}</dd>
          </div>
        </dl>
      </div>

      <!-- Kinyert szöveg (4.2/4.3) -->
      <div v-if="doc.text" class="space-y-2">
        <h2 class="text-sm font-semibold uppercase tracking-wide text-slate-500">
          {{ $t('archive.fullText') }}
        </h2>
        <div
          class="max-h-96 overflow-y-auto whitespace-pre-wrap rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-700"
        >{{ doc.text }}</div>
      </div>
    </template>
  </section>
</template>
