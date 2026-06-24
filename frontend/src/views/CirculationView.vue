<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api, ApiError } from '@/api/client'
import type { Reader } from '@/api/types'
import {
  listActiveLoans,
  checkOut,
  checkIn,
  renew,
  type EnrichedLoan,
} from '@/api/circulation'
import ActiveLoansTable from '@/components/ActiveLoansTable.vue'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()

const readers = ref<Reader[]>([])
const loans = ref<EnrichedLoan[]>([])
const selectedReader = ref('')
const busyId = ref<string | null>(null)
const checkingOut = ref(false)
const message = ref<{ tone: 'ok' | 'err'; text: string } | null>(null)

const instanceId = ref((route.query.instance as string) || '')
const barcode = ref((route.query.barcode as string) || '')

function notify(tone: 'ok' | 'err', text: string) {
  message.value = { tone, text }
}

function describeError(e: unknown): string {
  return e instanceof ApiError ? e.message : t('ui.actionError')
}

async function reloadLoans() {
  loans.value = await listActiveLoans({ limit: 50 })
}

onMounted(async () => {
  try {
    readers.value = await api.get<Reader[]>('/readers?limit=200')
    await reloadLoans()
  } catch {
    notify('err', t('ui.loadError'))
  }
})

async function submitCheckOut() {
  if (!selectedReader.value || !instanceId.value) return
  checkingOut.value = true
  message.value = null
  try {
    await checkOut(instanceId.value, selectedReader.value)
    notify('ok', t('ui.checkOutSuccess'))
    instanceId.value = ''
    barcode.value = ''
    selectedReader.value = ''
    router.replace({ name: 'circulation' })
    await reloadLoans()
  } catch (e) {
    notify('err', describeError(e))
  } finally {
    checkingOut.value = false
  }
}

async function onReturn(id: string) {
  busyId.value = id
  message.value = null
  try {
    await checkIn(id)
    notify('ok', t('ui.checkInSuccess'))
    await reloadLoans()
  } catch (e) {
    notify('err', describeError(e))
  } finally {
    busyId.value = null
  }
}

async function onRenew(id: string) {
  busyId.value = id
  message.value = null
  try {
    await renew(id)
    notify('ok', t('ui.renewSuccess'))
    await reloadLoans()
  } catch (e) {
    notify('err', describeError(e))
  } finally {
    busyId.value = null
  }
}
</script>

<template>
  <section class="space-y-5">
    <h1 class="text-2xl font-semibold">{{ $t('loan.heading') }}</h1>

    <p
      v-if="message"
      :class="[
        'rounded-md px-3 py-2 text-sm',
        message.tone === 'ok' ? 'bg-emerald-50 text-emerald-700' : 'bg-red-50 text-red-700',
      ]"
    >
      {{ message.text }}
    </p>

    <!-- Új kölcsönzés: a katalógusból kiválasztott példányhoz olvasó rendelése. -->
    <div v-if="instanceId" class="card space-y-3">
      <h2 class="text-lg font-semibold">{{ $t('ui.newLoan') }}</h2>
      <p class="text-sm text-slate-600">
        {{ $t('catalog.copy') }}: <span class="font-mono">{{ barcode || instanceId }}</span>
      </p>
      <div class="flex flex-wrap items-end gap-3">
        <div class="min-w-64">
          <label class="label" for="reader">{{ $t('ui.selectPatron') }}</label>
          <select id="reader" v-model="selectedReader" class="input">
            <option value="" disabled>{{ $t('ui.select') }}</option>
            <option v-for="r in readers" :key="r.id" :value="r.id">
              {{ r.full_name }}{{ r.is_minor ? ` (${$t('patron.minorNotice')})` : '' }}
            </option>
          </select>
        </div>
        <button
          class="btn-primary"
          :disabled="!selectedReader || checkingOut"
          @click="submitCheckOut"
        >
          {{ $t('loan.checkOut') }}
        </button>
      </div>
    </div>

    <div class="space-y-2">
      <h2 class="text-lg font-semibold">{{ $t('ui.activeLoans') }}</h2>
      <p v-if="loans.length === 0" class="text-slate-500">{{ $t('ui.noActiveLoans') }}</p>
      <ActiveLoansTable
        v-else
        :loans="loans"
        :busy-id="busyId"
        show-reader
        @return="onReturn"
        @renew="onRenew"
      />
    </div>
  </section>
</template>
