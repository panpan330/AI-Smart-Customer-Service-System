<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { PhBooks, PhChatCircleDots, PhChatsCircle, PhQuotes } from '@phosphor-icons/vue'

import { ApiError } from '../api/client'
import BaseBanner from '../components/ui/BaseBanner.vue'
import BaseButton from '../components/ui/BaseButton.vue'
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
  <main class="auth-page">
    <aside class="auth-brand">
      <div class="auth-brand__logo">
        <span class="auth-brand__mark"><PhChatCircleDots :size="20" /></span>
        <span class="auth-brand__name">AI 智能客服</span>
      </div>
      <div class="auth-brand__body">
        <p class="auth-brand__headline">企业知识库驱动的<br />智能客服工作台</p>
        <ul class="auth-brand__points">
          <li>
            <span class="auth-brand__point-icon"><PhBooks :size="20" /></span>
            基于企业知识库的检索增强问答
          </li>
          <li>
            <span class="auth-brand__point-icon"><PhQuotes :size="20" /></span>
            回答附带可溯源的引用出处
          </li>
          <li>
            <span class="auth-brand__point-icon"><PhChatsCircle :size="20" /></span>
            多轮会话保留上下文与历史记录
          </li>
        </ul>
      </div>
    </aside>

    <section class="auth-pane">
      <div class="auth-card">
        <h1 class="auth-title">登录</h1>
        <p class="auth-subtitle">输入账号和密码，进入客服工作台</p>
        <form class="auth-form" novalidate @submit.prevent="submit">
          <div class="field">
            <label class="field-label" for="account">账号（邮箱或手机号）</label>
            <input
              id="account"
              v-model="account"
              name="account"
              type="text"
              autocomplete="username"
              class="field-input"
              data-test="account"
            />
          </div>
          <div class="field">
            <label class="field-label" for="password">密码</label>
            <input
              id="password"
              v-model="password"
              name="password"
              type="password"
              autocomplete="current-password"
              class="field-input"
              data-test="password"
            />
          </div>
          <p v-if="fieldError" class="field-error-text" data-test="field-error">{{ fieldError }}</p>
          <BaseBanner v-if="errorMessage" variant="error" role="alert" data-test="server-error">
            {{ errorMessage }}
          </BaseBanner>
          <BaseButton type="submit" variant="primary" size="lg" block :loading="loading">
            {{ loading ? '登录中…' : '登录' }}
          </BaseButton>
        </form>
        <p class="auth-switch">还没有账号？<router-link to="/register">注册</router-link></p>
        <router-link class="auth-secondary-link" to="/status">查看系统状态</router-link>
      </div>
    </section>
  </main>
</template>
