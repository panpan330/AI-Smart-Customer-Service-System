# AI Customer Service — Backend (v0.4.1)

v0.4.1 为执行代理交接与版本元数据校正补丁：当前发布版本统一为 `0.4.1`，并修正健康检查文档示例；业务行为与 v0.4.0 完全一致，未改动数据库、接口契约、依赖或 Worker 逻辑。

v0.4.0 后端：在 v0.1 健康检查、v0.2 认证、v0.3 会话与反馈之上新增知识库元数据与异步任务闭环：`knowledge_bases`/`index_versions`/`documents`/`document_jobs` 四张表与第三个 Alembic 迁移、多知识库管理 REST API、TXT/MD 流式安全上传（内容嗅探 + SHA-256 + 原子移动）、文档查询/重试/幂等删除、MySQL 持久 Worker（租约/领取/退避/恢复/真实 DELETE handler）以及本地角色管理 CLI。

## 环境要求

- Python 3.12（Windows 原生）
- MySQL 8（业务表、认证与任务队列需要）
- Qdrant 服务（可选，`/health/ready` 探测需要；本版只读 `get_collections()`，不写入）

## 安装

把根目录 `.env.example` 复制为 `.env` 并填写本地配置（MySQL、Qdrant、模型占位、`JWT_SECRET_KEY`、`DOCUMENT_STORAGE_ROOT` 等）；`python-multipart` 为上传的必要运行依赖，已锁定在 `requirements.txt`。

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

迁移链：`86c11c058c26`（users）→ `5bacd344b4eb`（会话/消息/反馈）→ `27b9b0125f7d`（head，知识库四表）。`0003` 按 knowledge_bases → index_versions → documents → document_jobs 建表，`downgrade()` 反序。`documents.active_content_hash` 为 STORED 生成列（DELETED 时输出 NULL，使 `uk_documents_kb_active_hash` 支持删除后重传）。`backend/database/schema.sql` 提供从空库初始化的完整 schema（八表）。真实开发库只执行 upgrade。

## 角色管理 CLI

```powershell
python -m app.cli.users set-role --user-id <uuid> --role admin
python -m app.cli.users set-role --user-id <uuid> --role user
```

只接受严格 UUID 与 `admin/user`；目标用户必须已存在；输出仅含 UUID、旧/新角色与结果。先正常注册，再从 `/auth/me` 获取自己的 UUID，在受信任的本机终端执行。不提供公开提权 API、不创建默认管理员。

## Worker

```powershell
python -m app.workers.main --once        # 单轮：恢复 + 领取 + 处理
python -m app.workers.main                # 循环模式（Ctrl+C 退出）
```

- 使用 `FOR UPDATE SKIP LOCKED` 领取，租约过期恢复、指数退避、fence token 防陈旧 Worker 覆盖。
- 生产只注册 DELETE handler；**未绑定 `target_index_version_id` 的 INDEX 任务不被领取**，普通上传的文档保持 PROCESSING（"等待索引"），直到 v0.5 真实索引 Worker 可用。不伪造索引成功。
- Worker 是独立进程；FastAPI lifespan 不自动启动轮询。

## 检查与测试

```powershell
.\.venv\Scripts\ruff check .
.\.venv\Scripts\mypy app
.\.venv\Scripts\python -m pytest
```

## 启动

```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## 接口

健康检查（v0.1，版本 `0.4.1`）：`GET /health/live`、`GET /health/ready`（模型占位时 503 为预期，MySQL/Qdrant 为 up）。

认证（v0.2）：`POST /auth/register`、`POST /auth/login`、`GET /auth/me`。

会话与反馈（v0.3）：`/sessions**`、`/messages/{id}/feedback`。

知识库与文档（v0.4，全部要求当前数据库用户为 `ADMIN + ACTIVE`，非管理员统一 `403 FORBIDDEN`）：

- `POST /api/v1/knowledge-bases` — 创建（`name` 1–150、`description` 1–5000、`routing_keywords` ≤50 项 casefold 去重）；同名 `409 KNOWLEDGE_BASE_ALREADY_EXISTS`
- `GET /api/v1/knowledge-bases` — 分页列表（`status=active|archived`，`created_at DESC, id DESC`，counts 集合查询无 N+1）
- `GET/PATCH /api/v1/knowledge-bases/{id}` — 详情 / 修改（行锁；至少一个字段；`status` 可归档与恢复；ARCHIVED 禁止新上传但可读）
- `POST /api/v1/knowledge-bases/{id}/documents` — 上传（`multipart` 单 `file` 字段；`.txt/.md` 大小写不敏感；最大 `MAX_UPLOAD_SIZE_MB`（默认 20 MiB）；64 KiB 分块流式写入、SHA-256、PDF/ZIP/PNG/JPEG/GIF/PE/ELF 签名 + NUL + 控制字节比例嗅探；临时文件原子 `os.replace` 到系统 storage key；成功 `202` 返回 document(PROCESSING) + job(INDEX, PENDING, target=NULL)）
  - `.pdf`/无扩展/双扩展 → `415 UNSUPPORTED_FILE_TYPE`；超限 → `413 FILE_TOO_LARGE`；空文件 → `422`；同库活动内容哈希重复 → `409 DUPLICATE_DOCUMENT`（DELETED 后可重传）；向 ARCHIVED 库上传 → `409 INVALID_RESOURCE_STATE`
- `GET /api/v1/knowledge-bases/{id}/documents` — 文档分页（`status=processing|ready|failed|deleting|delete_failed`，省略时排除 DELETED）
- `GET /api/v1/documents/{id}` — 详情（含 `content_hash`、安全错误摘要与最近任务；**不返回 storage key、绝对路径、lease 或正文**）
- `POST /api/v1/documents/{id}/retry` — FAILED→PROCESSING / DELETE_FAILED→DELETING，新 job 使用递增 generation 的幂等键；其他状态 `409 DOCUMENT_NOT_RETRYABLE`
- `DELETE /api/v1/documents/{id}` — 幂等删除：PROCESSING/READY/FAILED→DELETING + 取消待处理 INDEX + 建 DELETE job `202`；DELETING 返回同一活动 job `202`；DELETE_FAILED `409`；DELETED `204`（无 body 带 `X-Request-ID`）

稳定错误码：`401 UNAUTHORIZED`、`403 FORBIDDEN`、`404 KNOWLEDGE_BASE_NOT_FOUND/DOCUMENT_NOT_FOUND`、`409 KNOWLEDGE_BASE_ALREADY_EXISTS/DUPLICATE_DOCUMENT/DOCUMENT_NOT_RETRYABLE/INVALID_RESOURCE_STATE`、`413 FILE_TOO_LARGE`、`415 UNSUPPORTED_FILE_TYPE`、`422 VALIDATION_ERROR`、`503 STORAGE_UNAVAILABLE/DEPENDENCY_UNAVAILABLE/AUTH_NOT_CONFIGURED`。

安全说明：

- 上传为可补偿流程：短预检 → 流式接收（不持长事务）→ 事务内锁知识库复核 → 插入 doc/job（唯一哈希约束先验证）→ 原子移动 → 提交；commit 结果不确定时用新 session 复核，绝不盲目删除可能已提交的正式文件。
- 展示名绝不参与磁盘路径拼接；storage key 为系统生成相对键，每次写删都 resolve 后验证在 storage root 内；storage root 拒绝文件系统根/用户主目录/项目根。
- 响应与日志不含 SQL、连接串、密码、Token、绝对路径、文件正文或内部堆栈；浏览器代码不接触数据库/Qdrant/模型凭据。
