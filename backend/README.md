# AI Customer Service — Backend (v0.2.0)

v0.2.0 后端：在 v0.1 健康检查骨架（配置加载、FastAPI 存活/就绪健康检查、MySQL 与 Qdrant 只读探测）之上新增用户认证闭环：`users` 表与 Alembic 迁移、邮箱/手机号注册、Argon2id 密码哈希、JWT 登录与当前用户接口、统一请求 ID 与错误结构。

## 环境要求

- Python 3.12（Windows 原生）
- MySQL 8（`users` 表与认证功能需要）
- Qdrant 服务（可选，`/health/ready` 探测需要；本版只读 `get_collections()`）

## 安装

在项目根目录把 `.env.example` 复制为 `.env` 并填写本地配置（MySQL 凭据、Qdrant、模型占位；`JWT_SECRET_KEY` 填写至少 32 字节随机值，`EMBEDDING_DIMENSIONS` 可留空）：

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

首个业务迁移为 `0001_create_users`（`86c11c058c26`），创建 `users` 表（含命名唯一索引与 CHECK 约束）；`backend/database/schema.sql` 提供等价的完整 schema。迁移连接信息由 `alembic/env.py` 从项目 Settings 构造，`alembic.ini` 不含任何凭据。

## 检查与测试

```powershell
.\.venv\Scripts\ruff check .
.\.venv\Scripts\mypy app
.\.venv\Scripts\python -m pytest
```

测试全部使用替身（fake session/hasher + monkeypatch），不连接真实 MySQL、Qdrant 或付费 API。

## 启动

```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## 接口

健康检查（v0.1 契约，版本返回 `0.2.0`）：

- `GET http://127.0.0.1:8000/health/live` — 进程存活
- `GET http://127.0.0.1:8000/health/ready` — MySQL、Qdrant 与 AI 配置就绪检查

认证（基础路径 `/api/v1`，响应均为 D0 envelope，含 `request_id`）：

- `POST /api/v1/auth/register` — 邮箱或手机号注册，成功 `201` 并签发 JWT；重复标识 `409 ACCOUNT_ALREADY_EXISTS`
- `POST /api/v1/auth/login` — 邮箱/手机号 + 密码登录，统一 `401 INVALID_CREDENTIALS`；成功更新 `last_login_at`
- `GET /api/v1/auth/me` — Bearer Token 校验并按数据库当前用户返回；`401 UNAUTHORIZED`

说明：

- 密码使用 Argon2id；登录使用进程级缓存的虚拟哈希降低账号存在性时序差异。
- `JWT_SECRET_KEY` 缺失或为占位时，应用与 `/health/live` 仍可启动，认证端点返回 `503 AUTH_NOT_CONFIGURED`。
- Token 响应带 `Cache-Control: no-store`；所有响应带 `X-Request-ID`；错误响应为统一 envelope，不泄漏密码、Token、数据库 URL 或内部堆栈。
- 浏览器代码不接触任何数据库、Qdrant 或模型凭据。
