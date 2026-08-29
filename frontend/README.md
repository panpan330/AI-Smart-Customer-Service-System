# AI Customer Service — Frontend (v0.1.0)

v0.1.0 前端：Vue 3 + TypeScript + Vite 的系统状态页，展示 Backend、MySQL、Qdrant、Qwen Config、Embedding Config 的状态，支持手动重新检查。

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

## 页面行为

- 页面加载时并行调用 `/health/live` 与 `/health/ready`。
- `/health/ready` 返回 `503` 且响应体合法时，仍解析并展示各项依赖状态，不会误判为网络断开。
- 请求支持取消：组件卸载或发起新检查时会中止未完成的请求，避免过期状态覆盖。
- 浏览器代码不包含任何 MySQL、Qdrant 或模型凭据；只有 `VITE_` 前缀变量会暴露给浏览器。
