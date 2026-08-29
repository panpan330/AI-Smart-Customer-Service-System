# AI Customer Service — Frontend (v0.3.0)

v0.3.0 前端：Vue 3 + TypeScript + Vite，在 v0.1 系统状态页与 v0.2 登录/注册/认证恢复之上新增会话工作区：左侧会话列表（新建/分页/标题/预览/消息数）、右侧历史消息（游标加载更多）与已完成 AI 消息的反馈交互（点赞/点踩、可选文字说明、修改/取消）。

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

## 路由

| 路径 | 权限 | 页面 |
| --- | --- | --- |
| `/login` | 公开（已登录跳工作区） | 登录 |
| `/register` | 公开（已登录跳工作区） | 注册（邮箱/手机号二选一） |
| `/status` | 公开 | 系统状态页（v0.1 功能） |
| `/` | 需要登录 | 会话工作区（无选中会话状态） |
| `/sessions/:session_id` | 需要登录 | 同一工作区并加载指定会话（深链，登录后安全恢复） |

## 安全与实现说明

- Access Token 仅保存在 `sessionStorage`（不使用 `localStorage`/Cookie/URL）；该方案仍受 XSS 风险影响，生产环境应评估更安全方案。
- API 客户端自动附加 `Authorization: Bearer` 与 `X-Request-ID`；认证接口以外的 `401` 会清除登录态并跳转登录；支持动态 201/200 与无 body 204。
- 退出登录清除认证与全部会话数据（避免串用户）；路由切换/卸载取消旧请求；消息按 `sequence_no` 去重与排序。
- 消息与反馈只通过 Vue 文本插值渲染（不使用 `v-html`）；反馈 textarea `maxlength=1000` 并有可访问 label；输入框为空时发送 `null`。
- 保存/删除反馈期间按钮禁用防重复提交，失败可重试且不乐观伪造成功。
- 本版不显示聊天输入框、发送按钮、引用或追问占位，不伪造 AI 消息；非 COMPLETED 的 AI 消息显示状态而非正常回答。
- 浏览器代码不包含任何 MySQL、Qdrant 或模型凭据；只有 `VITE_` 前缀变量会暴露给浏览器。
