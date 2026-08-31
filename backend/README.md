# AI Customer Service — Backend (v1.7.0)

v1.7.0 后端（本版：前端视觉与体验升级发布，API、数据库与后端业务行为不变）：后端仅同步版本字段（`app_version`/pyproject/测试断言），无任何路由、模型、迁移或业务逻辑改动。

v1.6.0 后端（最终评测与交付文档，不新增业务功能）：完成可复现的 RAG 最终评测（检索/严格兜底/引用/自动路由/Evidence Guard，固定数据与指标、离线替身为主 + 少量真实 Qwen，如实写入 `docs/RAG评估报告.md`）、核对更新九份交付文档（清理已过期描述、多模态待实现如实说明）、在 `项目说明.md` 完整记录 AI 工具使用（Codex/Reasonix/ZCode/DeepSeek/Superpowers 分工、受优化修正的真实案例、质量验证方式、不宣称任何工具永久更优）、在 `docs/AI架构设计.md` 补充终极挑战设计（Agent 识别需修改的微服务、并行/前后依赖、Mermaid 流程、以"用户下单后自动发送短信通知"为完整拆解示例；只做设计不开发 Agent 代码）、统一当前版本为 `1.6.0`、完成最终完整自动回归与启动冒烟、常规安全检查（不提交 secrets/私有 IP/绝对路径，不纳入敏感目录，清理真实联调数据进程）。

v1.5.0 后端：在 v1.4 Evidence Guard Pipeline 之上新增扫描 PDF OCR。`.pdf` 上传经 `%PDF-` 文件头校验；有原生文本层的页面走快速路径（pypdf 逐页提取，不触碰 OCR）；**无原生文本层的页面**（纯扫描/混合 PDF）由异步 INDEX Worker 按原页序对缺失页执行 OCR（RapidOCR 内嵌：`rapidocr` + onnxruntime/CPU，模型随 wheel 离线分发、运行时不联网下载，实例懒加载并复用），并在受限线程池内做并发/超时/页数/图片尺寸限制。每页 1-based `page_start`/`page_end` 从 parsing 贯穿 `ChunkSpec`/`ParsedChunk` → Qdrant payload → `document_chunks.page_start/page_end`，引用可追溯原页码。OCR 结果缓存（键含内容 `content_hash`+页码+引擎+版本+语言+配置签名，git-ignored `OCR_CACHE_DIR`），文档删除时按 `content_hash` 精确清理。OCR 相关失败统一 `failure_stage=OCR`（`OCR_UNAVAILABLE/OCR_TIMEOUT/OCR_SERVICE_FAILED/OCR_PAGE_CORRUPT/OCR_PAGE_LIMIT/OCR_IMAGE_LIMIT/OCR_LOW_QUALITY`，不暴露底层命令/路径/服务地址；`OCR_TIMEOUT`/`OCR_SERVICE_FAILED` 可重试），未启用 OCR 时扫描 PDF 仍走 `PDF_NO_TEXT`（`failure_stage=PARSE`）。前端文档失败提示新增失败阶段（如 `[OCR]`）并保留重试入口。

v0.9.0 后端：在 v0.8 多轮/改写/配额之上新增文本型 PDF 支持（`.pdf` 上传经 `%PDF-` 文件头校验、pypdf 文本提取、复用既有切块/Embedding/Qdrant 混合索引链路；扫描型/无文本层 PDF 走安全 `PARSE` 失败 `error_code=PDF_NO_TEXT`，加密、损坏或无法读取的 PDF 走 `PDF_PARSE_FAILED`，均 `failure_stage=PARSE`，不暴露底层异常，不实现 OCR）、仓库内置示例知识文档（`backend/seed/` 三篇）与幂等初始化命令 `python -m app.cli.init --admin-user-id <uuid>`（按 content_hash 幂等：READY 跳过、PROCESSING 复用等待、FAILED 复用重试；重复执行不新增知识库/文档/任务/向量，只处理与等待本次 seed 文档）。文档列表新增 `failure_stage`/`error` 可空字段用于前端失败提示。

v0.8.0 后端：在 v0.7 单轮核心 RAG 之上新增会话多轮上下文（最近 N 轮完整已完成 USER+ASSISTANT 对，严格按会话隔离，`rag-system-v2` Prompt 插入 `<conversation_history>`，历史只用于理解指代）、混合查询改写（规则判断 + `QWEN_AUX_MODEL` 单次非流式改写，失败/未配置安全回退原问题）、每用户每日可配置提问配额（`daily_usage_counters` 表，Asia/Shanghai 边界，`INSERT ... ON DUPLICATE KEY UPDATE` + `SELECT ... FOR UPDATE` 原子扣减，幂等重放不计数，已接受后兜底/失败/断连仍计数）、模型/检索有限重试（Qwen `stream_chat` 首 token 前指数退避 `QWEN_MAX_RETRIES` 次，检索 `RETRIEVAL_MAX_RETRIES` 次；改写不重试）、前端输入区展示剩余配额。`meta.quota` 与 `usage.quota_remaining` 由固定 null 填充为真实值；SSE 事件顺序、`delta.content`、引用、兜底与状态机保持兼容。

v0.7.0 后端：在 v0.6 混合检索底座之上新增单轮核心 RAG：`POST /sessions/{id}/answers/stream`（POST SSE）、接收事务（UUID 幂等键/请求哈希/同会话单活跃回答/知识库选择）、独立 Evidence Gate 与 `rag-system-v1` 冻结 Prompt、真实 Qwen Max 非思考模式流式生成（httpx 原生，无 SDK）、增量 Citation 校验（`[S#]` 与数字锚点）、`answer_runs`/`retrieval_results`/`message_citations` 三表持久化、固定兜底话术与断连终态；`/health/ready` 新增 `llm_config=configured`（Qwen 已配置时）。

v0.6.0 后端：在 v0.5 真实 Dense 入库闭环之上新增 Qdrant 原生 BM25 稀疏索引与受控混合重建。新增：命名 Dense `dense`（1024 维 Cosine）+ 命名 Sparse `bm25`（`qdrant/bm25`、multilingual、IDF Modifier、禁用 stemming/stopwords 的语言中立配置；见下方 1.18.2 兼容编码说明）的混合 Collection；v0.5 → v0.6 可恢复重建状态机（旧 ACTIVE 继续服务、BUILDING 混合版本、READY 文档重建任务、PROCESSING 任务改绑、对账后单事务原子切换、旧版本 RETIRED 保留）；查询侧 DashScope `text_type=query`（冻结英文 instruct，只在查询请求发送）；`app/ai/retrieval/` 内部 HybridRetriever（Dense/BM25 两路并发召回、精确相同 Filter、Payload 白名单校验、应用层确定性 RRF 融合、精确内容去重、内部检索诊断）；本地 `app.cli.indexes`（只读 status + 精确 retry-failed）。本版不新增公开检索/问答 API，不调用 Qwen，无 RAG 生成、门控、引用或 SSE。

v0.5.0 后端：把 v0.4"已安全接收但等待索引"的闭环升级为真实 Dense 入库链路（TXT/Markdown 解析、结构感知切块、DashScope Embedding、Qdrant Dense 索引、生产 INDEX Worker、`document_chunks` 持久化与同步删除）。v0.4.1 为版本元数据与执行代理交接补丁。

## 环境要求

- Python 3.12（Windows 原生）
- MySQL 8（业务表、认证与任务队列需要）
- Qdrant 服务（`/health/ready` 探测与 v0.6 混合索引需要；通过 `QDRANT_URL`/`QDRANT_API_KEY` 访问；版本需 ≥ 1.15.3 以支持 `qdrant/bm25` 原生透传，低于该版本以 `QDRANT_BM25_UNSUPPORTED` 停止）
- DashScope Embedding API（`qwen3.7-text-embedding`，1024 维；Worker 索引与检索查询时调用）
- 通义千问 API（默认主模型 `qwen3.7-max`、辅助模型 `qwen3.7-flash-2026-07-15`；真实问答、意图/改写与追问建议需要）

## 安装

把根目录 `.env.example` 复制为 `.env` 并填写本地配置（MySQL、Qdrant、模型占位、`JWT_SECRET_KEY`、`DOCUMENT_STORAGE_ROOT` 等）；`python-multipart` 为上传的必要运行依赖，已锁定在 `requirements.txt`。BM25 与检索参数（`QDRANT_BM25_*`、`EMBEDDING_QUERY_INSTRUCT`、`DENSE_TOP_K`/`BM25_TOP_K`/`FUSED_TOP_K`/`RRF_K`）已接入 Settings，代码默认值即冻结基线，不填也能运行。

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
```

## OCR（v1.5）

扫描 PDF OCR 依赖 `rapidocr`、`onnxruntime`（CPU）与 `pymupdf`，已随 `requirements.txt` 固定（`rapidocr==3.9.2`、`onnxruntime==1.29.0`、`pymupdf==1.28.2`）；OCR 模型随 `rapidocr` wheel 离线分发，运行时不联网下载。安装后验证环境：

```powershell
.\.venv\Scripts\rapidocr check
```

OCR 配置（`.env` / Settings，见 `.env.example`）：`OCR_ENABLED`、`OCR_ENGINE=rapidocr`、`OCR_ENGINE_VERSION`、`OCR_LANG`、`OCR_MAX_PAGES`（页数上限）、`OCR_MAX_IMAGE_SIDE` / `OCR_MAX_IMAGE_PIXELS`（图片尺寸限制）、`OCR_DPI`、`OCR_WORKER_THREADS`（受限线程池并发）、`OCR_TIMEOUT_SECONDS`（单页超时）、`OCR_MIN_CONFIDENCE`（低质量阈值）、`OCR_CACHE_DIR`（缓存目录）。缓存键 = SHA-256(内容 `content_hash` + 页码 + 引擎 + 版本 + 语言 + 配置签名)；删除文档时按 `content_hash` 精确清理，不影响其他文档缓存。只有存在无原生文本层页面的 PDF 才会初始化/调用 OCR（TXT/MD/文本 PDF 不触碰）。

## 数据库迁移

```powershell
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m alembic current
```

迁移链：`86c11c058c26`（users）→ `5bacd344b4eb`（会话/消息/反馈）→ `27b9b0125f7d`（知识库四表）→ `3f6c9d2e1a4b`（document_chunks）→ `9f4a7c2d1b6e`（RAG 三表）→ `6f35b071cfd2d5aff0baf29f`（每日配额）→ `a2c4e8b6d0f1`（检索分数改为 DOUBLE）→ `b3d5f4902c11`（head，追问建议）。`documents.active_content_hash` 为 STORED 生成列（DELETED 时输出 NULL，使 `uk_documents_kb_active_hash` 支持删除后重传）。`backend/database/schema.sql` 提供从空库初始化的完整 14 表 schema；真实开发库使用 Alembic `upgrade head`。

## 角色管理 CLI

```powershell
python -m app.cli.users set-role --user-id <uuid> --role admin
python -m app.cli.users set-role --user-id <uuid> --role user
```

只接受严格 UUID 与 `admin/user`；目标用户必须已存在；输出仅含 UUID、旧/新角色与结果。先正常注册，再从 `/auth/me` 获取自己的 UUID，在受信任的本机终端执行。不提供公开提权 API、不创建默认管理员。

## 索引版本 CLI（v0.6）

```powershell
python -m app.cli.indexes status
python -m app.cli.indexes retry-failed --version-id <uuid>
```

`status` 只读输出版本 id/名称/状态/稀疏算法与 MySQL Chunk 安全计数，不输出 Collection 地址、文档名或正文。`retry-failed` 只接受精确 BUILDING 混合版本，把属于该目标且 FAILED、文档未进入删除状态的 INDEX 任务受控重置为 PENDING（清空租约/错误/attempts）；其他目标或状态一律不写入。

## Worker

```powershell
python -m app.workers.main --once        # 单轮：确保索引版本 + 恢复 + 领取 + 处理 + 尝试激活
python -m app.workers.main                # 循环模式（Ctrl+C 退出）
```

- 使用 `FOR UPDATE SKIP LOCKED` 领取，租约过期恢复、指数退避、fence token 防陈旧 Worker 覆盖；长任务处理期间以不大于 lease/3 的间隔续租；最终 MySQL 事务遇到数据库冲突（如死锁）按 RETRY_WAIT 安全重试。
- 启动时先执行 `ensure_current_index`：首次安装创建/复用 BUILDING 行与混合 Collection 并原子激活；ACTIVE 配置一致时幂等复用；存在 v0.5 遗留 Dense-only ACTIVE（模型/解析/切块一致且 sparse 为 NONE/NONE）时进入受控重建：保持旧 ACTIVE 服务，创建 BUILDING 混合版本，原子改绑合法 PROCESSING 任务，为 READY 文档创建重建任务，租约未过期的旧 RUNNING 任务以 `INDEX_REBUILD_WORKER_CONFLICT` 阻塞迁移。
- 每轮（含 `--once` 结束前）尝试 `try_activate_building`：对账（目标版本无未收敛/FAILED 任务、旧版本无未收敛任务、每个 READY 文档有目标 Chunk、成功 PROCESSING 文档有目标 Chunk、MySQL Chunk 总数与 Qdrant 精确 Point 数一致）通过后，在单个 MySQL 事务内 RETIRED 旧版本 → ACTIVE 新版本 → 原子切换文档（含 PROCESSING 成功文档此时才 READY）；任何失败回滚并保持旧 ACTIVE，任意时刻最多一个 ACTIVE。
- 生产注册真实 `INDEX` 与 `DELETE` handler。INDEX：解析 → 切块 → DashScope Embedding → 每个 Point 一次 upsert 同时写命名 `dense` 向量与 `qdrant/bm25` Document（文档/查询共用同一冻结 options 构造函数）→ Worker 最终 MySQL 事务替换 `document_chunks`；目标版本 BUILDING 时只写 Chunk + SUCCEEDED，不提前改文档状态。
- **Qdrant 1.18.2 BM25 兼容编码**：服务端 1.18.2 尚未支持 `{"type": "none"}` 的显式 disabled stemmer（该格式自 1.19 起可用）。本版 BM25 options 使用 `language: "none"` + 空 stopwords（`{"languages": [], "custom": []}`）的语言中立形式，语义与禁用 stemming 等价，并保留型号、数字、否定词与例外词；索引 canonical 配置中的 `sparse_stemmer` 仍为 `NONE`，配置哈希不变。升级 Qdrant 到 1.19+ 后可改用显式 disabled stemmer，不改变索引语义。
- DELETE：按已知 Collection 逐一对 `document_id`（可加 `index_version_id`）精确过滤删除并核对为零 → 精确删除文件 → 同一事务删除 Chunk 并置 `DELETED`。
- Worker 是独立进程；FastAPI lifespan 不自动启动轮询。进程内只创建一个 Qdrant/HTTP 客户端，退出时关闭；禁止跨事件循环复用。

## 混合检索（内部能力，v0.6）

`app/ai/retrieval/` 提供后端内部 HybridRetriever（无公开 API）：query-role Dense Embedding（`text_type=query` + 冻结 instruct）后，对同一精确 `knowledge_base_id + index_version_id` Filter 并发执行命名 `dense` 与命名 `bm25` 两路 Qdrant 查询（白名单 Payload、`with_vectors=false`）；每路按 `score DESC, chunk_id ASC` 得到 1-based rank，Payload 逐字段校验（缺失/跨库/跨版本/类型非法 → `RETRIEVAL_INDEX_CORRUPT`）；应用层 RRF（k=60，权重 1:1，只使用排名，绝不作为相似度/可信度/有无答案阈值）、稳定 tie-break、同 `content_hash` 精确去重与 Fused Top-K 截断；返回完整内部诊断（两路原始分数/排名、融合排名、去重原因、`hybrid-rrf-<hash12>` 配置版本、安全耗时/usage）。任一分支失败取消并等待同级任务后返回安全依赖错误，绝不静默降级为空结果或单路伪装成功。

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

健康检查：`GET /health/live`、`GET /health/ready`（当前版本 `1.7.0`；Qwen 未配置时 ready 返回 503 为预期，并如实标注 `llm_config=not_configured`）。

认证（v0.2）：`POST /auth/register`、`POST /auth/login`、`GET /auth/me`。

会话与反馈（v0.3）：`/sessions**`、`/messages/{id}/feedback`。

知识库与文档（v0.4，全部要求当前数据库用户为 `ADMIN + ACTIVE`，非管理员统一 `403 FORBIDDEN`）：

- `POST /api/v1/knowledge-bases` — 创建（`name` 1–150、`description` 1–5000、`routing_keywords` ≤50 项 casefold 去重）；同名 `409 KNOWLEDGE_BASE_ALREADY_EXISTS`
- `GET /api/v1/knowledge-bases` — 分页列表（`status=active|archived`，`created_at DESC, id DESC`，counts 集合查询无 N+1）
- `GET/PATCH /api/v1/knowledge-bases/{id}` — 详情 / 修改（行锁；至少一个字段；`status` 可归档与恢复；ARCHIVED 禁止新上传但可读）
- `POST /api/v1/knowledge-bases/{id}/documents` — 上传（`multipart` 单 `file` 字段；`.txt/.md/.pdf` 大小写不敏感；最大 `MAX_UPLOAD_SIZE_MB`（默认 20 MiB）；64 KiB 分块流式写入、SHA-256；文本文件做二进制签名/NUL/控制字节嗅探，PDF 做 `%PDF-` 文件头校验；临时文件原子 `os.replace` 到系统 storage key；成功 `202` 返回 document(PROCESSING) + job(INDEX, PENDING, target=NULL)）
  - 不支持的扩展名、无扩展或双扩展 → `415 UNSUPPORTED_FILE_TYPE`；伪 PDF 文件头同样返回 `415`；超限 → `413 FILE_TOO_LARGE`；空文件 → `422`；同库活动内容哈希重复 → `409 DUPLICATE_DOCUMENT`（DELETED 后可重传）；向 ARCHIVED 库上传 → `409 INVALID_RESOURCE_STATE`
  - 扫描/混合 PDF：上传成功即 `202`；`OCR_ENABLED=true` 时无原生文本层页面在异步 Worker 中 OCR 识别并按页序索引（OCR 失败 `failure_stage=OCR`）；未启用 OCR 时扫描 PDF 以 `PDF_NO_TEXT`（`failure_stage=PARSE`）失败
- `GET /api/v1/knowledge-bases/{id}/documents` — 文档分页（`status=processing|ready|failed|deleting|delete_failed`，省略时排除 DELETED）
- `GET /api/v1/documents/{id}` — 详情（含 `content_hash`、安全错误摘要与最近任务；**不返回 storage key、绝对路径、lease 或正文**）
- `POST /api/v1/documents/{id}/retry` — FAILED→PROCESSING / DELETE_FAILED→DELETING，新 job 使用递增 generation 的幂等键；其他状态 `409 DOCUMENT_NOT_RETRYABLE`
- `DELETE /api/v1/documents/{id}` — 幂等删除：PROCESSING/READY/FAILED→DELETING + 取消待处理 INDEX + 建 DELETE job `202`；DELETING 返回同一活动 job `202`；DELETE_FAILED `409`；DELETED `204`（无 body 带 `X-Request-ID`）

v0.6 不新增公开端点：检索是后端内部能力，普通用户与前端不接触内部分数。

稳定错误码：`401 UNAUTHORIZED`、`403 FORBIDDEN`、`404 KNOWLEDGE_BASE_NOT_FOUND/DOCUMENT_NOT_FOUND`、`409 KNOWLEDGE_BASE_ALREADY_EXISTS/DUPLICATE_DOCUMENT/DOCUMENT_NOT_RETRYABLE/INVALID_RESOURCE_STATE`、`413 FILE_TOO_LARGE`、`415 UNSUPPORTED_FILE_TYPE`、`422 VALIDATION_ERROR`、`503 STORAGE_UNAVAILABLE/DEPENDENCY_UNAVAILABLE/AUTH_NOT_CONFIGURED`。

安全说明：

- 上传为可补偿流程：短预检 → 流式接收（不持长事务）→ 事务内锁知识库复核 → 插入 doc/job（唯一哈希约束先验证）→ 原子移动 → 提交；commit 结果不确定时用新 session 复核，绝不盲目删除可能已提交的正式文件。
- 展示名绝不参与磁盘路径拼接；storage key 为系统生成相对键，每次写删都 resolve 后验证在 storage root 内；storage root 拒绝文件系统根/用户主目录/项目根。
- 响应与日志不含 SQL、连接串、密码、Token、绝对路径、文件正文或内部堆栈；检索诊断不含查询、向量、Key、URL 或原始供应商响应；浏览器代码不接触数据库/Qdrant/模型凭据。
