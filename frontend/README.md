# AI Customer Service — Frontend (v0.2.0)

v0.2.0 前端：Vue 3 + TypeScript + Vite，在 v0.1 系统状态页基础上新增登录、注册、受保护首页与路由保护。

## 环境要求

- Node.js 24 与 npm

## 安装

```powershell
cd frontend
npm install
```

## 开发服务

```powershell
npm run dev
```

浏览器访问 `http://127.0.0.1:5173`。后端地址从项目根目录 `.env` 的 `VITE_API_BASE_URL` 读取（`vite.config.ts` 中 `envDir: '..'`），默认 `http://127.0.0.1:8000`。

## 检查、测试与构建

```powershell
npm run typecheck   # vue-tsc --noEmit
npm run lint        # eslint .
npm run test        # vitest run（一次性，不留下 watch 进程）
npm run build       # vue-tsc --noEmit && vite build
```

生产构建产物输出到 `frontend/dist/`。

## 路由

| 路径 | 权限 | 页面 |
| --- | --- | --- |
| `/login` | 公开（已登录跳 `/`） | 登录 |
| `/register` | 公开（已登录跳 `/`） | 注册（邮箱/手机号二选一） |
| `/status` | 公开 | 系统状态页（v0.1 功能） |
| `/` | 需要登录 | 用户首页（欢迎信息、安全字段、退出、状态页入口） |

## 安全说明

- Access Token 仅保存在 `sessionStorage`（不使用 `localStorage`/Cookie/URL）。该方案仍受 XSS 风险影响，生产环境应评估更安全的 Token 存储或 Cookie 方案。
- 页面刷新时先调用 `/auth/me` 恢复用户，失败则清除 Token。
- API 客户端自动附加 `Authorization: Bearer` 与 `X-Request-ID`；认证接口以外的 `401` 会清除登录态并跳转登录。
- 登录后的 `redirect` 仅允许站内路径，拒绝外部 URL。
- 退出登录只清理客户端 Token/用户状态并跳转 `/login`（本版无后端登出接口）。
- 浏览器代码不包含任何 MySQL、Qdrant 或模型凭据；只有 `VITE_` 前缀变量会暴露给浏览器。
