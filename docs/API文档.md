# API 文档

> 设计阶段：D0  
> API 版本：v1  
> 基础路径：`/api/v1`  
> 数据格式：JSON UTF-8；文档上传使用 `multipart/form-data`；问答使用 POST SSE。

## 1. 设计约定

### 1.1 协议与命名

- 除 SSE 外，请求和响应均使用 `application/json; charset=utf-8`。
- JSON 字段使用 `snake_case`，枚举值使用小写英文。
- ID 为 UUID 字符串；时间使用 RFC 3339 UTC，例如 `2026-08-28T02:30:15.123Z`。
- API 统一挂载在 `/api/v1`；健康检查位于 `/health`，不参与业务版本。
- 前端不得提交历史消息或 Prompt。后端根据 `session_id` 从数据库读取最近 N 轮，防止伪造其他会话上下文。
- 未知 JSON 字段默认拒绝，避免拼写错误被静默忽略。

### 1.2 认证

除健康检查、注册和登录外，接口均使用：

```http
Authorization: Bearer <access_token>
```

当前笔试版本使用短期 JWT Access Token，不实现 Refresh Token、短信验证和密码找回。Token 过期后重新登录。普通用户只能访问自己的会话、消息和反馈；知识库写操作与管理统计需要 `admin` 角色。

### 1.3 请求追踪

客户端可以传入：

```http
X-Request-ID: 5ca1ed67-b6f9-45db-84e3-1f32b4125170
```

若未提供，服务端生成 UUID。所有 JSON 响应、SSE `meta/error` 事件及后端结构化日志都包含该请求 ID。服务端不会盲目信任非 UUID 请求 ID。

### 1.4 普通成功响应

单资源：

```json
{
  "data": {
    "id": "9fa819e1-385a-4a68-b580-364782623c1a"
  },
  "request_id": "5ca1ed67-b6f9-45db-84e3-1f32b4125170"
}
```

分页资源：

```json
{
  "data": {
    "items": []
  },
  "meta": {
    "page": 1,
    "page_size": 20,
    "total": 0,
    "total_pages": 0
  },
  "request_id": "5ca1ed67-b6f9-45db-84e3-1f32b4125170"
}
```

页码从 1 开始，默认 `page_size=20`，最大 100。会话消息使用 `sequence_no` 游标，避免生成新消息时发生翻页漂移。

### 1.5 统一错误响应

```json
{
  "error": {
    "code": "QUESTION_TOO_LONG",
    "message": "问题不能超过 500 个字符",
    "details": {
      "fields": [
        {
          "field": "question",
          "reason": "max_length",
          "limit": 500
        }
      ]
    },
    "retryable": false
  },
  "request_id": "5ca1ed67-b6f9-45db-84e3-1f32b4125170"
}
```

- `code` 是前端判断逻辑使用的稳定英文码。
- `message` 是可展示的中文说明，不作为程序判断依据。
- `details` 可选且始终为 JSON 对象；字段错误放在 `details.fields` 数组中。
- `retryable` 表示使用相同业务输入稍后重试是否可能成功。
- 生产响应永不包含堆栈、SQL、内部文件路径、API Key 或上游完整响应。
- FastAPI 默认校验异常也转换成该结构，避免出现两种 422 格式。

v0.2.0 已落地的补充细节：

- FastAPI/Pydantic 校验错误统一转换为 `422 VALIDATION_ERROR`，`details.fields` 每项只含字段路径、稳定原因码和安全限制值；不包含输入原值、密码或请求体。
- 认证接口在 JWT 未配置（`JWT_SECRET_KEY` 缺失或为占位值）时返回 `503 AUTH_NOT_CONFIGURED`，应用本身与 `/health/live` 仍可启动。
- 所有响应带 `X-Request-ID`（合法客户端 UUID 沿用，否则服务端生成）；Token 响应带 `Cache-Control: no-store` 与 `Pragma: no-cache`。

v0.3.0 已落地的补充细节：

- 稳定错误码新增：`404 SESSION_NOT_FOUND`（会话不存在或不可见）、`404 MESSAGE_NOT_FOUND`（消息不存在或不可见）、`409 MESSAGE_NOT_FEEDBACKABLE`（非 ASSISTANT 或非 COMPLETED 的消息不可反馈）、`503 DEPENDENCY_UNAVAILABLE`（未被业务层处理的数据库依赖异常，retryable=true）。不存在与不属于当前用户统一使用相同 404，不泄露资源归属。
- 会话列表使用 D0 分页 envelope（`data.items` + 顶层 `meta`）；排序固定为 `last_message_at DESC, id DESC`（空会话排最后）；`message_count` 为该会话全部可见消息数；`last_message_preview` 取最高 `sequence_no` 消息正文，空白折叠为单个空格、截断 120 字符（超长保留前 119 字符加 `…`），空会话为 `null`。
- 消息历史按 `(session_id, sequence_no)` 唯一索引与 `limit+1` 游标读取，`next_after_sequence_no` 为本页最后一条序号；`citations=[]`、`suggestions=[]`、`intent=null` 是本版真实边界，不伪造内容；历史只内嵌当前用户的 `feedback`。
- 反馈 `PUT` 为完整替换：`rating` 必填仅 `like/dislike`，`comment` 为 0–1000 字符或 `null`（省略/`null` 清除原评论）；首次 `201`、更新 `200`，更新保留原 `id/created_at`；`DELETE` 幂等返回 `204`（无 body，仍带 `X-Request-ID`）。
- 本版没有公开消息写接口；内部消息持久化（`ConversationService.append_message`）在事务内锁会话行并分配严格递增 `sequence_no`，供测试/联调与后续问答版本复用。

v0.4.0 已落地的补充细节：

- 权限：所有 `/api/v1/knowledge-bases**` 与 `/api/v1/documents**` 接口要求当前数据库用户为 `ADMIN + ACTIVE`，非管理员统一 `403 FORBIDDEN`，角色检查先于具体资源查询（不可用 404/409 差异探测管理员资源）。
- 稳定错误码新增：`403 FORBIDDEN`、`404 KNOWLEDGE_BASE_NOT_FOUND`、`404 DOCUMENT_NOT_FOUND`、`409 KNOWLEDGE_BASE_ALREADY_EXISTS`（仅映射 `uk_knowledge_bases_name`）、`409 DUPLICATE_DOCUMENT`（仅映射 `uk_documents_kb_active_hash`）、`409 DOCUMENT_NOT_RETRYABLE`、`409 INVALID_RESOURCE_STATE`、`413 FILE_TOO_LARGE`、`415 UNSUPPORTED_FILE_TYPE`、`503 STORAGE_UNAVAILABLE`。
- 知识库：`name` trim 1–150（数据库唯一比较沿用项目 collation，大小写不同但等价名称也冲突）、`description` 1–5000、`routing_keywords` ≤50 项按 casefold 去重保留首次原文与顺序；列表 `document_count` 排除 DELETED、`ready_document_count` 只统计 READY，计数为集合查询无 N+1；PATCH 至少一个字段且显式 `null` 拒绝；ARCHIVED 不删文档但禁止新上传。
- 上传：multipart 单 `file` 字段；扩展名大小写不敏感仅 `.txt/.md/.pdf`；`file_type` 输出不带点；64 KiB 固定分块读取（禁止整文件读入内存）；服务端确定性嗅探——`.txt/.md` 走文本嗅探（PDF/ZIP/PNG/JPEG/GIF/PE/ELF 签名、任意 NUL、C0+DEL 控制字节全文占比 >5% 拒绝），`.pdf` 走 `%PDF-` 文件头校验（PDF 为合法二进制，跳过文本嗅探，非 `%PDF-` 头拒绝）；`storage_key` 为 `{kb_id}/{doc_id}/{doc_id}{ext}` 系统相对键，展示名绝不参与磁盘路径；成功 `202` 保持 D0 `document + job` 结构。
- 重复内容：`SHA-256(原始字节)` 在知识库内所有非 DELETED 文档逻辑唯一；DELETING/DELETE_FAILED 仍冲突，进入 DELETED（生成列输出 NULL）后可重传。
- 文档删除：PROCESSING/READY/FAILED → DELETING 并取消该文档 PENDING/RETRY_WAIT 的 INDEX job、建 DELETE job（`202`）；DELETING 返回同一活动 job（`202`）；DELETE_FAILED 需先 `/retry`（`409`）；DELETED `204` 无 body 带 `X-Request-ID`；对 RUNNING INDEX 不篡改 lease，Worker 完成阶段发现 DELETING 时任务置 CANCELLED，绝不把文档改回 READY。
- 任务与 Worker：`document_jobs` 持久化 `PENDING/RUNNING/RETRY_WAIT/SUCCEEDED/FAILED/CANCELLED`；`FOR UPDATE SKIP LOCKED` 领取且 INDEX 必须绑定 `target_index_version_id`（v0.4 普通上传的未绑定 INDEX 保持 PENDING 不被领取）；fence token 防陈旧 Worker 覆盖；指数退避（base×2^(attempt-1) 封顶 + 小抖动）；过期租约恢复不增加 attempt_count、INDEX 遇到删除中/已删除文档直接 CANCELLED；DELETE handler 只删除精确文件（不存在视为成功）、非法 storage key 为 permanent 安全错误。
- 内部消息：`documents.active_content_hash` 为 STORED 生成列（`CASE WHEN status <> 'DELETED' THEN content_hash ELSE NULL END`），应用不得手工赋值；详情 API 返回 `content_hash` 但不返回 storage_key/绝对路径/lease/正文。
- 本版（v0.4）没有真实 INDEX handler、没有 Embedding/Qdrant 写入；"未真实索引"边界如实体现在 API 状态、运行指南与 UI（上传停留在 PROCESSING/等待索引）。**该边界属于 v0.4，v0.5.0 已实现真实索引**。

v0.5.0 已落地的补充细节：

- 上传契约不变（`202 processing + pending job`）；Worker 启动时把未绑定 INDEX 任务绑定到当前索引版本并领取处理。
- Worker 成功后：列表/详情真实显示 `ready`、`chunk_count > 0`、`indexed_at` 与 `active_index_version`（详情字段）；失败详情仍只显示安全 stage/code/message（新增 `PARSE`/`CHUNK`/`EMBED`/`OCR` 阶段，其中 OCR 相关失败 `failure_stage=OCR`）。
- 删除最终状态按原契约；DELETE Worker 现在会清理 Qdrant 全版本 Point、精确删除原文件并在同一事务删除 `document_chunks`，随后文档进入 `DELETED`（列表默认不再返回）。
- `/health/ready` 中 `embedding_config` 基于 DashScope 新字段（`EMBEDDING_API_KEY`/`EMBEDDING_BASE_URL`）；Qwen 未配置时总体 503 为预期。

v0.7.0 已落地的补充细节：

- 新增 `POST /api/v1/sessions/{session_id}/answers/stream`（POST SSE，需 Bearer Token 与 `Idempotency-Key: <UUID>`）。建流前保持既有 400/401/404/409/422 语义；多个可查询知识库（ACTIVE 且至少一个 READY 文档）时返回 `409 KNOWLEDGE_BASE_SELECTION_REQUIRED`，不暗选。
- SSE 事件顺序：`meta(quota:{limit,used,remaining,reset_at}) → status:retrieving → [status:classifying → intent] → route → status:generating → delta×N → sources → [warning?] → suggestions(ready:[...] 或 skipped,[]) → usage(tokens,quota_remaining) → done(completed,normal)`；意图识别启用时在检索后、生成前增加 `status:classifying`（正在识别问题类型）与 `intent`（识别结果，失败为 `unknown`）；兜底为 `meta → status:retrieving → [status:classifying → intent] → delta(固定兜底) → sources([]) → suggestions(skipped) → usage(tokens=0,quota_remaining) → done(fallback,no_evidence)`；重放为 `meta(replayed=true) → delta → sources → suggestions → usage → done`（不检索、不调用模型）。建流后失败只发一个 `error` 事件后关闭。
- 幂等语义：同键同哈希的 `COMPLETED/FALLBACK` 返回重放；活跃返回 `409 REQUEST_IN_PROGRESS`（details 含 run_id）；`FAILED/CANCELLED` 返回 `409 IDEMPOTENT_REQUEST_TERMINAL`；同键不同哈希 `409 IDEMPOTENCY_KEY_REUSED`；另一键命中活跃运行 `409 SESSION_BUSY`。
- 每日配额（v0.8）：每用户每日按 `Asia/Shanghai` 计数，上限 `DAILY_QUESTION_LIMIT`（默认 100）；超出返回 `429 DAILY_QUOTA_EXCEEDED`（details 含 limit/used）。`meta.quota` 为 `{limit,used,remaining,reset_at}`，`usage.quota_remaining` 为剩余值；幂等重放不扣减，已接受后的兜底/失败/断连仍计数。本轮会话携带最近 `HISTORY_MAX_TURNS` 轮完整已完成 USER+ASSISTANT 历史，并以**一次** `QWEN_AUX_MODEL` 调用同时完成意图识别与追问改写（失败安全回退 `unknown` 与原问题）。追问建议（v1.1）：仅正常完成且引用到证据后，用 `QWEN_AUX_MODEL` 追加一次调用生成 2–3 条可点击追问并持久化到 `message_suggestions`；生成失败发 `warning` 事件（不改回答成功状态）；检索无证据（固定兜底）、`FAILED`、`CANCELLED` 一律不生成（`suggestions` 为 `skipped,[]`）。历史/重放读回持久化建议。自动知识库路由（v1.2）：当存在多个 ACTIVE 且有 READY 文档的候选库时，后端在检索阶段自动选择最相关的 1–2 个库（查询 Dense 向量只生成一次并复用，路由评估用 `routing_keywords` 精确命中 + `name/description` 词法重叠 + 一次联合 Dense 探测最高分；高置信选单库，低置信或跨域最多选 2 库）；对选中的库用联合过滤执行一次完整 Dense+BM25 检索，在联合候选集上做全局 RRF/精确去重/Fused Top-K 与 Evidence Gate（source_no 跨库连续分配）；首选库无证据时进行一次受限扩展到第二候选库，避免错误路由静默漏检；最终仍无证据则固定兜底。最终选中的知识库写入 `answer_runs.routed_knowledge_base_ids`，SSE 通过 `route` 事件返回策略与可展示名称，重放/历史保持一致；不再返回 `KNOWLEDGE_BASE_SELECTION_REQUIRED`。Evidence Guard Pipeline（v1.4）：检索候选会转为可追踪 Evidence Card（按文档/标题分组、相邻高重叠去重、多子问题锚点覆盖检查）并赋予 P0–P4 优先级（P1 关键规则：禁止/必须/条件/例外/金额/时间/上限等；P2 直接事实；P3 背景补充；P4 会话历史；P0 系统安全/回答规则）；动态字符预算按固定顺序 P4 → P3 → 重复 P2 裁剪且绝不动 P1（P1 无法容纳时安全兜底）；跨文档规则冲突归为 Conflict Set 一并呈现并写明各自适用条件（不得擅自选择）；Answer Plan 仅含必须覆盖要点与 Source ID（无思维链）注入 prompt（Prompt 版本升至 `rag-system-v3`）。正常回答事件顺序：`meta → status:retrieving → route → status:generating → delta×N → guard → sources → suggestions → usage → done`（`guard` 事件在生成并验证完成后发出，最小可观察信息：`triggered`、`key_rule_count`、`conflict_count`、`budget_trimmed_count`、`budget_fit`、`corrections`；**不暴露 Answer Plan**）；高风险回答先对每个句段做引用证据支持校验（任何被证据支持的句段才进入 `delta`），对 P1/Conflict Set 覆盖不足仅做一次定向修正（`corrections` 记录）；若验证失败：无任何输出时安全兜底，已有输出时以 `error` 终止并保留"回答未完成"状态（不再追加完整兜底冒充替换）。
- 文本型/扫描 PDF（v0.9 / v1.5）：上传扩展名 `.txt/.md/.pdf`；`.pdf` 上传经 `%PDF-` 文件头校验（合法二进制跳过文本嗅探）。pypdf 解析区分安全失败（不暴露底层异常）：加密、损坏或无法读取的 PDF 为 `error_code=PDF_PARSE_FAILED`（`failure_stage=PARSE`）。有原生文本层的页面走快速路径（pypdf 逐页提取，每页 1-based `page_start/page_end`）；无原生文本层页面在 `OCR_ENABLED=true` 时由异步 INDEX Worker 识别并索引（OCR 失败 `failure_stage=OCR`，错误码 `OCR_UNAVAILABLE/OCR_TIMEOUT/OCR_SERVICE_FAILED/OCR_PAGE_CORRUPT/OCR_PAGE_LIMIT/OCR_IMAGE_LIMIT/OCR_LOW_QUALITY`，其中 `OCR_TIMEOUT`/`OCR_SERVICE_FAILED` 可重试），`OCR_ENABLED=false` 时扫描 PDF 走 `PDF_NO_TEXT`（`failure_stage=PARSE`）。均返回可读中文提示。
- 幂等初始化（v0.9）：`python -m app.cli.init --admin-user-id <uuid>` 确保内置知识库 `客服知识库（示例）` 与 `backend/seed/` 三篇示例文档全部 READY。按 `content_hash` 幂等：READY 跳过、PROCESSING 复用等待、FAILED 复用重试；重复执行不新增知识库/文档/任务/向量，只处理与等待本次 seed 文档。

v0.6.0 已落地的补充细节：

- **不新增任何公开 REST/SSE/调试检索端点**，不修改已有 API envelope；内部检索分数不暴露给普通用户或前端。检索是后端内部能力（`app/ai/retrieval/`），v0.7 创建回答事务后再持久化 `retrieval_results`。
- 上传契约不变；文档由混合 INDEX Worker 处理到 `READY`（同时写入命名 Dense 与 `qdrant/bm25` Sparse 表示）。混合重建期间（v0.5 ACTIVE → BUILDING）READY 文档继续由旧版本服务，PROCESSING 文档在混合版本激活前保持 `PROCESSING`，激活时才变 `READY`。
- 删除契约不变；DELETE Worker 对**所有已知项目 Collection**（新旧版本）按 `document_id` 精确清理，新旧版本都能收敛。
- `/health/live` 版本号更新为 `0.6.0`；`/health/ready` 保持独立依赖语义（MySQL/Qdrant `up`、`embedding_config=configured`、Qwen 未配置时 `llm_config=not_configured` 且 503 为预期）。

## 2. 权限与接口总览

| 模块 | 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- | --- |
| 健康 | GET | `/health/live` | 公开 | 进程存活检查 |
| 健康 | GET | `/health/ready` | 公开 | MySQL、Qdrant 与应用就绪检查 |
| 认证 | POST | `/api/v1/auth/register` | 公开 | 邮箱或手机号注册 |
| 认证 | POST | `/api/v1/auth/login` | 公开 | 邮箱或手机号登录 |
| 认证 | GET | `/api/v1/auth/me` | 用户 | 获取当前用户 |
| 会话 | POST | `/api/v1/sessions` | 用户 | 创建独立会话 |
| 会话 | GET | `/api/v1/sessions` | 用户 | 查询自己的历史会话 |
| 会话 | GET | `/api/v1/sessions/{session_id}` | 用户 | 查询会话详情 |
| 消息 | GET | `/api/v1/sessions/{session_id}/messages` | 用户 | 按顺序读取完整消息历史 |
| 问答 | POST | `/api/v1/sessions/{session_id}/answers/stream` | 用户 | RAG 问答与 SSE 流式回答 |
| 反馈 | PUT | `/api/v1/messages/{assistant_message_id}/feedback` | 用户 | 新增或更新反馈 |
| 反馈 | DELETE | `/api/v1/messages/{assistant_message_id}/feedback` | 用户 | 取消反馈 |
| 知识库 | POST | `/api/v1/knowledge-bases` | 管理员 | 创建知识库 |
| 知识库 | GET | `/api/v1/knowledge-bases` | 管理员 | 知识库列表 |
| 知识库 | GET | `/api/v1/knowledge-bases/{knowledge_base_id}` | 管理员 | 知识库详情 |
| 知识库 | PATCH | `/api/v1/knowledge-bases/{knowledge_base_id}` | 管理员 | 修改描述、路由词或状态 |
| 文档 | POST | `/api/v1/knowledge-bases/{knowledge_base_id}/documents` | 管理员 | 上传文档并异步入库 |
| 文档 | GET | `/api/v1/knowledge-bases/{knowledge_base_id}/documents` | 管理员 | 文档列表及状态 |
| 文档 | GET | `/api/v1/documents/{document_id}` | 管理员 | 文档详情与任务摘要 |
| 文档 | POST | `/api/v1/documents/{document_id}/retry` | 管理员 | 重试失败任务 |
| 文档 | DELETE | `/api/v1/documents/{document_id}` | 管理员 | 异步删除文档及向量 |
| 后台 | GET | `/api/v1/admin/sessions` | 管理员 | 全量会话查询 |
| 后台 | GET | `/api/v1/admin/feedback` | 管理员 | 反馈列表与筛选 |
| 后台 | GET | `/api/v1/admin/metrics/overview` | 管理员 | 核心指标概览 |
| 后台 | GET | `/api/v1/admin/metrics/questions/daily` | 管理员 | 日均问答量折线图数据 |

## 3. 健康检查

### 3.1 `GET /health/live`

只表示 API 进程正在运行，不检查外部依赖。

```json
{
  "status": "ok",
  "service": "backend",
  "version": "0.6.0"
}
```

> v0.6.0 起健康检查版本号随发布元数据更新；不改变任何 API 行为。

### 3.2 `GET /health/ready`

检查应用配置、MySQL 和 Qdrant。LLM/Embedding 使用配置存在性和可选轻量探测，不在每次健康检查中产生付费生成请求。

就绪时返回 `200`：

```json
{
  "status": "ready",
  "dependencies": {
    "mysql": "up",
    "qdrant": "up",
    "llm_config": "configured",
    "embedding_config": "configured"
  }
}
```

未就绪时返回 `503`，只暴露依赖名称和状态，不暴露连接字符串。

## 4. 认证接口

### 4.1 注册

`POST /api/v1/auth/register`

邮箱注册：

```json
{
  "email": "alice@example.com",
  "password": "ExamplePass123!"
}
```

手机号注册：

```json
{
  "phone": "+8613812345678",
  "password": "ExamplePass123!"
}
```

`email` 与 `phone` 必须且只能提供一个。密码去除首尾空格前不做隐式修改，长度为 8–72 个字符。邮箱会规范化为小写；手机号规范化后保存。

成功返回 `201`：

```json
{
  "data": {
    "access_token": "<jwt>",
    "token_type": "bearer",
    "expires_in": 86400,
    "user": {
      "id": "2909edab-890b-47ff-a180-bf90c6843fb5",
      "email": "alice@example.com",
      "phone": null,
      "role": "user",
      "status": "active",
      "created_at": "2026-08-28T02:30:15.123Z"
    }
  },
  "request_id": "5ca1ed67-b6f9-45db-84e3-1f32b4125170"
}
```

重复标识返回 `409 ACCOUNT_ALREADY_EXISTS`。

### 4.2 登录

`POST /api/v1/auth/login`

```json
{
  "account": "alice@example.com",
  "password": "ExamplePass123!"
}
```

`account` 可以是邮箱或手机号。成功返回与注册相同的 Token 结构；账号不存在和密码错误统一返回：

```json
{
  "error": {
    "code": "INVALID_CREDENTIALS",
    "message": "账号或密码错误",
    "retryable": false
  },
  "request_id": "5ca1ed67-b6f9-45db-84e3-1f32b4125170"
}
```

统一提示可以避免通过错误信息枚举已注册账号。

### 4.3 当前用户

`GET /api/v1/auth/me`

成功返回 `200`，`data` 为注册响应中的 `user` 对象。

## 5. 会话与历史消息

### 5.1 创建会话

`POST /api/v1/sessions`

```json
{
  "title": null
}
```

`title` 可省略；未提供时第一条问题成功写入后生成标题。

成功返回 `201`：

```json
{
  "data": {
    "id": "015f74bf-3ad5-46d7-9f51-f928029230bd",
    "title": "新对话",
    "status": "active",
    "message_count": 0,
    "last_message_at": null,
    "created_at": "2026-08-28T02:35:00.000Z",
    "updated_at": "2026-08-28T02:35:00.000Z"
  },
  "request_id": "5ca1ed67-b6f9-45db-84e3-1f32b4125170"
}
```

### 5.2 历史会话列表

`GET /api/v1/sessions?page=1&page_size=20&status=active`

按 `last_message_at DESC, id DESC` 排序，只返回当前用户的会话。

```json
{
  "data": {
    "items": [
      {
        "id": "015f74bf-3ad5-46d7-9f51-f928029230bd",
        "title": "退换货时间咨询",
        "status": "active",
        "message_count": 4,
        "last_message_preview": "商品签收后多久可以退货？",
        "last_message_at": "2026-08-28T02:40:01.000Z",
        "created_at": "2026-08-28T02:35:00.000Z"
      }
    ]
  },
  "meta": {
    "page": 1,
    "page_size": 20,
    "total": 1,
    "total_pages": 1
  },
  "request_id": "5ca1ed67-b6f9-45db-84e3-1f32b4125170"
}
```

### 5.3 会话详情

`GET /api/v1/sessions/{session_id}`

返回会话元数据和消息总数，不内嵌无限量消息。访问其他用户的会话统一返回 `404 SESSION_NOT_FOUND`，不泄露资源是否存在。

### 5.4 会话消息

`GET /api/v1/sessions/{session_id}/messages?after_sequence_no=0&limit=50`

按 `sequence_no ASC` 返回。客户端使用 `next_after_sequence_no` 继续加载，直到 `has_more=false`，从而得到完整对话记录。

```json
{
  "data": {
    "items": [
      {
        "id": "a3d8da36-bbd4-44df-99c9-28b48a6ab3ef",
        "sequence_no": 1,
        "role": "user",
        "content": "商品签收后多久可以退货？",
        "status": "completed",
        "intent": {
          "code": "after_sales",
          "label": "售后问题"
        },
        "created_at": "2026-08-28T02:39:55.000Z"
      },
      {
        "id": "5850216a-f391-4887-86f2-9c00e723bf24",
        "sequence_no": 2,
        "role": "assistant",
        "content": "符合条件的商品可在签收后 7 天内申请退货。[S1]",
        "status": "completed",
        "finish_reason": "normal",
        "citations": [
          {
            "source_no": 1,
            "citation_key": "S1",
            "document_name": "退换货政策.txt",
            "snippet": "商品签收之日起 7 天内可申请无理由退货……",
            "heading": null,
            "page_start": null,
            "page_end": null
          }
        ],
        "suggestions": [
          "哪些商品不支持七天无理由退货？",
          "退货运费由谁承担？"
        ],
        "feedback": null,
        "created_at": "2026-08-28T02:40:01.000Z"
      }
    ],
    "has_more": false,
    "next_after_sequence_no": 2
  },
  "request_id": "5ca1ed67-b6f9-45db-84e3-1f32b4125170"
}
```

## 6. 回答反馈

### 6.1 新增或更新反馈

`PUT /api/v1/messages/{assistant_message_id}/feedback`

```json
{
  "rating": "dislike",
  "comment": "没有说明运费由谁承担"
}
```

`rating` 为 `like` 或 `dislike`，`comment` 可空且最多 1000 字。仅允许对自己会话中的 AI 消息反馈。

成功创建返回 `201`，更新返回 `200`：

```json
{
  "data": {
    "id": "ce25b76a-b4b4-46d1-9166-c09522747cf6",
    "message_id": "5850216a-f391-4887-86f2-9c00e723bf24",
    "rating": "dislike",
    "comment": "没有说明运费由谁承担",
    "created_at": "2026-08-28T02:42:00.000Z",
    "updated_at": "2026-08-28T02:42:00.000Z"
  },
  "request_id": "5ca1ed67-b6f9-45db-84e3-1f32b4125170"
}
```

目标不是 AI 消息或消息尚未进入可反馈终态时返回 `409 MESSAGE_NOT_FEEDBACKABLE`。

### 6.2 取消反馈

`DELETE /api/v1/messages/{assistant_message_id}/feedback`

成功或原本不存在都返回 `204 No Content`，保证删除幂等。

## 7. 知识库接口

### 7.1 创建知识库

`POST /api/v1/knowledge-bases`

```json
{
  "name": "售后政策库",
  "description": "退换货、维修、物流异常和退款规则",
  "routing_keywords": ["退货", "换货", "维修", "退款"]
}
```

成功返回 `201`。名称重复返回 `409 KNOWLEDGE_BASE_ALREADY_EXISTS`。

### 7.2 知识库列表

`GET /api/v1/knowledge-bases?page=1&page_size=20&status=active`

列表项包含 `id`、`name`、`description`、`status`、文档总数、就绪文档数和时间字段。

### 7.3 知识库详情

`GET /api/v1/knowledge-bases/{knowledge_base_id}`

返回知识库元数据及文档状态统计，不返回向量或内部路由分数。

### 7.4 修改知识库

`PATCH /api/v1/knowledge-bases/{knowledge_base_id}`

允许修改 `name`、`description`、`routing_keywords` 和 `status`。归档知识库不会删除文档，但不再参与新问题的自动路由。

## 8. 知识库文档接口

### 8.1 上传文档

`POST /api/v1/knowledge-bases/{knowledge_base_id}/documents`

```http
Content-Type: multipart/form-data
Authorization: Bearer <access_token>

file=@退换货政策.txt
```

要求：

- `.txt`、`.md` 必须支持；文本型 `.pdf` 在核心候选版支持；扫描 PDF 在 OCR 版本支持。
- 默认最大 20 MiB，由 `MAX_UPLOAD_SIZE_MB` 配置。
- 同时校验扩展名、MIME 和文件内容特征，不能只信任浏览器文件名。
- 文件名只用于展示；存储路径使用系统生成的 `storage_key`。
- 同一知识库内相同内容哈希的活动文档返回冲突，不重复向量化。

成功接收返回 `202`：

```json
{
  "data": {
    "document": {
      "id": "a302f7d2-b7bc-4353-8ba4-58294c6bcbdb",
      "knowledge_base_id": "69366555-009d-4cc9-86cf-7e03e4ba74a2",
      "name": "退换货政策.txt",
      "file_type": "txt",
      "file_size": 4620,
      "status": "processing",
      "failure_stage": null,
      "error": null,
      "created_at": "2026-08-28T03:00:00.000Z"
    },
    "job": {
      "id": "32fedf2f-edf6-43f3-89bc-a9d3a8ffec85",
      "operation": "index",
      "status": "pending"
    }
  },
  "request_id": "5ca1ed67-b6f9-45db-84e3-1f32b4125170"
}
```

常见错误：`413 FILE_TOO_LARGE`、`415 UNSUPPORTED_FILE_TYPE`、`409 DUPLICATE_DOCUMENT`。

### 8.2 文档列表

`GET /api/v1/knowledge-bases/{knowledge_base_id}/documents?page=1&page_size=20&status=ready`

状态可筛选：`processing`、`ready`、`failed`、`deleting`、`delete_failed`；已删除文档默认不返回。

```json
{
  "data": {
    "items": [
      {
        "id": "a302f7d2-b7bc-4353-8ba4-58294c6bcbdb",
        "name": "退换货政策.txt",
        "file_type": "txt",
        "file_size": 4620,
        "status": "ready",
        "chunk_count": 12,
        "uploaded_at": "2026-08-28T03:00:00.000Z",
        "indexed_at": "2026-08-28T03:00:06.000Z"
      }
    ]
  },
  "meta": {
    "page": 1,
    "page_size": 20,
    "total": 1,
    "total_pages": 1
  },
  "request_id": "5ca1ed67-b6f9-45db-84e3-1f32b4125170"
}
```

### 8.3 文档详情

`GET /api/v1/documents/{document_id}`

返回文档元数据、状态、错误摘要、当前索引版本和最近任务信息，不返回完整 Chunk 正文或本地绝对路径。

### 8.4 重试失败任务

`POST /api/v1/documents/{document_id}/retry`

仅 `failed` 或 `delete_failed` 状态可调用。成功创建新任务返回 `202`；其他状态返回 `409 DOCUMENT_NOT_RETRYABLE`。

### 8.5 删除文档

`DELETE /api/v1/documents/{document_id}`

接口把文档置为 `deleting` 并创建幂等删除任务，返回 `202`：

```json
{
  "data": {
    "document_id": "a302f7d2-b7bc-4353-8ba4-58294c6bcbdb",
    "status": "deleting",
    "job_id": "1a6a35ce-5887-48a3-ad23-35c8feb79052"
  },
  "request_id": "5ca1ed67-b6f9-45db-84e3-1f32b4125170"
}
```

重复删除处于 `deleting` 的文档返回同一个活动任务；已删除文档返回 `204`。删除任务成功后，MySQL Chunk、Qdrant Point 和原文件均被清理，引用快照保留。

## 9. RAG 流式问答接口

### 9.1 请求

`POST /api/v1/sessions/{session_id}/answers/stream`

```http
POST /api/v1/sessions/015f74bf-3ad5-46d7-9f51-f928029230bd/answers/stream HTTP/1.1
Authorization: Bearer <access_token>
Content-Type: application/json
Accept: text/event-stream
Idempotency-Key: 151d4e21-ef48-4b25-a0e2-4814654d0768
X-Request-ID: 5ca1ed67-b6f9-45db-84e3-1f32b4125170

{
  "question": "如果商品已经拆封，还能在七天内退货吗？"
}
```

规则：

- `question` 去除首尾空白后不能为空，最多 500 个 Unicode 字符；换行计入长度。
- `Idempotency-Key` 必填，必须为 UUID。前端每次用户主动提问生成一个新值。
- 客户端不得上传历史消息、Prompt、模型名称或知识库 ID；多轮历史和多知识库路由由后端决定。
- 服务端在建立 SSE 前完成认证、会话归属、输入、幂等键、会话忙状态和每日配额检查。
- 每个会话同一时间只允许一个活跃问答，避免上下文顺序不确定。

建立流之前可能直接返回普通 JSON 错误：

| HTTP | 错误码 | 含义 |
| --- | --- | --- |
| 400 | `INVALID_IDEMPOTENCY_KEY` | 幂等键缺失或格式错误 |
| 401 | `UNAUTHORIZED` | Token 无效或过期 |
| 404 | `SESSION_NOT_FOUND` | 会话不存在或不属于当前用户 |
| 409 | `SESSION_BUSY` | 会话已有活跃回答 |
| 409 | `IDEMPOTENCY_KEY_REUSED` | 相同键对应了不同请求内容 |
| 409 | `REQUEST_IN_PROGRESS` | 同一请求仍在执行，响应携带运行 ID |
| 422 | `VALIDATION_ERROR` / `QUESTION_TOO_LONG` | 输入错误 |
| 429 | `DAILY_QUOTA_EXCEEDED` | 当日配额已用完 |

### 9.2 幂等行为

服务端保存 `session_id + question` 的规范化请求哈希：

- 首次幂等键：创建消息、扣减一次配额并启动 RAG。
- 相同键、相同请求且已完成：返回 `200 SSE`，从已持久化消息重放，`meta.replayed=true`，不重复扣配额或调用模型。
- 相同键、相同请求仍在运行：返回 `409 REQUEST_IN_PROGRESS`，前端通过历史接口刷新状态，不创建第二次生成。
- 相同键但请求内容不同：返回 `409 IDEMPOTENCY_KEY_REUSED`。
- 原请求已失败或取消：返回 `409 IDEMPOTENT_REQUEST_TERMINAL`；用户确认重试时生成新键，按一次新提问计数。

重放会明确标记，不冒充新的模型实时生成。

### 9.3 SSE 响应头

成功建立流返回 `200`：

```http
Content-Type: text/event-stream; charset=utf-8
Cache-Control: no-cache, no-transform
Connection: keep-alive
X-Accel-Buffering: no
X-Request-ID: 5ca1ed67-b6f9-45db-84e3-1f32b4125170
```

前端必须使用 `fetch` + `ReadableStream` 读取，因为原生 `EventSource` 不方便发送 POST 请求体和 Authorization Header。

后端持续消费模型的真实增量内容，在句子边界完成必要的引用/证据校验后立即发送，不等待完整答案，也不使用定时器伪造逐字输出。一个 `delta` 可以包含一个或多个字符，前端按收到顺序追加。

### 9.4 SSE 帧格式

每个事件由 `event`、`id`、`data` 和空行组成：

```text
event: delta
id: 91c20696-8a65-4bc0-92f9-f63baf3b3813:6
data: {"answer_run_id":"91c20696-8a65-4bc0-92f9-f63baf3b3813","text":"符合条件的商品"}

```

- `data` 始终是单行 JSON；正文换行通过 JSON 转义。
- `id` 为 `<answer_run_id>:<event_sequence>`，序号严格递增。
- 服务端约每 15 秒发送 `: ping` 注释保持连接，客户端忽略。
- 当前版本不支持通过 `Last-Event-ID` 恢复中断流；中断后查询会话历史。若用户主动重试，应使用新幂等键。
- 一条流必须以 `done` 或 `error` 其中一个终止，二者不会同时出现。

### 9.5 事件类型

| 事件 | 次数 | 含义 |
| --- | --- | --- |
| `meta` | 恰好 1 次，首个事件 | 建立消息、运行 ID、配额和是否重放 |
| `status` | 0–多次 | `classifying`、`routing`、`retrieving`、`generating`、`verifying`、`suggesting` |
| `intent` | 0–1 次 | 意图识别结果（`{intent}`），失败时为 `unknown`；功能未启用时不发送 |
| `route` | 0–1 次 | 自动路由结果：`{strategy, knowledge_bases:[{id,name}]}`；命中知识库时（单库或多库）在 `status:generating` 前发送 |
| `delta` | 1–多次 | 可见回答的增量文本，包括兜底文本 |
| `sources` | 恰好 1 次 | 回答实际引用的来源；兜底时为空数组 |
| `suggestions` | 恰好 1 次 | 2–3 个追问；未启用或失败时为空并附状态 |
| `usage` | 恰好 1 次 | 模型 Token、延迟和当日剩余配额 |
| `warning` | 0–多次 | 不影响主回答成功的辅助功能异常 |
| `done` | 成功终止时 1 次 | 回答最终状态与完成原因 |
| `error` | 失败终止时 1 次 | 建流后的终止错误 |

### 9.6 完整正常事件示例

```text
event: meta
id: 91c20696-8a65-4bc0-92f9-f63baf3b3813:1
data: {"request_id":"5ca1ed67-b6f9-45db-84e3-1f32b4125170","answer_run_id":"91c20696-8a65-4bc0-92f9-f63baf3b3813","session_id":"015f74bf-3ad5-46d7-9f51-f928029230bd","user_message_id":"a3d8da36-bbd4-44df-99c9-28b48a6ab3ef","assistant_message_id":"5850216a-f391-4887-86f2-9c00e723bf24","replayed":false,"quota":{"limit":100,"used":12,"remaining":88,"reset_at":"2026-08-29T00:00:00+08:00"}}

event: status
id: 91c20696-8a65-4bc0-92f9-f63baf3b3813:2
data: {"phase":"classifying","message":"正在识别问题类型"}

event: intent
id: 91c20696-8a65-4bc0-92f9-f63baf3b3813:3
data: {"intent":"after_sales"}

event: route
id: 91c20696-8a65-4bc0-92f9-f63baf3b3813:4
data: {"strategy":"auto","knowledge_bases":[{"id":"69366555-009d-4cc9-86cf-7e03e4ba74a2","name":"售后政策库"}]}

event: status
id: 91c20696-8a65-4bc0-92f9-f63baf3b3813:5
data: {"phase":"generating","message":"正在根据知识库生成回答"}

event: delta
id: 91c20696-8a65-4bc0-92f9-f63baf3b3813:6
data: {"text":"商品拆封后是否可以退货，"}

event: delta
id: 91c20696-8a65-4bc0-92f9-f63baf3b3813:7
data: {"text":"需要根据商品类型和完好程度判断。[S1]"}

event: sources
id: 91c20696-8a65-4bc0-92f9-f63baf3b3813:8
data: {"items":[{"source_no":1,"citation_key":"S1","document_id":"a302f7d2-b7bc-4353-8ba4-58294c6bcbdb","document_name":"退换货政策.txt","snippet":"商品应保持完好，部分密封商品拆封后不适用无理由退货……","heading":null,"page_start":null,"page_end":null}]}

event: suggestions
id: 91c20696-8a65-4bc0-92f9-f63baf3b3813:9
data: {"status":"ready","items":["哪些商品拆封后不能退？","退货时需要提供哪些材料？"]}

event: usage
id: 91c20696-8a65-4bc0-92f9-f63baf3b3813:10
data: {"input_tokens":834,"output_tokens":62,"first_token_latency_ms":780,"total_latency_ms":2510,"quota_remaining":88}

event: done
id: 91c20696-8a65-4bc0-92f9-f63baf3b3813:11
data: {"status":"completed","finish_reason":"normal","assistant_message_id":"5850216a-f391-4887-86f2-9c00e723bf24","warnings":[]}

```

### 9.7 空检索事件

空检索不是系统错误。后端不调用 Qwen，仍以 SSE 返回固定兜底内容：

```text
event: delta
id: 91c20696-8a65-4bc0-92f9-f63baf3b3813:4
data: {"text":"抱歉，我在当前知识库中没有找到足够可靠的信息，暂时无法回答这个问题。你可以换一种问法，或联系人工客服获取帮助。"}

event: sources
id: 91c20696-8a65-4bc0-92f9-f63baf3b3813:5
data: {"items":[]}

event: suggestions
id: 91c20696-8a65-4bc0-92f9-f63baf3b3813:6
data: {"status":"skipped","items":[]}

event: usage
id: 91c20696-8a65-4bc0-92f9-f63baf3b3813:7
data: {"input_tokens":0,"output_tokens":0,"first_token_latency_ms":null,"total_latency_ms":180,"quota_remaining":88}

event: done
id: 91c20696-8a65-4bc0-92f9-f63baf3b3813:8
data: {"status":"fallback","finish_reason":"no_evidence","assistant_message_id":"5850216a-f391-4887-86f2-9c00e723bf24","warnings":[]}

```

### 9.8 建流后的错误

HTTP 头已经发送后不能再把状态码改成 5xx，因此通过终止 `error` 事件报告：

```text
event: error
id: 91c20696-8a65-4bc0-92f9-f63baf3b3813:8
data: {"request_id":"5ca1ed67-b6f9-45db-84e3-1f32b4125170","answer_run_id":"91c20696-8a65-4bc0-92f9-f63baf3b3813","phase":"generating","partial_answer_saved":true,"error":{"code":"LLM_TIMEOUT","message":"模型响应超时，请稍后重试","retryable":true}}

```

发送后立即关闭连接，不再发送 `done`。如果已经产生部分文本，数据库把消息标记为 `failed` 或 `cancelled` 并保留部分内容，前端必须显示“回答未完成”，不能当作正常答案。

追问建议失败属于非终止异常：先发送 `warning`，再发送空的 `suggestions`、`usage` 和 `done`，主回答保持成功。

### 9.9 正常问答时序

```mermaid
sequenceDiagram
    title RAG streaming happy path
    participant User
    participant VueClient
    participant FastAPI
    participant MySQL
    participant Qdrant
    participant Qwen

    User->>VueClient: Submit question
    VueClient->>FastAPI: POST answers stream
    FastAPI->>MySQL: Reserve quota and create run
    MySQL-->>FastAPI: Accepted IDs
    FastAPI-->>VueClient: SSE meta
    FastAPI->>Qdrant: Dense and BM25 search
    Qdrant-->>FastAPI: Candidate chunks
    FastAPI->>Qwen: Prompt with evidence
    Qwen-->>FastAPI: Token deltas
    FastAPI-->>VueClient: SSE delta events
    FastAPI->>MySQL: Save answer and citations
    MySQL-->>FastAPI: Commit success
    FastAPI-->>VueClient: Sources and done
    VueClient-->>User: Render answer and sources
```

### 9.10 空检索时序

```mermaid
sequenceDiagram
    title RAG no evidence fallback
    participant User
    participant VueClient
    participant FastAPI
    participant MySQL
    participant Qdrant

    User->>VueClient: Submit question
    VueClient->>FastAPI: POST answers stream
    FastAPI->>MySQL: Reserve quota and create run
    MySQL-->>FastAPI: Accepted IDs
    FastAPI->>Qdrant: Dense and BM25 search
    Qdrant-->>FastAPI: No valid evidence
    FastAPI->>MySQL: Save fallback answer
    MySQL-->>FastAPI: Commit success
    FastAPI-->>VueClient: Fallback delta and done
    VueClient-->>User: Render safe fallback
```

此路径没有 Qwen 调用，这是“检索为空不编造”的可验证证据。

## 10. 管理后台接口

### 10.1 全量会话

`GET /api/v1/admin/sessions?page=1&page_size=20&date_from=2026-08-01&date_to=2026-08-31&intent=complaint&has_dislike=true`

返回脱敏用户标识、会话摘要、消息数、意图、反馈状态和时间。管理员查看具体会话时复用会话详情/消息 Schema，但走管理员权限分支并记录审计日志。

### 10.2 反馈列表

`GET /api/v1/admin/feedback?page=1&page_size=20&rating=dislike&date_from=2026-08-01&date_to=2026-08-31`

返回反馈、关联问题/回答摘要、引用和脱敏用户信息。

### 10.3 指标概览

`GET /api/v1/admin/metrics/overview?date_from=2026-08-01&date_to=2026-08-31`

```json
{
  "data": {
    "accepted_questions": 1260,
    "completed_answers": 1180,
    "fallback_answers": 52,
    "failed_answers": 28,
    "fallback_rate": 0.0413,
    "positive_feedback": 186,
    "negative_feedback": 24,
    "average_first_token_latency_ms": 890
  },
  "request_id": "5ca1ed67-b6f9-45db-84e3-1f32b4125170"
}
```

### 10.4 每日问答量

`GET /api/v1/admin/metrics/questions/daily?date_from=2026-08-01&date_to=2026-08-31`

```json
{
  "data": {
    "timezone": "Asia/Shanghai",
    "items": [
      {
        "date": "2026-08-27",
        "accepted_questions": 42,
        "completed_answers": 39,
        "fallback_answers": 2,
        "failed_answers": 1
      },
      {
        "date": "2026-08-28",
        "accepted_questions": 51,
        "completed_answers": 47,
        "fallback_answers": 3,
        "failed_answers": 1
      }
    ]
  },
  "request_id": "5ca1ed67-b6f9-45db-84e3-1f32b4125170"
}
```

日期范围默认最近 30 天，最长 366 天。

### 10.5 权限、脱敏与口径说明（已实现）

- 权限：本组接口仅允许 `role == ADMIN` 且 `status == ACTIVE` 的用户访问（`get_current_admin`）。普通且活跃的用户在**查询数据前**即返回 `403 FORBIDDEN`；对不存在的会话等 UUID 同样返回 403，而非 404/409，避免通过差异响应探测管理数据。未登录/Token 失效返回 401。
- 脱敏：用户标识一律脱敏返回（邮箱 `a***@domain`、手机 `138****34`）；接口/日志/前端不暴露密码、Token、Prompt、连接串或完整敏感标识。
- 统计口径：均以 `answer_runs.started_at` 的 Asia/Shanghai（固定 UTC+8）日期为“提问日”；`accepted_questions/completed_answers/fallback_answers/failed_answers` 按 answer-run 状态统计；`fallback_rate = fallback / accepted`（accepted 为 0 时为 0）；`positive/negative_feedback` 按 `message_feedback.rating`（1/-1）计数；`average_first_token_latency_ms` 取范围内非空首 Token 延迟的均值（completed 运行才有）。overview/daily 直接聚合现有 `answer_runs`/`message_feedback` 事实表，未新增统计汇总表；日期范围默认最近 30 天、最长 366 天，无数据日期补 0。
- 会话详情与消息：`GET /api/v1/admin/sessions/{session_id}` 返回脱敏会话详情，`GET /api/v1/admin/sessions/{session_id}/messages?after_sequence_no=&limit=` 返回该会话完整消息记录（含引用/建议/反馈），两者均走管理员权限分支并写入审计日志（未新增审计表）。
- 分页：会话/反馈列表使用 `page` / `page_size`（默认 20，最大 100）+ `meta.total / meta.total_pages`，并支持日期、意图、含踩、评分等筛选；采用聚合查询避免明显 N+1。

## 11. HTTP 状态码与错误码

| HTTP | 错误码 | 可重试 | 说明 |
| --- | --- | --- | --- |
| 400 | `BAD_REQUEST` | 否 | JSON 或请求语义错误 |
| 400 | `INVALID_IDEMPOTENCY_KEY` | 否 | 幂等键缺失或格式错误 |
| 401 | `UNAUTHORIZED` | 否 | Token 缺失、过期或无效 |
| 401 | `INVALID_CREDENTIALS` | 否 | 登录失败 |
| 403 | `FORBIDDEN` | 否 | 角色权限不足 |
| 404 | `RESOURCE_NOT_FOUND` | 否 | 资源不存在或不可见 |
| 409 | `ACCOUNT_ALREADY_EXISTS` | 否 | 邮箱或手机号已存在 |
| 409 | `SESSION_BUSY` | 是 | 会话已有回答运行中 |
| 409 | `IDEMPOTENCY_KEY_REUSED` | 否 | 同一键对应不同请求 |
| 409 | `REQUEST_IN_PROGRESS` | 是 | 相同请求仍在运行 |
| 409 | `DUPLICATE_DOCUMENT` | 否 | 知识库已有相同内容 |
| 409 | `INVALID_RESOURCE_STATE` | 视情况 | 状态不允许当前操作 |
| 413 | `FILE_TOO_LARGE` | 否 | 文件超过配置限制 |
| 415 | `UNSUPPORTED_FILE_TYPE` | 否 | 文件类型不支持 |
| 422 | `VALIDATION_ERROR` | 否 | 字段校验失败 |
| 422 | `QUESTION_TOO_LONG` | 否 | 问题超过 500 字 |
| 429 | `DAILY_QUOTA_EXCEEDED` | 是 | 当日问题数达到上限 |
| 429 | `UPSTREAM_RATE_LIMITED` | 是 | 模型或 Embedding 被限流 |
| 502 | `UPSTREAM_BAD_RESPONSE` | 是 | 上游响应不合法 |
| 503 | `DEPENDENCY_UNAVAILABLE` | 是 | MySQL、Qdrant 或外部 AI 服务不可用 |
| 504 | `UPSTREAM_TIMEOUT` | 是 | 模型或 Embedding 超时 |
| 500 | `INTERNAL_ERROR` | 是 | 未预期内部错误 |

`429 DAILY_QUOTA_EXCEEDED` 额外返回：

```json
{
  "error": {
    "code": "DAILY_QUOTA_EXCEEDED",
    "message": "今天的提问次数已用完，请明天再试",
    "details": {
      "limit": 100,
      "used": 100,
      "reset_at": "2026-08-29T00:00:00+08:00"
    },
    "retryable": true
  },
  "request_id": "5ca1ed67-b6f9-45db-84e3-1f32b4125170"
}
```

同时设置 `Retry-After`、`X-RateLimit-Limit`、`X-RateLimit-Remaining` 和 `X-RateLimit-Reset` 响应头。

## 12. 客户端实现约束

- REST 请求统一由项目现有 typed REST 客户端（原生 Fetch 封装，`frontend/src/api/client.ts`）处理 Token、请求 ID 和普通错误。此处“统一 typed REST 客户端”是对 D0 早期“REST 必须由 Axios”表述的纠正：v0.1/v0.2 已验收实现均为该 typed Fetch 客户端，本版沿用，不引入 Axios。
- POST SSE 使用独立的 Fetch 流解析器，不使用统一 REST 客户端等待完整响应。
- SSE 解析器必须正确处理一个网络块包含多个事件、一个事件跨多个网络块和 UTF-8 汉字被拆包的情况，使用流式 `TextDecoder`。
- 只有 `done` 才把回答标记为完成；`error` 或网络断开必须标记未完成。
- 收到未知 SSE 事件时忽略并记录调试日志，保证协议可向后扩展。
- 页面切换时使用 `AbortController` 关闭当前连接；后端检测断开并停止不必要的上游生成。
- 前端展示引用时只使用 `sources` 或历史消息中的 `citations`，不根据正文自行猜测来源。
- Token 只保存在受控客户端状态中；本笔试可采用受风险说明约束的持久化方案，不把 Token 打印到控制台。

## 13. API 契约测试

后端至少提供以下自动测试：

1. 注册两种标识、重复账号、错误密码和禁用账号。
2. 用户不能读取其他用户会话或提交反馈。
3. 会话消息游标顺序稳定。
4. 文档上传格式、大小、重复内容、状态查询、重试和删除幂等。
5. 500 字边界：500 成功、501 失败，前后端口径一致。
6. 每日配额在并发请求下不超过配置值，跨上海零点使用新计数。
7. SSE 正常事件顺序、空检索、模型超时、限流、客户端断开和辅助建议失败。
8. SSE 每帧为合法 UTF-8 和 JSON，最后只出现一个终止事件。
9. 相同幂等键不会重复扣配额或重复创建消息，不同请求不能复用同一键。
10. 所有 FastAPI 校验错误遵守统一错误结构。

## 14. 兼容性规则

- v1 内可以新增可选响应字段和新 SSE 事件；前端必须忽略未知字段/事件。
- 不删除字段、不改变字段类型、不改变既有枚举语义。
- 破坏性变化进入 `/api/v2`。
- SSE 事件的必需顺序和终止规则属于公开契约，后端重构不得改变。
