<script setup lang="ts">
import { computed } from 'vue'

import { renderAssistantMarkdown } from '../../utils/assistant-markdown'

const props = defineProps<{
  content: string
}>()

const html = computed(() => renderAssistantMarkdown(props.content ?? ''))
</script>

<template>
  <div class="message-content" v-html="html"></div>
</template>

<style scoped>
.message-content {
  font-size: 15px;
  line-height: 1.7;
  color: var(--text-1);
  word-break: break-word;
}

.message-content :deep(p) {
  margin: 0 0 8px;
}

.message-content :deep(p:last-child) {
  margin-bottom: 0;
}

.message-content :deep(ul),
.message-content :deep(ol) {
  margin: 0 0 8px;
  padding-left: 22px;
}

.message-content :deep(li) {
  margin: 2px 0;
}

.message-content :deep(strong) {
  font-weight: 600;
}

.message-content :deep(em) {
  font-style: italic;
}

.message-content :deep(code) {
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--surface-2);
  border: 1px solid var(--border);
  font-family: ui-monospace, 'Cascadia Mono', Consolas, monospace;
  font-size: 0.9em;
}

.message-content :deep(a) {
  color: var(--accent);
  text-decoration: underline;
  text-underline-offset: 2px;
  word-break: break-all;
}

.message-content :deep(blockquote) {
  margin: 0 0 8px;
  padding: 2px 0 2px 12px;
  border-left: 3px solid var(--border-strong);
  color: var(--text-2);
}
</style>
