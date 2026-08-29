import { computed, ref } from 'vue'
import type { Router } from 'vue-router'

import { ApiError, apiRequest } from '../api/client'
import type { AuthUser, TokenResponse } from '../types'

const TOKEN_KEY = 'ai_cs_access_token'

const token = ref<string | null>(sessionStorage.getItem(TOKEN_KEY))
const user = ref<AuthUser | null>(null)
const initialized = ref(false)
let router: Router | null = null

export function registerAuthRouter(instance: Router): void {
  router = instance
}

export function useAuth() {
  const isAuthenticated = computed(() => user.value !== null)

  async function initialize(): Promise<void> {
    if (initialized.value) {
      return
    }
    initialized.value = true
    if (!token.value) {
      return
    }
    try {
      user.value = await apiRequest<AuthUser>('/api/v1/auth/me', {
        token: token.value,
      })
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        clearAuth()
      } else {
        user.value = null
      }
    }
  }

  async function login(account: string, password: string): Promise<TokenResponse> {
    const data = await apiRequest<TokenResponse>('/api/v1/auth/login', {
      method: 'POST',
      body: { account, password },
    })
    applyToken(data)
    return data
  }

  async function register(payload: {
    email?: string
    phone?: string
    password: string
  }): Promise<TokenResponse> {
    const data = await apiRequest<TokenResponse>('/api/v1/auth/register', {
      method: 'POST',
      body: payload,
    })
    applyToken(data)
    return data
  }

  function applyToken(data: TokenResponse): void {
    token.value = data.access_token
    sessionStorage.setItem(TOKEN_KEY, data.access_token)
    user.value = data.user
  }

  function clearAuth(): void {
    token.value = null
    user.value = null
    sessionStorage.removeItem(TOKEN_KEY)
  }

  function logout(): void {
    clearAuth()
    void router?.push('/login')
  }

  return {
    token,
    user,
    isAuthenticated,
    initialized,
    initialize,
    login,
    register,
    logout,
    clearAuth,
  }
}
