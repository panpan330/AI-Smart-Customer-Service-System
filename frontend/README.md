# AI Customer Service — Frontend (v1.7.0)

v1.7.0 前端（本版：统一视觉与体验升级，API 契约、store 数据流、路由与全部业务行为不变）：CSS Variables 设计令牌 + 轻量基础组件（Button/Badge/Banner/Empty/Skeleton/Pager）与 Phosphor 图标；登录/注册桌面分屏与移动端品牌头、系统状态依赖列表；管理控制台统一外壳（桌面侧栏 + 移动菜单，键盘可达表格行）；Workspace 重设计（稳定会话侧栏、专注消息流、置底输入区、移动抽屉）；助手回答 Markdown 安全渲染（`markdown-it` 单例，`html:false`、危险协议拒绝、图片降级为纯 alt 文本不产生外部请求）、引用页码展示、侧栏会话摘要终态修正、完整 loading/empty/error/streaming 状态与 `prefers-reduced-motion` 支持。运行时依赖 4 项：vue、vue-router、@phosphor-icons/vue、markdown-it。

v1.6.0 前端（本版：配合 v1.6 交付文档，无新业务界面；在 v1.5.0 扫描 PDF OCR 前端之上，文档失败提示显示失败阶段（如 `[OCR]`/`[PARSE]`），保留重试与带确认的幂等删除入口）。此前已具备：Evidence Guard 触发信息（`guard` 事件与引用渲染）、意图标签与可点击追问建议、自动路由所使用的知识库展示、剩余配额显示、多轮上下文的引用快照渲染、管理后台（指标概览 + 日均折线、会话列表 + 详情、反馈列表）与管理员侧栏入口、流式回答草稿与结构化来源展示。

v0.7.0 前端：会话工作区新增提问输入框（≤500 字、Enter 发送）、流式回答草稿与结构化来源展示；`src/api/answer-stream.ts` 帧安全 SSE 解析（UTF-8 任意分片、ping、单终止）；生成中禁止同会话二次发送；错误安全展示（AbortError 不伪装服务端错误）；切换会话/退出时中止流。上传成功文案保持"已接收，等待后台索引完成"，真实索引由后端 Worker 异步完成（v0.6 已接入 Qdrant 原生 BM25 + Dense 混合索引与查询侧 query-role Embedding），列表/详情可刷新看到 `ready`、`chunk_count` 与 `indexed_at`。

v0.5.0 前端：管理员知识库页面保持 v0.4 功能；上传成功文案更新为"已接收，等待后台索引完成"。

v0.4.0 前端：Vue 3 + TypeScript + Vite，在 v0.1 状态页、v0.2 认证、v0.3 会话工作区之上新增管理员知识库页面：知识库列表/创建/编辑/归档、TXT/MD 上传、文档列表（状态筛选/分页/刷新）、失败重试与带确认的幂等删除。

## 环境要求

- Node.js `^20.19.0` 或 `>=22.12.0` 与 npm（已在 Node.js 24 上验证）

## 安装

```powershell
cd frontend
npm install
```

## 开发服务

```powershell
npm run dev
```

浏览器访问 `http://127.0.0.1:5173`。后端地址从项目根目录 `.env` 的 `VITE_API_BASE_URL` 读取。

## 检查、测试与构建

```powershell
npm run typecheck   # vue-tsc --noEmit
npm run lint        # eslint .
npm run test        # vitest run（一次性，不留下 watch 进程）
npm run build       # vue-tsc --noEmit && vite build
```

## 路由

| 路径 | 权限 | 页面 |
| --- | --- | --- |
| `/login` `/register` | 公开 | 登录/注册（v0.2） |
| `/status` | 公开 | 系统状态页（v0.1） |
| `/` `/sessions/:session_id` | 登录用户 | 会话工作区（v0.3） |
| `/admin/knowledge-bases` | ADMIN | 知识库列表与创建 |
| `/admin/knowledge-bases/:id` | ADMIN | 详情、编辑、上传、文档列表 |

## 权限与安全

- auth store 中数据库返回的 `role` 是前端唯一判断来源；非 ADMIN 不显示管理入口，直接访问管理路径被重定向回工作区（提示不敏感）。后端 `403 FORBIDDEN` 仍是最终安全边界。
- 上传使用 `FormData` 且**不手工设置 multipart Content-Type/boundary**；`accept=.txt,.md,.pdf`；服务端验证为准。文本 PDF 优先读取原生文本层，扫描/混合 PDF 由异步 Worker OCR。
- 上传成功后显示"已接收，等待后台索引完成"提示，**不显示虚假百分比或 READY**；文档由后端 Worker 异步解析、Embedding 并写入 Qdrant 后变为 `ready`（可手动刷新）。
- 删除使用明确确认框（不展示路径）；DELETING 防重复操作；DELETED 不在默认列表。
- 路由切换/用户切换/卸载取消旧请求；退出清空管理员页面数据（不串账号）。
- 文件名、描述、关键词、错误文字一律 Vue 文本插值，不使用 `v-html`。
- API 客户端正确处理 JSON、multipart、动态 200/201/202、204 无 body、分页与统一错误；Bearer/Request ID 行为不回退。
- 浏览器代码不包含任何数据库、Qdrant 或模型凭据；只有 `VITE_` 前缀变量会暴露。
