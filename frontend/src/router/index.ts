import { createRouter, createWebHistory } from 'vue-router'

import { registerAuthRouter, useAuth } from '../stores/auth'
import { safeRedirect } from '../utils/redirect'

export { safeRedirect }

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('../views/LoginView.vue'),
      meta: { guestOnly: true },
    },
    {
      path: '/register',
      name: 'register',
      component: () => import('../views/RegisterView.vue'),
      meta: { guestOnly: true },
    },
    {
      path: '/status',
      name: 'status',
      component: () => import('../views/SystemStatusView.vue'),
    },
    {
      path: '/admin/knowledge-bases',
      name: 'admin-knowledge-bases',
      component: () => import('../views/AdminKnowledgeBasesView.vue'),
      meta: { requiresAuth: true, requiresAdmin: true },
    },
    {
      path: '/admin/knowledge-bases/:knowledge_base_id',
      name: 'admin-knowledge-base-detail',
      component: () => import('../views/AdminKnowledgeBaseDetailView.vue'),
      meta: { requiresAuth: true, requiresAdmin: true },
    },
    {
      path: '/admin/metrics',
      name: 'admin-metrics',
      component: () => import('../views/AdminMetricsView.vue'),
      meta: { requiresAuth: true, requiresAdmin: true },
    },
    {
      path: '/admin/sessions',
      name: 'admin-sessions',
      component: () => import('../views/AdminSessionsView.vue'),
      meta: { requiresAuth: true, requiresAdmin: true },
    },
    {
      path: '/admin/feedback',
      name: 'admin-feedback',
      component: () => import('../views/AdminFeedbackView.vue'),
      meta: { requiresAuth: true, requiresAdmin: true },
    },
    {
      path: '/admin/sessions/:session_id',
      name: 'admin-session-detail',
      component: () => import('../views/AdminSessionDetailView.vue'),
      meta: { requiresAuth: true, requiresAdmin: true },
    },
    {
      path: '/',
      name: 'workspace',
      component: () => import('../views/WorkspaceView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/sessions/:session_id',
      name: 'session-detail',
      component: () => import('../views/WorkspaceView.vue'),
      meta: { requiresAuth: true },
    },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuth()
  // 等待初始化完成，避免登录页/受保护页闪烁或循环跳转
  await auth.initialize()
  if (to.meta.requiresAuth && !auth.isAuthenticated.value) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  if (to.meta.requiresAdmin && auth.user.value?.role !== 'admin') {
    // 非 ADMIN：重定向工作区（后端 403 仍是最终安全边界）
    return { name: 'workspace' }
  }
  if (to.meta.guestOnly && auth.isAuthenticated.value) {
    return { name: 'workspace' }
  }
  return true
})

registerAuthRouter(router)
