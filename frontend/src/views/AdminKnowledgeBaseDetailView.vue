<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useAdminStore } from '../stores/admin'

const route = useRoute()
const router = useRouter()
const store = useAdminStore()

const editName = ref('')
const editDescription = ref('')
const editKeywords = ref('')
const editStatus = ref<'active' | 'archived'>('active')
const editing = ref(false)

const selectedFile = ref<File | null>(null)
const uploadSucceeded = ref(false)

const docStatus = ref<string | undefined>(undefined)
const confirmDeleteId = ref<string | null>(null)

const STATUS_LABELS: Record<string, string> = {
  PROCESSING: '处理中',
  READY: '就绪',
  FAILED: '失败',
  DELETING: '删除中',
  DELETE_FAILED: '删除失败',
}

function keywordsToList(raw: string): string[] {
  return raw
    .split(/[,，\n]/)
    .map((k) => k.trim())
    .filter(Boolean)
}

function keywordsFromList(list: string[]): string {
  return list.join(', ')
}

function startEdit(): void {
  const kb = store.activeKnowledgeBase.value
  if (!kb) return
  editName.value = kb.name
  editDescription.value = kb.description
  editKeywords.value = keywordsFromList(kb.routing_keywords)
  editStatus.value = kb.status
  editing.value = true
}

async function onSave(): Promise<void> {
  try {
    await store.saveKnowledgeBase(store.activeKnowledgeBase.value!.id, {
      name: editName.value,
      description: editDescription.value,
      routing_keywords: keywordsToList(editKeywords.value),
      status: editStatus.value,
    })
    editing.value = false
  } catch {
    // 错误已写入 store.saveKbError
  }
}

function onFileChange(event: Event): void {
  const input = event.target as HTMLInputElement
  selectedFile.value = input.files?.[0] ?? null
  uploadSucceeded.value = false
}

async function onUpload(): Promise<void> {
  const kb = store.activeKnowledgeBase.value
  if (!kb || !selectedFile.value) return
  try {
    await store.uploadDocumentToKb(kb.id, selectedFile.value)
    uploadSucceeded.value = true
    selectedFile.value = null
  } catch {
    // 错误已写入 store.uploadError
  }
}

function canDelete(status: string): boolean {
  return ['PROCESSING', 'READY', 'FAILED'].includes(status.toUpperCase())
}

function canRetry(status: string): boolean {
  return ['FAILED', 'DELETE_FAILED'].includes(status.toUpperCase())
}

async function onDelete(documentId: string): Promise<void> {
  const kb = store.activeKnowledgeBase.value
  if (!kb) return
  try {
    await store.deleteDoc(kb.id, documentId)
    confirmDeleteId.value = null
  } catch {
    // 错误由 store 冒泡；保持确认框以便重试
  }
}

async function onRetry(documentId: string): Promise<void> {
  const kb = store.activeKnowledgeBase.value
  if (!kb) return
  try {
    await store.retryDoc(kb.id, documentId)
  } catch {
    // 失败由 store 冒泡，不伪造成功
  }
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`
}

function formatTime(iso: string | null): string {
  if (!iso) return '-'
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(iso))
}

function changeStatusFilter(status: string | undefined): void {
  docStatus.value = status
  const kb = store.activeKnowledgeBase.value
  if (kb) void store.loadDocuments(kb.id, 1, status)
}

async function loadAll(): Promise<void> {
  const id = route.params.knowledge_base_id
  if (typeof id !== 'string') return
  const kb = await store.loadKnowledgeBase(id)
  if (kb === null) return
  await store.loadDocuments(id, 1, docStatus.value)
}

watch(
  () => route.params.knowledge_base_id,
  () => {
    editing.value = false
    void loadAll()
  },
)

onMounted(() => {
  void loadAll()
})

onUnmounted(() => {
  // 路由切换/卸载：取消进行中的管理员请求，防止旧响应写回当前状态
  store.cancelRequests()
})
</script>

<template>
  <div class="admin-page">
    <header class="page-header">
      <button class="btn" data-test="back" @click="router.push('/admin/knowledge-bases')">
        ← 返回列表
      </button>
      <h1 data-test="kb-name-display">
        {{ store.activeKnowledgeBase.value?.name }}
      </h1>
      <span
        v-if="store.activeKnowledgeBase.value"
        :class="['status-chip', store.activeKnowledgeBase.value.status]"
        >{{
          store.activeKnowledgeBase.value.status === 'active' ? '启用' : '已归档'
        }}</span
      >
      <button class="btn" data-test="edit-kb" @click="startEdit">编辑</button>
    </header>

    <form
      v-if="editing && store.activeKnowledgeBase.value"
      class="card"
      data-test="edit-kb-form"
      @submit.prevent="onSave"
    >
      <label for="edit-name">名称</label>
      <input id="edit-name" v-model="editName" maxlength="150" data-test="edit-name" />
      <label for="edit-description">描述</label>
      <textarea
        id="edit-description"
        v-model="editDescription"
        maxlength="5000"
        data-test="edit-description"
      ></textarea>
      <label for="edit-keywords">路由关键词（逗号/换行分隔）</label>
      <input id="edit-keywords" v-model="editKeywords" data-test="edit-keywords" />
      <label for="edit-status">状态</label>
      <select id="edit-status" v-model="editStatus" data-test="edit-status">
        <option value="active">启用</option>
        <option value="archived">归档</option>
      </select>
      <div class="row">
        <button
          type="submit"
          class="btn primary"
          :disabled="store.savingKb.value"
          data-test="save-kb"
        >
          {{ store.savingKb.value ? '保存中…' : '保存' }}
        </button>
        <button type="button" class="btn" @click="editing = false">取消</button>
      </div>
      <span v-if="store.saveKbError.value" class="error" data-test="save-kb-error">{{
        store.saveKbError.value
      }}</span>
    </form>

    <section v-if="store.activeKnowledgeBase.value" class="card" data-test="upload-panel">
      <h2>上传文档</h2>
      <p v-if="store.activeKnowledgeBase.value.status === 'archived'" class="warn" data-test="archived-upload-note">
        该知识库已归档，禁止上传新文档；可重新激活后上传。
      </p>
      <template v-else>
        <input
          type="file"
          accept=".txt,.md,.pdf"
          data-test="file-input"
          @change="onFileChange"
        />
        <p class="hint-inline">支持 .txt / .md / 文本型 .pdf，最大 20 MiB；扫描型、加密或损坏的 PDF 会以失败状态提示，暂不解析。</p>
        <button
          class="btn primary"
          :disabled="!selectedFile || store.uploading.value"
          data-test="upload-submit"
          @click="onUpload"
        >
          {{ store.uploading.value ? '上传中…' : '上传' }}
        </button>
        <span v-if="store.uploadError.value" class="error" data-test="upload-error">{{
          store.uploadError.value
        }}</span>
        <span v-if="uploadSucceeded" class="ok" data-test="upload-ok">
          已接收，等待后台索引完成。可稍后刷新查看处理状态。
        </span>
      </template>
    </section>

    <section class="card" data-test="documents-panel">
      <h2>文档列表</h2>
      <div class="row filters">
        <button
          :class="{ active: docStatus === undefined }"
          data-test="filter-all"
          @click="changeStatusFilter(undefined)"
        >
          全部
        </button>
        <button
          v-for="s in ['processing', 'ready', 'failed', 'deleting', 'delete_failed']"
          :key="s"
          :class="{ active: docStatus === s }"
          :data-test="`filter-${s}`"
          @click="changeStatusFilter(s)"
        >
          {{ STATUS_LABELS[s.toUpperCase()] ?? s }}
        </button>
        <button class="btn" data-test="refresh" @click="loadAll">刷新</button>
      </div>

      <div v-if="store.docLoading.value" class="hint">加载中…</div>
      <div v-else-if="store.docError.value" class="error" data-test="doc-error">
        {{ store.docError.value }}
      </div>
      <div v-else-if="store.documents.value.length === 0" class="hint" data-test="doc-empty">
        暂无文档
      </div>
      <table v-else class="table" data-test="doc-table">
        <thead>
          <tr>
            <th>名称</th>
            <th>类型</th>
            <th>大小</th>
            <th>状态</th>
            <th>分块数</th>
            <th>上传时间</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="doc in store.documents.value" :key="doc.id" data-test="doc-row">
            <td>{{ doc.name }}</td>
            <td>{{ doc.file_type }}</td>
            <td>{{ formatSize(doc.file_size) }}</td>
            <td>
              <span :class="['status-chip', doc.status]">{{
                STATUS_LABELS[doc.status.toUpperCase()] ?? doc.status
              }}</span>
              <span
                v-if="doc.status === 'failed' && doc.error?.message"
                class="fail-hint"
                data-test="doc-fail-hint"
                >{{ doc.failure_stage ? `[${doc.failure_stage}] ` : '' }}{{
                  doc.error.message
                }}</span
              >
            </td>
            <td>{{ doc.chunk_count }}</td>
            <td>{{ formatTime(doc.uploaded_at) }}</td>
            <td class="row">
              <button
                v-if="canRetry(doc.status)"
                class="btn small"
                :disabled="store.retryingIds.value.has(doc.id)"
                data-test="retry-doc"
                @click="onRetry(doc.id)"
              >
                重试
              </button>
              <button
                v-if="canDelete(doc.status)"
                class="btn small danger"
                :disabled="store.deletingIds.value.has(doc.id)"
                data-test="delete-doc"
                @click="confirmDeleteId = doc.id"
              >
                删除
              </button>
              <span v-if="confirmDeleteId === doc.id" class="row confirm" data-test="confirm-delete">
                确认删除？
                <button
                  class="btn small danger"
                  :disabled="store.deletingIds.value.has(doc.id)"
                  data-test="confirm-yes"
                  @click="onDelete(doc.id)"
                >
                  确认
                </button>
                <button class="btn small" @click="confirmDeleteId = null">取消</button>
              </span>
            </td>
          </tr>
        </tbody>
      </table>

      <div
        v-if="store.docMeta.value && store.docMeta.value.total_pages > 1"
        class="pager"
        data-test="doc-pager"
      >
        <button
          :disabled="store.docPage.value <= 1"
          @click="store.loadDocuments(store.activeKnowledgeBase.value!.id, store.docPage.value - 1, docStatus)"
        >
          上一页
        </button>
        <span>{{ store.docPage.value }} / {{ store.docMeta.value.total_pages }}</span>
        <button
          :disabled="store.docPage.value >= store.docMeta.value.total_pages"
          @click="store.loadDocuments(store.activeKnowledgeBase.value!.id, store.docPage.value + 1, docStatus)"
        >
          下一页
        </button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.admin-page {
  max-width: 1000px;
  margin: 0 auto;
  padding: 16px 24px;
}
.page-header {
  display: flex;
  align-items: center;
  gap: 12px;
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
}
.card h2 {
  font-size: 15px;
  margin: 0 0 10px;
}
.card label {
  display: block;
  font-size: 13px;
  color: #475569;
  margin: 8px 0 4px;
}
.card input,
.card textarea,
.card select {
  width: 100%;
  box-sizing: border-box;
  padding: 6px 8px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 14px;
}
.row {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
}
.filters {
  margin-bottom: 10px;
}
.filters button {
  border: 1px solid #cbd5e1;
  background: #fff;
  border-radius: 6px;
  padding: 4px 10px;
  font-size: 13px;
  cursor: pointer;
}
.filters button.active {
  border-color: #2563eb;
  background: #eff6ff;
}
.table {
  width: 100%;
  border-collapse: collapse;
}
.table th,
.table td {
  border-bottom: 1px solid #e2e8f0;
  padding: 8px 6px;
  text-align: left;
  font-size: 14px;
}
.status-chip {
  font-size: 12px;
  padding: 2px 8px;
  border-radius: 999px;
}
.status-chip.active,
.status-chip.ready {
  background: #dcfce7;
  color: #166534;
}
.status-chip.archived,
.status-chip.processing,
.status-chip.deleting {
  background: #e2e8f0;
  color: #475569;
}
.status-chip.failed,
.status-chip.delete_failed {
  background: #fee2e2;
  color: #991b1b;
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
.btn.small {
  padding: 3px 8px;
  font-size: 13px;
}
.btn.danger {
  color: #b91c1c;
  border-color: #fecaca;
}
.btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.confirm {
  background: #fef2f2;
  padding: 2px 8px;
  border-radius: 6px;
}
.error {
  color: #b91c1c;
  font-size: 13px;
}
.ok {
  color: #166534;
  font-size: 13px;
}
.warn {
  color: #b45309;
  font-size: 13px;
}
.hint {
  color: #64748b;
  text-align: center;
  padding: 24px 12px;
}
.hint-inline {
  color: #64748b;
  font-size: 13px;
  margin: 6px 0;
}
.fail-hint {
  display: block;
  color: #b91c1c;
  font-size: 12px;
  margin-top: 4px;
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
