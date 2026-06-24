import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { api, getToken, setToken } from '@/api/client'
import type { User } from '@/api/types'

interface TokenResponse {
  access_token: string
  token_type: string
}

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string | null>(getToken())
  const user = ref<User | null>(null)

  const isAuthenticated = computed(() => token.value != null)

  async function login(username: string, password: string): Promise<void> {
    const res = await api.postForm<TokenResponse>('/auth/login', {
      username,
      password,
    })
    setToken(res.access_token)
    token.value = res.access_token
    await fetchMe()
  }

  async function fetchMe(): Promise<void> {
    if (!token.value) return
    user.value = await api.get<User>('/auth/me')
  }

  function logout(): void {
    setToken(null)
    token.value = null
    user.value = null
  }

  return { token, user, isAuthenticated, login, fetchMe, logout }
})
