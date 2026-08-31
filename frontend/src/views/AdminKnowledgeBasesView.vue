<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import AdminShell from '../components/layout/AdminShell.vue'
import BaseBadge from '../components/ui/BaseBadge.vue'
import BaseBanner from '../components/ui/BaseBanner.vue'
import BaseButton from '../components/ui/BaseButton.vue'
import BaseEmpty from '../components/ui/BaseEmpty.vue'
import BasePager from '../components/ui/BasePager.vue'
import BaseSkeleton from '../components/ui/BaseSkeleton.vue'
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
  <AdminShell active-key="knowledge-bases" title="知识库管理" description="知识库与路由关键词管理">
    <template #actions>
      <BaseButton variant="primary" size="sm" data-test="new-kb" @click="showCreate = !showCreate">
        新建知识库
      </BaseButton>
    </template>

    <form
      v-if="showCreate"
      class="admin-panel"
      data-test="create-kb-form"
      @submit.prevent="onCreate"
    >
      <div class="admin-panel__header">
        <h2 class="admin-panel__title">新建知识库</h2>
      </div>
      <div class="admin-panel__body admin-form-body">
        <div class="field">
          <label class="field-label" for="kb-name">名称（必填，1-150 字）</label>
          <input
            id="kb-name"
            v-model="newName"
            class="field-input"
            maxlength="150"
            required
            data-test="kb-name"
          />
        </div>
        <div class="field">
          <label class="field-label" for="kb-description">描述（必填，1-5000 字）</label>
          <textarea
            id="kb-description"
            v-model="newDescription"
            class="field-textarea"
            rows="3"
            maxlength="5000"
            required
            data-test="kb-description"
          ></textarea>
        </div>
        <div class="field">
          <label class="field-label" for="kb-keywords">路由关键词（逗号/换行分隔，最多 50 项）</label>
          <input
            id="kb-keywords"
            v-model="newKeywords"
            class="field-input"
            placeholder="退货,换货,维修"
            data-test="kb-keywords"
          />
        </div>
        <div class="admin-form-footer">
          <BaseButton
            type="submit"
            variant="primary"
            size="sm"
            :loading="store.creatingKb.value"
            data-test="create-kb-submit"
          >
            {{ store.creatingKb.value ? '创建中…' : '创建' }}
          </BaseButton>
          <span v-if="store.createKbError.value" class="field-error-text" data-test="create-kb-error">
            {{ store.createKbError.value }}
          </span>
        </div>
      </div>
    </form>

    <div
      v-if="store.kbLoading.value"
      class="admin-table-wrap admin-skeleton"
      aria-hidden="true"
    >
      <BaseSkeleton v-for="i in 6" :key="i" variant="text" style="height: 14px" />
    </div>
    <BaseBanner v-else-if="store.kbError.value" variant="error" data-test="kb-error">
      {{ store.kbError.value }}
    </BaseBanner>
    <BaseEmpty
      v-else-if="store.knowledgeBases.value.length === 0"
      data-test="kb-empty"
      title="还没有知识库，点击“新建知识库”开始"
    />
    <template v-else>
      <div class="admin-table-wrap">
        <table class="admin-table" data-test="kb-table">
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
              v-for="kbItem in store.knowledgeBases.value"
              :key="kbItem.id"
              class="is-clickable"
              data-test="kb-row"
              @click="router.push(`/admin/knowledge-bases/${kbItem.id}`)"
            >
              <td>
                <button
                  type="button"
                  class="admin-table__row-link"
                  @click.stop="router.push(`/admin/knowledge-bases/${kbItem.id}`)"
                >
                  {{ kbItem.name }}
                </button>
              </td>
              <td>
                <BaseBadge :variant="kbItem.status === 'active' ? 'success' : 'neutral'">
                  {{ kbItem.status === 'active' ? '启用' : '已归档' }}
                </BaseBadge>
              </td>
              <td class="num">{{ kbItem.document_count }}</td>
              <td class="num">{{ kbItem.ready_document_count }}</td>
              <td class="time">{{ formatTime(kbItem.created_at) }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <BasePager
        data-test="kb-pager"
        :page="store.kbPage.value"
        :total-pages="store.kbMeta.value?.total_pages ?? 0"
        @change="(page: number) => store.loadKnowledgeBases(page)"
      />
    </template>
  </AdminShell>
</template>
