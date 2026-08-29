<script setup lang="ts">
import { useAuth } from '../stores/auth'

const auth = useAuth()
</script>

<template>
  <main class="card home-card">
    <h1>欢迎，{{ auth.user.value?.email ?? auth.user.value?.phone }}</h1>
    <p class="meta">角色：{{ auth.user.value?.role }}</p>
    <p class="meta">账号状态：{{ auth.user.value?.status }}</p>
    <div class="actions">
      <router-link to="/status">系统状态页</router-link>
      <button type="button" data-test="logout" @click="auth.logout()">退出登录</button>
    </div>
  </main>
</template>

<style scoped>
.home-card {
  max-width: 520px;
  margin: 40px auto;
}

.home-card h1 {
  margin: 0 0 8px;
  font-size: 1.4rem;
}

.meta {
  margin: 4px 0;
  color: #52606d;
  font-size: 0.95rem;
}

.actions {
  display: flex;
  align-items: center;
  gap: 14px;
  margin-top: 16px;
}

.actions button {
  padding: 8px 16px;
  border: 1px solid #b42318;
  border-radius: 6px;
  background: #fff;
  color: #b42318;
  cursor: pointer;
  font-size: 0.9rem;
}
</style>
