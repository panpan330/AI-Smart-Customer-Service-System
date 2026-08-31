<script setup lang="ts">
import type { Citation } from '../../types'

defineProps<{
  citations: Citation[]
}>()

// 引用片段保持纯文本展示：清除 **、标题符号、行内代码等 Markdown 装饰标记，
// 避免向用户显示原始记号；不解析任何 HTML。
function plainSnippet(raw: string): string {
  return raw
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/\*\*([^*]*)\*\*/g, '$1')
    .replace(/__([^_]*)__/g, '$1')
    .replace(/`([^`]*)`/g, '$1')
    .replace(/^>\s?/gm, '')
}
</script>

<template>
  <ul class="citation-list">
    <li v-for="c in citations" :key="c.source_no" class="citation" data-test="source-item">
      <div class="citation__head">
        <span class="citation__key">{{ c.citation_key }}</span>
        <span class="citation__name" :title="c.document_name">{{ c.document_name }}</span>
        <span v-if="c.heading" class="citation__heading">{{ c.heading }}</span>
        <span
          v-if="c.page_start !== null"
          class="citation__pages tabular-nums"
        >第 {{ c.page_start }}{{ c.page_end !== null && c.page_end !== c.page_start ? `-${c.page_end}` : '' }} 页</span>
      </div>
      <p class="citation__snippet">{{ plainSnippet(c.snippet) }}</p>
    </li>
  </ul>
</template>

<style scoped>
/* 引用来源：回答的辅助层级，紧凑列表，不抢占正文注意力 */
.citation-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 0;
  margin: 0;
  list-style: none;
}

.citation {
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-control);
  background: var(--surface);
}

.citation__head {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 2px 8px;
  font-size: 12px;
}

.citation__key {
  font-weight: 600;
  color: var(--accent-active);
}

.citation__name {
  max-width: 200px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 500;
  color: var(--text-1);
}

.citation__heading {
  color: var(--text-3);
}

.citation__pages {
  margin-left: auto;
  color: var(--text-3);
}

.citation__snippet {
  margin: 4px 0 0;
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--text-2);
  white-space: pre-wrap;
  word-break: break-word;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
</style>
