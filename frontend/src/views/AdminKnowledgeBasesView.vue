<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { useAdminStore } from '../stores/admin'

const router = useRouter()
const store = useAdminStore()

const showCreate = ref(false)
const newName = ref('')
const newDescription = ref('')
const newKeywords = ref('')

function keywordsToList(raw: string): string[] {
  return raw
    .split(/[,，\n]/)
    .map((k) => k.trim())
    .filter(Boolean)
}

async function onCreate(): Promise<void> {
  try {
    const kb = await store.createKnowledgeBase({
      name: newName.value,
      description: newDescription.value,
      routing_keywords: keywordsToList(newKeywords.value),
    })
    newName.value = ''
    newDescription.value = ''
    newKeywords.value = ''
    showCreate.value = false
    await router.push(`/admin/knowledge-bases/${kb.id}`)
  } catch {
    // 错误已写入 store.createKbError
  }
}

function formatTime(iso: string | null): string {
  if (!iso) return '-'
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(new Date(iso))
}

onMounted(() => {
  void store.loadKnowledgeBases(1)
})

onUnmounted(() => {
  // 路由切换/卸载：取消进行中的管理员请求，防止旧响应写回当前状态
  store.cancelRequests()
})
</script>

<template>
  <div class="admin-page">
    <header class="page-header">
      <h1 data-test="admin-title">知识库管理</h1>
      <button
        class="btn primary"
        data-test="new-kb"
        @click="showCreate = !showCreate"
      >
        新建知识库
      </button>
      <router-link class="link" to="/status">系统状态</router-link>
    </header>

    <form
      v-if="showCreate"
      class="card create-form"
      data-test="create-kb-form"
      @submit.prevent="onCreate"
    >
      <label for="kb-name">名称（必填，1-150 字）</label>
      <input
        id="kb-name"
        v-model="newName"
        maxlength="150"
        required
        data-test="kb-name"
      />
      <label for="kb-description">描述（必填，1-5000 字）</label>
      <textarea
        id="kb-description"
        v-model="newDescription"
        maxlength="5000"
        required
        data-test="kb-description"
      ></textarea>
      <label for="kb-keywords">路由关键词（逗号/换行分隔，最多 50 项）</label>
      <input
        id="kb-keywords"
        v-model="newKeywords"
        placeholder="退货,换货,维修"
        data-test="kb-keywords"
      />
      <button
        type="submit"
        class="btn primary"
        :disabled="store.creatingKb.value"
        data-test="create-kb-submit"
      >
        {{ store.creatingKb.value ? '创建中…' : '创建' }}
      </button>
      <span v-if="store.createKbError.value" class="error" data-test="create-kb-error">{{
        store.createKbError.value
      }}</span>
    </form>

    <div v-if="store.kbLoading.value" class="hint">加载中…</div>
    <div v-else-if="store.kbError.value" class="error" data-test="kb-error">
      {{ store.kbError.value }}
    </div>
    <div v-else-if="store.knowledgeBases.value.length === 0" class="hint" data-test="kb-empty">
      还没有知识库，点击“新建知识库”开始
    </div>
    <table v-else class="table" data-test="kb-table">
      <thead>
        <tr>
          <th>名称</th>
          <th>状态</th>
          <th>文档数</th>
          <th>就绪数</th>
          <th>创建时间</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="kb in store.knowledgeBases.value"
          :key="kb.id"
          class="clickable"
          data-test="kb-row"
          @click="router.push(`/admin/knowledge-bases/${kb.id}`)"
        >
          <td>{{ kb.name }}</td>
          <td>
            <span :class="['status-chip', kb.status]">{{ kb.status === 'active' ? '启用' : '已归档' }}</span>
          </td>
          <td>{{ kb.document_count }}</td>
          <td>{{ kb.ready_document_count }}</td>
          <td>{{ formatTime(kb.created_at) }}</td>
        </tr>
      </tbody>
    </table>

    <div
      v-if="store.kbMeta.value && store.kbMeta.value.total_pages > 1"
      class="pager"
      data-test="kb-pager"
    >
      <button
        :disabled="store.kbPage.value <= 1"
        @click="store.loadKnowledgeBases(store.kbPage.value - 1)"
      >
        上一页
      </button>
      <span>{{ store.kbPage.value }} / {{ store.kbMeta.value.total_pages }}</span>
      <button
        :disabled="store.kbPage.value >= store.kbMeta.value.total_pages"
        @click="store.loadKnowledgeBases(store.kbPage.value + 1)"
      >
        下一页
      </button>
    </div>
  </div>
</template>

<style scoped>
.admin-page {
  max-width: 960px;
  margin: 0 auto;
  padding: 16px 24px;
}
.page-header {
  display: flex;
  align-items: center;
  gap: 16px;
}
.page-header h1 {
  font-size: 20px;
  margin: 0;
  flex: 1;
}
.card {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 16px;
  margin: 12px 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.card label {
  font-size: 13px;
  color: #475569;
}
.card input,
.card textarea {
  padding: 6px 8px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 14px;
}
.table {
  width: 100%;
  border-collapse: collapse;
  margin-top: 12px;
}
.table th,
.table td {
  border-bottom: 1px solid #e2e8f0;
  padding: 10px 8px;
  text-align: left;
  font-size: 14px;
}
.table tr.clickable {
  cursor: pointer;
}
.table tr.clickable:hover {
  background: #f1f5f9;
}
.status-chip {
  font-size: 12px;
  padding: 2px 8px;
  border-radius: 999px;
}
.status-chip.active {
  background: #dcfce7;
  color: #166534;
}
.status-chip.archived {
  background: #e2e8f0;
  color: #475569;
}
.btn {
  border: 1px solid #cbd5e1;
  background: #fff;
  border-radius: 6px;
  padding: 6px 12px;
  cursor: pointer;
  font-size: 14px;
}
.btn.primary {
  background: #2563eb;
  color: #fff;
  border-color: #2563eb;
}
.btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.link {
  color: #2563eb;
  font-size: 14px;
}
.error {
  color: #b91c1c;
  font-size: 13px;
}
.hint {
  color: #64748b;
  text-align: center;
  padding: 32px 12px;
}
.pager {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 12px;
  font-size: 13px;
}
</style>
