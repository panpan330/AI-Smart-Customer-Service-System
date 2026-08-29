# AI Customer Service — Backend (v0.5.0)

v0.5.0 后端：把 v0.4"已安全接收但等待索引"的闭环升级为真实 Dense 入库链路。新增：TXT/Markdown 严格解码与结构解析（`text-structure-v1`）、结构感知递归切块（`structure-recursive` v1，目标 500 / 最大 700 / 最小 80 / 重叠 100 Unicode 字符）、稳定 UUIDv5 Chunk/Point ID、DashScope `qwen3.7-text-embedding`（1024 维，原生 HTTP，无 SDK）、Qdrant Dense Collection（Cosine，幂等 upsert）、生产 INDEX Worker（含租约续期与 fence 检查）、`document_chunks` 持久化（Alembic 0004）与升级后的 DELETE 链路（Qdrant 全版本精确清理 + 文件删除 + 同一最终事务删除 Chunk 并标记 DELETED）。v0.4.1 为版本元数据与执行代理交接补丁。

v0.4.0 后端：在 v0.1 健康检查、v0.2 认证、v0.3 会话与反馈之上新增知识库元数据与异步任务闭环：`knowledge_bases`/`index_versions`/`documents`/`document_jobs` 四张表与第三个 Alembic 迁移、多知识库管理 REST API、TXT/MD 流式安全上传（内容嗅探 + SHA-256 + 原子移动）、文档查询/重试/幂等删除、MySQL 持久 Worker（租约/领取/退避/恢复/真实 DELETE handler）以及本地角色管理 CLI。

## 环境要求

- Python 3.12（Windows 原生）
- MySQL 8（业务表、认证与任务队列需要）
- Qdrant 服务（`/health/ready` 探测与 v0.5 Dense 索引需要；通过 `QDRANT_URL`/`QDRANT_API_KEY` 访问）
- DashScope Embedding API（`qwen3.7-text-embedding`，1024 维；Worker 索引时调用）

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

迁移链：`86c11c058c26`（users）→ `5bacd344b4eb`（会话/消息/反馈）→ `27b9b0125f7d`（知识库四表）→ `3f6c9d2e1a4b`（head，document_chunks）。`0003` 按 knowledge_bases → index_versions → documents → document_jobs 建表，`downgrade()` 反序；`0004` 只新增 `document_chunks`（唯一 `(document_id, index_version_id, chunk_index)`、FK RESTRICT、`chunk_index >= 0`、`char_count > 0`）。`documents.active_content_hash` 为 STORED 生成列（DELETED 时输出 NULL，使 `uk_documents_kb_active_hash` 支持删除后重传）。`backend/database/schema.sql` 提供从空库初始化的完整 schema（九表）。真实开发库只执行 upgrade。

## 角色管理 CLI

```powershell
python -m app.cli.users set-role --user-id <uuid> --role admin
python -m app.cli.users set-role --user-id <uuid> --role user
```

只接受严格 UUID 与 `admin/user`；目标用户必须已存在；输出仅含 UUID、旧/新角色与结果。先正常注册，再从 `/auth/me` 获取自己的 UUID，在受信任的本机终端执行。不提供公开提权 API、不创建默认管理员。

## Worker

```powershell
python -m app.workers.main --once        # 单轮：确保索引版本 + 恢复 + 领取 + 处理
python -m app.workers.main                # 循环模式（Ctrl+C 退出）
```

- 使用 `FOR UPDATE SKIP LOCKED` 领取，租约过期恢复、指数退避、fence token 防陈旧 Worker 覆盖；长任务处理期间以不大于 lease/3 的间隔续租。
- 启动时先执行 `ensure_current_index`：按冻结配置计算 canonical config hash，创建/复用 `index_versions` 行与项目专属 Qdrant Collection（同名但 schema 不一致时永久失败，绝不删除/覆盖），并把 v0.4 遗留的未绑定 INDEX 任务原子绑定到当前版本。
- 生产注册真实 `INDEX` 与 `DELETE` handler。INDEX：精确读取 → 解析 → 切块 → DashScope Embedding（20 条/批）→ Qdrant 幂等 upsert → Worker 最终 MySQL 事务替换 `document_chunks` 并置 `READY`。DELETE：按已知 Collection 逐一对 `document_id` 精确过滤删除并核对为零 → 精确删除文件 → 同一事务删除 Chunk 并置 `DELETED`。
- Worker 是独立进程；FastAPI lifespan 不自动启动轮询。进程内只创建一个 Qdrant/HTTP 客户端，退出时关闭；禁止跨事件循环复用。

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

健康检查（v0.1，版本 `0.5.0`）：`GET /health/live`、`GET /health/ready`（Qwen 未配置时 503 为预期，MySQL/Qdrant 为 up、`embedding_config=configured`）。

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
