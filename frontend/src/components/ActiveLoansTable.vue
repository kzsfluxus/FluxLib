<script setup lang="ts">
import type { EnrichedLoan } from '@/api/circulation'

defineProps<{
  loans: EnrichedLoan[]
  busyId: string | null
  showReader?: boolean
}>()

defineEmits<{
  (e: 'return', id: string): void
  (e: 'renew', id: string): void
}>()

function day(value: string): string {
  return value.slice(0, 10)
}

function isOverdue(loan: EnrichedLoan): boolean {
  return new Date(loan.due_date.replace(' ', 'T')) < new Date()
}
</script>

<template>
  <div class="overflow-hidden rounded-lg border border-slate-200 bg-white">
    <table class="w-full text-sm">
      <thead class="bg-slate-50 text-left text-slate-500">
        <tr>
          <th class="px-4 py-2 font-medium">{{ $t('catalog.barcode') }}</th>
          <th v-if="showReader" class="px-4 py-2 font-medium">{{ $t('patron.patron') }}</th>
          <th class="px-4 py-2 font-medium">{{ $t('loan.dueDate') }}</th>
          <th class="hidden px-4 py-2 font-medium sm:table-cell">{{ $t('loan.renewals') }}</th>
          <th class="px-4 py-2 font-medium">{{ $t('loan.overdueFine') }}</th>
          <th class="px-4 py-2"></th>
        </tr>
      </thead>
      <tbody class="divide-y divide-slate-100">
        <tr v-for="loan in loans" :key="loan.id">
          <td class="px-4 py-2 font-mono">{{ loan.barcode ?? '—' }}</td>
          <td v-if="showReader" class="px-4 py-2">{{ loan.readerName ?? '—' }}</td>
          <td class="px-4 py-2">
            <span :class="isOverdue(loan) ? 'font-medium text-red-600' : ''">
              {{ day(loan.due_date) }}
            </span>
            <span
              v-if="isOverdue(loan)"
              class="ml-1 rounded bg-red-100 px-1.5 py-0.5 text-xs text-red-700"
            >
              {{ $t('loan.overdue') }}
            </span>
          </td>
          <td class="hidden px-4 py-2 sm:table-cell">{{ loan.renewed_count }}</td>
          <td class="px-4 py-2">{{ loan.overdue_fee.toFixed(2) }}</td>
          <td class="px-4 py-2">
            <div class="flex justify-end gap-2">
              <button
                class="btn-secondary"
                :disabled="busyId === loan.id"
                @click="$emit('renew', loan.id)"
              >
                {{ $t('loan.renew') }}
              </button>
              <button
                class="btn-primary"
                :disabled="busyId === loan.id"
                @click="$emit('return', loan.id)"
              >
                {{ $t('loan.checkIn') }}
              </button>
            </div>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
