<script setup lang="ts">
defineProps<{
  suggestions: string[]
}>()

const emit = defineEmits<{
  select: [text: string]
}>()
</script>

<template>
  <div class="suggestion-chips">
    <span class="suggestion-chips__label">你可以接着问：</span>
    <button
      v-for="s in suggestions"
      :key="s"
      type="button"
      class="suggestion-chips__chip"
      data-test="suggestion-chip"
      @click="emit('select', s)"
    >
      {{ s }}
    </button>
  </div>
</template>

<style scoped>
.suggestion-chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.suggestion-chips__label {
  font-size: 12px;
  color: var(--text-3);
}

.suggestion-chips__chip {
  max-width: 100%;
  padding: 3px 12px;
  border: 1px solid var(--accent-tint-border);
  border-radius: var(--radius-pill);
  background: var(--accent-tint);
  color: var(--accent-active);
  font: inherit;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  transition:
    background-color var(--dur-fast) var(--ease-out),
    border-color var(--dur-fast) var(--ease-out);
}

.suggestion-chips__chip:hover {
  border-color: var(--accent);
  background: #e0efe7;
}

.suggestion-chips__chip:active {
  transform: scale(0.98);
}

.suggestion-chips__chip:focus-visible {
  box-shadow: var(--focus-ring);
}
</style>
