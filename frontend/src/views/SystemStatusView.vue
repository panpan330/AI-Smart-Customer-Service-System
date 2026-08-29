<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'

import { API_BASE_URL, fetchLive, fetchReady } from '../api/health'
import type { LiveHealth, ReadyHealth } from '../types'

const APP_NAME = 'AI 智能客服'
const APP_DESCRIPTION = '环境连接检查：验证后端服务、MySQL、Qdrant 以及 AI 配置状态。'

type RawState =
  | 'loading'
  | 'up'
  | 'down'
  | 'configured'
  | 'not_configured'
  | 'error'

const loading = ref(true)
const backendError = ref(false)
const live = ref<LiveHealth | null>(null)
const ready = ref<ReadyHealth | null>(null)
let controller: AbortController | null = null

function stateOf(value: string | undefined): RawState {
  if (value === undefined || value === null) {
    return 'error'
  }
  if (value === 'up' || value === 'configured') {
    return 'up'
  }
  return 'down'
}

function configuredStateOf(value: string | undefined): RawState {
  if (value === undefined || value === null) {
    return 'error'
  }
  return value === 'configured' ? 'configured' : 'not_configured'
}

const backendState = computed<RawState>(() => {
  if (loading.value && !backendError.value) {
    return 'loading'
  }
  if (backendError.value) {
    return 'error'
  }
  return live.value?.status === 'ok' ? 'up' : 'down'
})

const items = computed(() => [
  { key: 'backend', label: 'Backend', state: backendState.value },
  { key: 'mysql', label: 'MySQL', state: stateOf(ready.value?.dependencies.mysql) },
  { key: 'qdrant', label: 'Qdrant', state: stateOf(ready.value?.dependencies.qdrant) },
  {
    key: 'llm',
    label: 'Qwen Config',
    state: configuredStateOf(ready.value?.dependencies.llm_config),
  },
  {
    key: 'embedding',
    label: 'Embedding Config',
    state: configuredStateOf(ready.value?.dependencies.embedding_config),
  },
])

const version = computed(() => live.value?.version ?? '未知')

function textFor(state: RawState): string {
  switch (state) {
    case 'loading':
      return '检查中…'
    case 'up':
      return '正常'
    case 'down':
      return '异常'
    case 'configured':
      return '已配置'
    case 'not_configured':
      return '未配置'
    case 'error':
      return '后端无法访问'
  }
}

async function refresh(): Promise<void> {
  controller?.abort()
  controller = new AbortController()
  const signal = controller.signal
  loading.value = true
  backendError.value = false
  try {
    const [liveResult, readyResult] = await Promise.all([
      fetchLive(fetch, signal),
      fetchReady(fetch, signal),
    ])
    if (signal.aborted) {
      return
    }
    live.value = liveResult
    ready.value = readyResult
  } catch {
    if (signal.aborted) {
      return
    }
    backendError.value = true
    live.value = null
    ready.value = null
  } finally {
    if (!signal.aborted) {
      loading.value = false
    }
  }
}

onMounted(refresh)
onUnmounted(() => controller?.abort())
</script>

<template>
  <main>
    <header class="card page-header">
      <h1>{{ APP_NAME }}</h1>
      <p class="subtitle">版本 {{ version }} · 后端地址 {{ API_BASE_URL }}</p>
      <p class="description">{{ APP_DESCRIPTION }}</p>
      <button class="recheck" type="button" @click="refresh">
        {{ loading ? '检查中…' : '重新检查' }}
      </button>
      <router-link class="nav-link" to="/">返回首页</router-link>
    </header>

    <div v-if="backendError" class="card error-banner" role="alert">
      后端无法访问：请确认后端服务已启动（{{ API_BASE_URL }}），再点击“重新检查”。
    </div>

    <section class="status-grid" aria-label="环境连接状态">
      <article v-for="item in items" :key="item.key" class="card status-item">
        <h2 class="status-label">{{ item.label }}</h2>
        <span class="status-value" :class="`state-${item.state}`">
          {{ textFor(item.state) }}
        </span>
      </article>
    </section>
  </main>
</template>

<style scoped>
.page-header h1 {
  margin: 0 0 4px;
  font-size: 1.5rem;
}

.subtitle {
  margin: 0 0 8px;
  color: #52606d;
  font-size: 0.9rem;
  word-break: break-all;
}

.description {
  margin: 0 0 12px;
  color: #3e4c59;
  font-size: 0.95rem;
}

.recheck {
  padding: 8px 16px;
  border: 1px solid #2f80ed;
  border-radius: 6px;
  background: #2f80ed;
  color: #ffffff;
  cursor: pointer;
  font-size: 0.9rem;
  margin-right: 8px;
}

.error-banner {
  margin-top: 12px;
  border-color: #e25c4a;
  background: #fdecea;
  color: #b42318;
}

.nav-link {
  color: #2f80ed;
  font-size: 0.9rem;
}

.status-label {
  margin: 0 0 6px;
  font-size: 0.95rem;
  font-weight: 600;
}

.status-value {
  font-size: 1.1rem;
  font-weight: 600;
}

.state-loading {
  color: #6b7280;
}

.state-up,
.state-configured {
  color: #15803d;
}

.state-down,
.state-not_configured,
.state-error {
  color: #b42318;
}
</style>
