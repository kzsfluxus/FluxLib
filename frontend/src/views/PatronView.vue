<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api, ApiError } from '@/api/client'
import type { Reader, Recommendation } from '@/api/types'
import { getRecommendations } from '@/api/ai'
import { listActiveLoans, checkIn, renew, type EnrichedLoan } from '@/api/circulation'
import StatusBadge from '@/components/StatusBadge.vue'
import ActiveLoansTable from '@/components/ActiveLoansTable.vue'

const { t } = useI18n()
const route = useRoute()

const reader = ref<Reader | null>(null)
const loans = ref<EnrichedLoan[]>([])
const recommendations = ref<Recommendation[]>([])
const loading = ref(true)
const error = ref('')
const busyId = ref<string | null>(null)
const message = ref<{ tone: 'ok' | 'err'; text: string } | null>(null)

const readerId = route.params.id as string

async function reloadLoans() {
  loans.value = await listActiveLoans({ reader_id: readerId })
}

onMounted(async () => {
  try {
    reader.value = await api.get<Reader>(`/readers/${readerId}`)
    await reloadLoans()
  } catch {
    error.value = 'load'
  } finally {
    loading.value = false
  }
  // Ajánlások (3.2/3.6) — best-effort: a hibája nem érinti a profilt,
  // üres lista jön, amíg nincs preferencia-vektor (nincs előzmény).
  try {
    recommendations.value = await getRecommendations(readerId)
  } catch {
    recommendations.value = []
  }
})

function describeError(e: unknown): string {
  return e instanceof ApiError ? e.message : t('ui.actionError')
}

async function onReturn(id: string) {
  busyId.value = id
  message.value = null
  try {
    await checkIn(id)
    message.value = { tone: 'ok', text: t('ui.checkInSuccess') }
    await reloadLoans()
  } catch (e) {
    message.value = { tone: 'err', text: describeError(e) }
  } finally {
    busyId.value = null
  }
}

async function onRenew(id: string) {
  busyId.value = id
  message.value = null
  try {
    await renew(id)
    message.value = { tone: 'ok', text: t('ui.renewSuccess') }
    await reloadLoans()
  } catch (e) {
    message.value = { tone: 'err', text: describeError(e) }
  } finally {
    busyId.value = null
  }
}
</script>

<template>
  <section class="space-y-5">
    <RouterLink class="text-sm text-brand-700" :to="{ name: 'patrons' }">
      ← {{ $t('patron.heading') }}
    </RouterLink>

    <p v-if="loading" class="text-slate-500">{{ $t('common.loading') }}</p>
    <p v-else-if="error || !reader" class="text-red-600">{{ $t('ui.loadError') }}</p>

    <template v-else>
      <div class="flex items-center gap-3">
        <h1 class="text-2xl font-semibold">{{ reader.full_name }}</h1>
        <StatusBadge type="membership" :status="reader.membership_status" />
        <span
          v-if="reader.is_minor"
          class="rounded bg-amber-100 px-2 py-0.5 text-xs text-amber-800"
        >
          {{ $t('patron.minorNotice') }}
        </span>
      </div>

      <dl class="card grid grid-cols-1 gap-x-8 gap-y-2 sm:grid-cols-2">
        <div class="flex justify-between gap-4">
          <dt class="text-slate-500">{{ $t('patron.email') }}</dt>
          <dd>{{ reader.email ?? '—' }}</dd>
        </div>
        <div class="flex justify-between gap-4">
          <dt class="text-slate-500">{{ $t('patron.phone') }}</dt>
          <dd>{{ reader.phone ?? '—' }}</dd>
        </div>
        <div class="flex justify-between gap-4">
          <dt class="text-slate-500">{{ $t('patron.birthDate') }}</dt>
          <dd>{{ reader.birth_date ?? '—' }}</dd>
        </div>
        <div class="flex justify-between gap-4">
          <dt class="text-slate-500">{{ $t('ui.age') }}</dt>
          <dd>{{ reader.age ?? '—' }}</dd>
        </div>
      </dl>

      <p
        v-if="message"
        :class="[
          'rounded-md px-3 py-2 text-sm',
          message.tone === 'ok' ? 'bg-emerald-50 text-emerald-700' : 'bg-red-50 text-red-700',
        ]"
      >
        {{ message.text }}
      </p>

      <div class="space-y-2">
        <h2 class="text-lg font-semibold">{{ $t('ui.activeLoans') }}</h2>
        <p v-if="loans.length === 0" class="text-slate-500">{{ $t('ui.noActiveLoans') }}</p>
        <ActiveLoansTable
          v-else
          :loans="loans"
          :busy-id="busyId"
          @return="onReturn"
          @renew="onRenew"
        />
      </div>

      <!-- Tartalom-alapú ajánlások (3.2/3.6) az olvasó ízlése alapján -->
      <div class="space-y-2">
        <h2 class="text-lg font-semibold">{{ $t('patron.recommendations') }}</h2>
        <p v-if="recommendations.length === 0" class="text-slate-500">
          {{ $t('patron.noRecommendations') }}
        </p>
        <ul v-else class="grid gap-2 sm:grid-cols-2">
          <li
            v-for="r in recommendations"
            :key="r.id"
            class="flex items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-3 py-2"
          >
            <div class="min-w-0">
              <p class="truncate font-medium">{{ r.title }}</p>
              <p class="truncate text-sm text-slate-500">{{ r.author ?? '—' }}</p>
            </div>
            <div class="flex shrink-0 items-center gap-2">
              <span class="text-xs text-slate-400">{{ Math.round(r.score * 100) }}%</span>
              <RouterLink class="btn-secondary" :to="{ name: 'record', params: { id: r.id } }">
                {{ $t('ui.open') }}
              </RouterLink>
            </div>
          </li>
        </ul>
      </div>
    </template>
  </section>
</template>
