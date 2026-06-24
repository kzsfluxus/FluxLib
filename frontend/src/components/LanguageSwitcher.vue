<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { SUPPORTED_LOCALES, setLocale, type Locale } from '@/i18n'

const { locale } = useI18n()

// A nyelvek saját nyelvükön megnevezve.
const LABELS: Record<Locale, string> = {
  en: 'English',
  hu: 'Magyar',
  fr: 'Français',
  de: 'Deutsch',
}

function onChange(event: Event) {
  setLocale((event.target as HTMLSelectElement).value as Locale)
}
</script>

<template>
  <select
    class="rounded-md border border-slate-300 bg-white px-2 py-1 text-sm"
    :value="locale"
    :aria-label="$t('nav.language')"
    @change="onChange"
  >
    <option v-for="code in SUPPORTED_LOCALES" :key="code" :value="code">
      {{ LABELS[code] }}
    </option>
  </select>
</template>
