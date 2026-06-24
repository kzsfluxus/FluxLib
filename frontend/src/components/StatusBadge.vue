<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps<{
  type: 'copy' | 'membership'
  status: string
}>()

const { t } = useI18n()

const TONES: Record<string, string> = {
  green: 'bg-emerald-100 text-emerald-800',
  amber: 'bg-amber-100 text-amber-800',
  blue: 'bg-blue-100 text-blue-800',
  red: 'bg-red-100 text-red-800',
  slate: 'bg-slate-100 text-slate-700',
}

const COPY_TONE: Record<string, string> = {
  available: 'green',
  on_loan: 'amber',
  reserved: 'blue',
  withdrawn: 'slate',
  lost: 'red',
}
const MEMBERSHIP_TONE: Record<string, string> = {
  active: 'green',
  suspended: 'amber',
  expired: 'red',
}

const tone = computed(() => {
  const map = props.type === 'copy' ? COPY_TONE : MEMBERSHIP_TONE
  return TONES[map[props.status] ?? 'slate']
})

const label = computed(() => {
  const ns = props.type === 'copy' ? 'copyStatus' : 'membershipStatus'
  return t(`${ns}.${props.status}`)
})
</script>

<template>
  <span :class="['inline-block rounded-full px-2 py-0.5 text-xs font-medium', tone]">
    {{ label }}
  </span>
</template>
