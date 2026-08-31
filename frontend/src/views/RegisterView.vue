<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import { PhBooks, PhChatCircleDots, PhChatsCircle, PhQuotes } from '@phosphor-icons/vue'

import { ApiError } from '../api/client'
import BaseBanner from '../components/ui/BaseBanner.vue'
import BaseButton from '../components/ui/BaseButton.vue'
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
        <h1 class="auth-title">注册</h1>
        <p class="auth-subtitle">创建账号后进入客服工作台</p>
        <form class="auth-form" novalidate @submit.prevent="submit">
          <fieldset class="identity-kind">
            <legend class="field-label">登录标识</legend>
            <div class="identity-kind__options">
              <label class="identity-kind__option">
                <input v-model="kind" type="radio" value="email" data-test="kind-email" />
                <span>邮箱</span>
              </label>
              <label class="identity-kind__option">
                <input v-model="kind" type="radio" value="phone" data-test="kind-phone" />
                <span>手机号</span>
              </label>
            </div>
          </fieldset>

          <div v-if="kind === 'email'" class="field">
            <label class="field-label" for="email">邮箱</label>
            <input
              id="email"
              v-model="email"
              name="email"
              type="email"
              autocomplete="email"
              class="field-input"
              data-test="email"
            />
          </div>
          <div v-else class="field">
            <label class="field-label" for="phone">手机号</label>
            <input
              id="phone"
              v-model="phone"
              name="phone"
              type="tel"
              autocomplete="tel"
              class="field-input"
              data-test="phone"
            />
          </div>

          <div class="field">
            <label class="field-label" for="password">密码（8-72 个字符）</label>
            <input
              id="password"
              v-model="password"
              name="password"
              type="password"
              autocomplete="new-password"
              class="field-input"
              data-test="password"
            />
          </div>

          <p v-if="fieldError" class="field-error-text" data-test="field-error">{{ fieldError }}</p>
          <BaseBanner v-if="errorMessage" variant="error" role="alert" data-test="server-error">
            {{ errorMessage }}
          </BaseBanner>
          <BaseButton type="submit" variant="primary" size="lg" block :loading="loading">
            {{ loading ? '注册中…' : '注册' }}
          </BaseButton>
        </form>
        <p class="auth-switch">已有账号？<router-link to="/login">登录</router-link></p>
      </div>
    </section>
  </main>
</template>

<style scoped>
/* 登录标识：原生 radio 语义 + 双段选择控件外观（8px 圆角规则） */
.identity-kind {
  border: none;
  padding: 0;
}

.identity-kind__options {
  display: grid;
  grid-template-columns: 1fr 1fr;
  margin-top: 8px;
  background: var(--surface);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-control);
  overflow: hidden;
}

.identity-kind__option {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  font-size: 14px;
  color: var(--text-2);
  cursor: pointer;
  transition:
    background-color var(--dur-fast) var(--ease-out),
    color var(--dur-fast) var(--ease-out);
}

.identity-kind__option + .identity-kind__option {
  border-left: 1px solid var(--border-strong);
}

.identity-kind__option input {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  margin: 0;
  opacity: 0;
  cursor: pointer;
}

.identity-kind__option:has(input:checked) {
  background: var(--accent-tint);
  color: var(--accent-active);
  font-weight: 500;
  box-shadow: inset 0 0 0 1px var(--accent);
}

.identity-kind__option:has(input:focus-visible) {
  box-shadow: var(--focus-ring);
}
</style>
