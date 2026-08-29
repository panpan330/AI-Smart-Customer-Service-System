<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import { ApiError } from '../api/client'
import { useAuth } from '../stores/auth'

type IdentityKind = 'email' | 'phone'

const auth = useAuth()
const router = useRouter()

const kind = ref<IdentityKind>('email')
const email = ref('')
const phone = ref('')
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
  const payload: { email?: string; phone?: string; password: string } = {
    password: password.value,
  }
  if (kind.value === 'email') {
    if (!email.value.trim() || !password.value) {
      fieldError.value = '请填写邮箱和密码'
      return
    }
    payload.email = email.value
  } else {
    if (!phone.value.trim() || !password.value) {
      fieldError.value = '请填写手机号和密码'
      return
    }
    payload.phone = phone.value
  }
  loading.value = true
  try {
    await auth.register(payload)
    await router.push('/')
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
    <h1>注册</h1>
    <form novalidate @submit.prevent="submit">
      <fieldset class="identity-kind">
        <legend>登录标识</legend>
        <label><input v-model="kind" type="radio" value="email" data-test="kind-email" /> 邮箱</label>
        <label><input v-model="kind" type="radio" value="phone" data-test="kind-phone" /> 手机号</label>
      </fieldset>

      <template v-if="kind === 'email'">
        <label for="email">邮箱</label>
        <input
          id="email"
          v-model="email"
          name="email"
          type="email"
          autocomplete="email"
          data-test="email"
        />
      </template>
      <template v-else>
        <label for="phone">手机号</label>
        <input
          id="phone"
          v-model="phone"
          name="phone"
          type="tel"
          autocomplete="tel"
          data-test="phone"
        />
      </template>

      <label for="password">密码（8–72 个字符）</label>
      <input
        id="password"
        v-model="password"
        name="password"
        type="password"
        autocomplete="new-password"
        data-test="password"
      />

      <p v-if="fieldError" class="field-error" data-test="field-error">{{ fieldError }}</p>
      <p v-if="errorMessage" class="server-error" role="alert" data-test="server-error">
        {{ errorMessage }}
      </p>
      <button type="submit" :disabled="loading">
        {{ loading ? '注册中…' : '注册' }}
      </button>
    </form>
    <p class="switch">已有账号？<router-link to="/login">登录</router-link></p>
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

.identity-kind {
  border: none;
  padding: 0;
  margin: 0 0 8px;
}

.identity-kind legend {
  font-size: 0.9rem;
  margin-bottom: 4px;
}

.identity-kind label {
  display: inline-block;
  margin-right: 14px;
  font-size: 0.9rem;
}

.auth-card label {
  display: block;
  margin: 10px 0 4px;
  font-size: 0.9rem;
}

.auth-card input[type='text'],
.auth-card input[type='email'],
.auth-card input[type='tel'],
.auth-card input[type='password'] {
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
