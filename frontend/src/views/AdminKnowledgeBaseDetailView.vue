<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import AdminShell from '../components/layout/AdminShell.vue'
import BaseBadge from '../components/ui/BaseBadge.vue'
import BaseBanner from '../components/ui/BaseBanner.vue'
import BaseButton from '../components/ui/BaseButton.vue'
import BaseEmpty from '../components/ui/BaseEmpty.vue'
import BasePager from '../components/ui/BasePager.vue'
import BaseSkeleton from '../components/ui/BaseSkeleton.vue'
import { useAdminStore } from '../stores/admin'

const route = useRoute()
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

type BadgeVariant = 'success' | 'warning' | 'danger' | 'neutral'

function docStatusVariant(status: string): BadgeVariant {
  switch (status.toUpperCase()) {
    case 'READY':
      return 'success'
    case 'PROCESSING':
      return 'warning'
    case 'FAILED':
    case 'DELETE_FAILED':
      return 'danger'
    default:
      return 'neutral'
  }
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

function changeDocPage(page: number): void {
  const kb = store.activeKnowledgeBase.value
  if (kb) void store.loadDocuments(kb.id, page, docStatus.value)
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
  <AdminShell
    active-key="knowledge-bases"
    :title="store.activeKnowledgeBase.value?.name ?? '知识库详情'"
    back-to="/admin/knowledge-bases"
  >
    <template #title>
      <span data-test="kb-name-display">{{ store.activeKnowledgeBase.value?.name }}</span>
    </template>
    <template #actions>
      <BaseBadge
        v-if="store.activeKnowledgeBase.value"
        :variant="store.activeKnowledgeBase.value.status === 'active' ? 'success' : 'neutral'"
      >
        {{ store.activeKnowledgeBase.value.status === 'active' ? '启用' : '已归档' }}
      </BaseBadge>
      <BaseButton variant="secondary" size="sm" data-test="edit-kb" @click="startEdit">
        编辑
      </BaseButton>
    </template>

    <form
      v-if="editing && store.activeKnowledgeBase.value"
      class="admin-panel"
      data-test="edit-kb-form"
      @submit.prevent="onSave"
    >
      <div class="admin-panel__header">
        <h2 class="admin-panel__title">编辑知识库</h2>
      </div>
      <div class="admin-panel__body admin-form-body">
        <div class="field">
          <label class="field-label" for="edit-name">名称</label>
          <input id="edit-name" v-model="editName" class="field-input" maxlength="150" data-test="edit-name" />
        </div>
        <div class="field">
          <label class="field-label" for="edit-description">描述</label>
          <textarea
            id="edit-description"
            v-model="editDescription"
            class="field-textarea"
            rows="3"
            maxlength="5000"
            data-test="edit-description"
          ></textarea>
        </div>
        <div class="field">
          <label class="field-label" for="edit-keywords">路由关键词（逗号/换行分隔）</label>
          <input id="edit-keywords" v-model="editKeywords" class="field-input" data-test="edit-keywords" />
        </div>
        <div class="field">
          <label class="field-label" for="edit-status">状态</label>
          <select id="edit-status" v-model="editStatus" class="field-select" data-test="edit-status">
            <option value="active">启用</option>
            <option value="archived">归档</option>
          </select>
        </div>
        <div class="admin-form-footer">
          <BaseButton
            type="submit"
            variant="primary"
            size="sm"
            :loading="store.savingKb.value"
            data-test="save-kb"
          >
            {{ store.savingKb.value ? '保存中…' : '保存' }}
          </BaseButton>
          <BaseButton type="button" variant="secondary" size="sm" @click="editing = false">
            取消
          </BaseButton>
          <span v-if="store.saveKbError.value" class="field-error-text" data-test="save-kb-error">
            {{ store.saveKbError.value }}
          </span>
        </div>
      </div>
    </form>

    <section v-if="store.activeKnowledgeBase.value" class="admin-panel" data-test="upload-panel">
      <header class="admin-panel__header">
        <h2 class="admin-panel__title">上传文档</h2>
      </header>
      <div class="admin-panel__body">
        <BaseBanner
          v-if="store.activeKnowledgeBase.value.status === 'archived'"
          variant="warning"
          data-test="archived-upload-note"
        >
          该知识库已归档，禁止上传新文档；可重新激活后上传。
        </BaseBanner>
        <template v-else>
          <div class="upload-row">
            <input
              type="file"
              accept=".txt,.md,.pdf"
              class="upload-input"
              data-test="file-input"
              @change="onFileChange"
            />
            <BaseButton
              variant="primary"
              size="sm"
              :disabled="!selectedFile || store.uploading.value"
              data-test="upload-submit"
              @click="onUpload"
            >
              {{ store.uploading.value ? '上传中…' : '上传' }}
            </BaseButton>
          </div>
          <p class="upload-hint">支持 .txt / .md / .pdf，最大 20 MiB；文本层优先解析，扫描或混合 PDF 由 OCR 处理，加密或损坏文件会显示安全失败原因。</p>
          <span v-if="store.uploadError.value" class="field-error-text" data-test="upload-error">
            {{ store.uploadError.value }}
          </span>
          <BaseBanner v-if="uploadSucceeded" variant="success" class="upload-ok" data-test="upload-ok">
            已接收，等待后台索引完成。可稍后刷新查看处理状态。
          </BaseBanner>
        </template>
      </div>
    </section>

    <section class="admin-panel" data-test="documents-panel">
      <header class="admin-panel__header">
        <h2 class="admin-panel__title">文档列表</h2>
        <BaseButton variant="secondary" size="sm" data-test="refresh" @click="loadAll">
          刷新
        </BaseButton>
      </header>
      <div class="admin-panel__body">
        <div class="admin-segments doc-filters" role="group" aria-label="按状态筛选文档">
          <button
            :class="{ active: docStatus === undefined }"
            type="button"
            data-test="filter-all"
            @click="changeStatusFilter(undefined)"
          >
            全部
          </button>
          <button
            v-for="s in ['processing', 'ready', 'failed', 'deleting', 'delete_failed']"
            :key="s"
            :class="{ active: docStatus === s }"
            type="button"
            :data-test="`filter-${s}`"
            @click="changeStatusFilter(s)"
          >
            {{ STATUS_LABELS[s.toUpperCase()] ?? s }}
          </button>
        </div>

        <div
          v-if="store.docLoading.value"
          class="admin-skeleton"
          aria-hidden="true"
        >
          <BaseSkeleton v-for="i in 6" :key="i" variant="text" style="height: 14px" />
        </div>
        <BaseBanner v-else-if="store.docError.value" variant="error" data-test="doc-error">
          {{ store.docError.value }}
        </BaseBanner>
        <BaseEmpty
          v-else-if="store.documents.value.length === 0"
          data-test="doc-empty"
          title="暂无文档"
          description="上传 TXT / Markdown / PDF 文档后在此显示"
        />
        <div v-else class="admin-table-wrap doc-table-wrap">
          <table class="admin-table" data-test="doc-table">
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
                <td><span class="doc-name" :title="doc.name">{{ doc.name }}</span></td>
                <td>{{ doc.file_type }}</td>
                <td class="num">{{ formatSize(doc.file_size) }}</td>
                <td class="doc-status-cell">
                  <BaseBadge :variant="docStatusVariant(doc.status)">
                    {{ STATUS_LABELS[doc.status.toUpperCase()] ?? doc.status }}
                  </BaseBadge>
                  <span
                    v-if="doc.status === 'failed' && doc.error?.message"
                    class="fail-hint"
                    data-test="doc-fail-hint"
                  >
                    <span v-if="doc.failure_stage" class="fail-stage">[{{ doc.failure_stage }}]</span>
                    {{ doc.error.message }}
                  </span>
                </td>
                <td class="num">{{ doc.chunk_count }}</td>
                <td class="time">{{ formatTime(doc.uploaded_at) }}</td>
                <td>
                  <div class="doc-actions">
                    <BaseButton
                      v-if="canRetry(doc.status)"
                      variant="secondary"
                      size="sm"
                      :disabled="store.retryingIds.value.has(doc.id)"
                      data-test="retry-doc"
                      @click="onRetry(doc.id)"
                    >
                      重试
                    </BaseButton>
                    <BaseButton
                      v-if="canDelete(doc.status)"
                      variant="danger"
                      size="sm"
                      :disabled="store.deletingIds.value.has(doc.id)"
                      data-test="delete-doc"
                      @click="confirmDeleteId = doc.id"
                    >
                      删除
                    </BaseButton>
                    <span v-if="confirmDeleteId === doc.id" class="doc-confirm" data-test="confirm-delete">
                      确认删除？
                      <BaseButton
                        variant="danger"
                        size="sm"
                        :disabled="store.deletingIds.value.has(doc.id)"
                        data-test="confirm-yes"
                        @click="onDelete(doc.id)"
                      >
                        确认
                      </BaseButton>
                      <BaseButton variant="secondary" size="sm" @click="confirmDeleteId = null">
                        取消
                      </BaseButton>
                    </span>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <BasePager
          class="doc-pager"
          data-test="doc-pager"
          :page="store.docPage.value"
          :total-pages="store.docMeta.value?.total_pages ?? 0"
          @change="changeDocPage"
        />
      </div>
    </section>
  </AdminShell>
</template>

<style scoped>
.doc-filters {
  margin-bottom: 14px;
}

.doc-table-wrap {
  overflow-x: auto;
}

.doc-name {
  display: block;
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.doc-status-cell {
  white-space: normal;
  min-width: 180px;
}

.fail-hint {
  display: block;
  margin-top: 4px;
  max-width: 280px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--danger);
  white-space: normal;
}

.fail-stage {
  font-weight: 600;
}

.doc-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.doc-confirm {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 8px;
  border-radius: var(--radius-control);
  background: var(--danger-bg);
  font-size: 13px;
  color: var(--danger);
}

.upload-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}

.upload-input {
  font: inherit;
  font-size: 13px;
  color: var(--text-2);
}

.upload-hint {
  margin-top: 8px;
  font-size: 12px;
  color: var(--text-3);
}

.upload-ok {
  margin-top: 10px;
}

.doc-pager {
  margin-top: 14px;
}
</style>
