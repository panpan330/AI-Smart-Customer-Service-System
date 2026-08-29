<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiError } from '../api/client'
import { safeRedirect } from '../utils/redirect'
import { useAuth } from '../stores/auth'

const auth = useAuth()
const route = useRoute()
const router = useRouter()

const account = ref('')
const password = ref('')
const loading = ref(false)
const errorMessage = ref('')
const fieldError = ref('')

async function submit(): Promise<void> {
  if (loading.value) {
    return
  }
  fieldError.value = ''
  errorMessage.value = ''
  if (!account.value.trim() || !password.value) {
    fieldError.value = '请输入账号和密码'
    return
  }
  loading.value = true
  try {
    await auth.login(account.value, password.value)
    await router.push(safeRedirect(route.query.redirect as string | undefined))
  } catch (err) {
    if (err instanceof ApiError) {
      errorMessage.value = err.message
    } else {
      errorMessage.value = '网络错误，请稍后重试'
    }
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <main class="card auth-card">
    <h1>登录</h1>
    <form novalidate @submit.prevent="submit">
      <label for="account">账号（邮箱或手机号）</label>
      <input
        id="account"
        v-model="account"
        name="account"
        type="text"
        autocomplete="username"
        data-test="account"
      />
      <label for="password">密码</label>
      <input
        id="password"
        v-model="password"
        name="password"
        type="password"
        autocomplete="current-password"
        data-test="password"
      />
      <p v-if="fieldError" class="field-error" data-test="field-error">{{ fieldError }}</p>
      <p v-if="errorMessage" class="server-error" role="alert" data-test="server-error">
        {{ errorMessage }}
      </p>
      <button type="submit" :disabled="loading">
        {{ loading ? '登录中…' : '登录' }}
      </button>
    </form>
    <p class="switch">还没有账号？<router-link to="/register">注册</router-link></p>
    <router-link to="/status">系统状态页</router-link>
  </main>
</template>

<style scoped>
.auth-card {
  max-width: 400px;
  margin: 24px auto;
}

.auth-card h1 {
  margin: 0 0 12px;
  font-size: 1.4rem;
}

.auth-card label {
  display: block;
  margin: 10px 0 4px;
  font-size: 0.9rem;
}

.auth-card input {
  width: 100%;
  padding: 8px;
  border: 1px solid #cbd2d9;
  border-radius: 6px;
  font-size: 1rem;
}

.auth-card button {
  margin-top: 14px;
  padding: 8px 16px;
  border: 1px solid #2f80ed;
  border-radius: 6px;
  background: #2f80ed;
  color: #fff;
  cursor: pointer;
  font-size: 0.95rem;
}

.auth-card button:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.field-error {
  color: #b42318;
  font-size: 0.85rem;
  margin: 6px 0 0;
}

.server-error {
  color: #b42318;
  font-size: 0.9rem;
  margin: 8px 0 0;
}

.switch {
  margin: 14px 0 6px;
  font-size: 0.9rem;
}
</style>
