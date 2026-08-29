# AI Customer Service — Backend (v0.3.0)

v0.3.0 后端：在 v0.1 健康检查骨架与 v0.2 用户认证闭环之上新增会话、消息与反馈闭环：`chat_sessions`/`messages`/`message_feedback` 三张业务表与第二个 Alembic 迁移、会话创建/分页列表/详情、按稳定游标读取消息历史、对已完成 AI 消息的反馈新增/更新/取消，以及不暴露为 API 的内部消息持久化服务（供自动测试、真实联调与后续问答版本复用）。

## 环境要求

- Python 3.12（Windows 原生）
- MySQL 8（业务表与认证功能需要）
- Qdrant 服务（可选，`/health/ready` 探测需要；本版只读 `get_collections()`）

## 安装

在项目根目录把 `.env.example` 复制为 `.env` 并填写本地配置（MySQL 凭据、Qdrant、模型占位；`JWT_SECRET_KEY` 填写至少 32 字节随机值）：

```powershell
Copy-Item -Path .env.example -Destination .env
```

在 `backend` 目录创建虚拟环境并安装依赖：

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
```

## 数据库迁移

```powershell
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m alembic current
```

迁移链：`0001_create_users`（`86c11c058c26`）→ `0002_create_conversation_tables`（`5bacd344b4eb`，head）。`0002` 按 `chat_sessions → messages → message_feedback` 顺序建表，`downgrade()` 反序删除。`backend/database/schema.sql` 提供从空库初始化的完整 schema（四表）。迁移连接信息由 `alembic/env.py` 从项目 Settings 构造，`alembic.ini` 不含任何凭据。

## 检查与测试

```powershell
.\.venv\Scripts\ruff check .
.\.venv\Scripts\mypy app
.\.venv\Scripts\python -m pytest
```

测试全部使用替身（fake session/hasher + monkeypatch），不连接真实 MySQL、Qdrant 或付费 API；并发/锁语义由真实联调验证。

## 启动

```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## 接口

健康检查（v0.1 契约，版本返回 `0.3.0`）：`GET /health/live`、`GET /health/ready`。

认证（v0.2 契约，基础路径 `/api/v1`）：`POST /auth/register`、`POST /auth/login`、`GET /auth/me`。

会话与反馈（全部需要 `Authorization: Bearer`，响应均为统一 envelope 含 `request_id`）：

- `POST /api/v1/sessions` — 创建会话，`title` 可省略/`null`（保存为 `新对话`），非空 trim 后 1–200 字符；成功 `201`
- `GET /api/v1/sessions?page=1&page_size=20&status=active` — 分页列表，固定按 `last_message_at DESC, id DESC` 排序，含 `message_count` 与 120 字 `last_message_preview`，页码超界返回空 `items` 和真实 `total/total_pages`
- `GET /api/v1/sessions/{session_id}` — 会话详情（元数据 + count，不内嵌消息）；不存在或非本人统一 `404 SESSION_NOT_FOUND`
- `GET /api/v1/sessions/{session_id}/messages?after_sequence_no=0&limit=50` — 游标历史，按 `sequence_no ASC`，`limit+1` 判断 `has_more`；USER 消息 `intent=null`，ASSISTANT 消息 `citations=[]`/`suggestions=[]`，仅内嵌当前用户的 `feedback`
- `PUT /api/v1/messages/{assistant_message_id}/feedback` — `{"rating":"like|dislike","comment":<0–1000 字符或 null>}`；首次 `201`、更新 `200`；仅本人会话中 `ASSISTANT + COMPLETED` 消息可反馈，否则 `404 MESSAGE_NOT_FOUND` / `409 MESSAGE_NOT_FEEDBACKABLE`
- `DELETE /api/v1/messages/{assistant_message_id}/feedback` — 取消反馈，存在与否均 `204`（无 body，带 `X-Request-ID`）

稳定错误码：`401 UNAUTHORIZED`、`404 SESSION_NOT_FOUND`、`404 MESSAGE_NOT_FOUND`、`409 MESSAGE_NOT_FEEDBACKABLE`、`422 VALIDATION_ERROR`、`503 AUTH_NOT_CONFIGURED`、`503 DEPENDENCY_UNAVAILABLE`。

说明：

- 本版没有公开消息写接口；`ConversationService.append_message` 是生产代码中的内部持久化方法（锁会话行 → 分配严格递增 `sequence_no` → 更新 `last_message_at`），不暴露为 Route。
- 所有权只使用服务端认证用户；不存在与不属于当前用户统一使用相同 `404` 语义，不泄露资源归属。
- 响应和日志不含 SQL、连接串、密码、Token、消息/反馈正文或内部堆栈；浏览器代码不接触任何数据库、Qdrant 或模型凭据。
