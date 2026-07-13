<script setup lang="ts">
// RAG-chatbot panel (3.6): kérdés → tudásbázis-alapú válasz forrásokkal.
// Minden kérdés önálló kör (a backend egyfordulós); a beszélgetés csak a
// felületen gyűlik. A fedezet nélküli választ (grounded: false) borostyán
// színnel különböztetjük meg, az LLM/embedding kiesését (503/504) a
// beszélgetésben jelezzük, nem hibaoldallal.
import { nextTick, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { askChat } from '@/api/ai'
import { ApiError } from '@/api/client'
import type { ChatSource } from '@/api/types'

type Message = {
  role: 'user' | 'assistant'
  text: string
  sources?: ChatSource[]
  grounded?: boolean
  error?: boolean
}

const { t } = useI18n()
const messages = ref<Message[]>([])
const input = ref('')
const busy = ref(false)
const listEl = ref<HTMLElement | null>(null)

function sourceLabel(s: ChatSource): string {
  return s.title ? `${s.title} — ${s.source}` : s.source
}

async function scrollToEnd() {
  await nextTick()
  listEl.value?.scrollTo({ top: listEl.value.scrollHeight, behavior: 'smooth' })
}

async function send() {
  const question = input.value.trim()
  if (!question || busy.value) return
  messages.value.push({ role: 'user', text: question })
  input.value = ''
  busy.value = true
  void scrollToEnd()
  try {
    const res = await askChat(question)
    messages.value.push({
      role: 'assistant',
      text: res.answer,
      sources: res.sources,
      grounded: res.grounded,
    })
  } catch (e) {
    const unavailable = e instanceof ApiError && (e.status === 503 || e.status === 504)
    messages.value.push({
      role: 'assistant',
      text: unavailable ? t('chat.unavailable') : t('chat.error'),
      error: true,
    })
  } finally {
    busy.value = false
    void scrollToEnd()
  }
}
</script>

<template>
  <div class="rounded-lg border border-slate-200 bg-white">
    <div class="border-b border-slate-100 px-4 py-2">
      <h2 class="text-sm font-semibold text-slate-700">{{ $t('chat.heading') }}</h2>
    </div>

    <div ref="listEl" class="max-h-80 space-y-3 overflow-y-auto px-4 py-3">
      <p v-if="messages.length === 0" class="text-sm text-slate-500">
        {{ $t('chat.intro') }}
      </p>

      <div
        v-for="(m, i) in messages"
        :key="i"
        :class="m.role === 'user' ? 'flex justify-end' : 'flex justify-start'"
      >
        <div
          class="max-w-[85%] rounded-lg px-3 py-2 text-sm"
          :class="
            m.role === 'user'
              ? 'bg-blue-600 text-white'
              : m.error
                ? 'bg-red-50 text-red-700'
                : m.grounded === false
                  ? 'bg-amber-50 text-amber-800'
                  : 'bg-slate-100 text-slate-800'
          "
        >
          <p class="whitespace-pre-wrap">{{ m.text }}</p>
          <div v-if="m.sources && m.sources.length" class="mt-2 border-t border-slate-200 pt-1.5">
            <p class="text-xs font-medium text-slate-500">{{ $t('chat.sources') }}</p>
            <ul class="mt-0.5 space-y-0.5">
              <li v-for="s in m.sources" :key="s.ref" class="text-xs text-slate-500">
                [{{ s.ref }}] {{ sourceLabel(s) }}
              </li>
            </ul>
          </div>
        </div>
      </div>

      <p v-if="busy" class="text-sm text-slate-400">{{ $t('chat.thinking') }}</p>
    </div>

    <form class="flex gap-2 border-t border-slate-100 px-4 py-3" @submit.prevent="send">
      <input
        v-model="input"
        class="input flex-1"
        :placeholder="$t('chat.placeholder')"
        :disabled="busy"
      />
      <button type="submit" class="btn-primary" :disabled="busy || !input.trim()">
        {{ $t('chat.send') }}
      </button>
    </form>
  </div>
</template>
