# Reasonix Implementation Instruction — v0.4.0

> 版本：`v0.4.0`
>
> 主题：知识库元数据与异步任务闭环
>
> 项目根目录：`D:\wendang\ChatGPT\ai-customer-service`
>
> 基线：`main` 的 `v0.3.0` annotated tag，commit `e33a09d053caee5f465caefab2a13a56c41dbb3e`
>
> 本指令已经过 Codex 架构决策，可直接实施。

## 0. 执行方式：继续不使用 Superpowers

本版继续验证“完整规格直接驱动开发”。不要启动或调用 Superpowers 的 brainstorming、planning、executing-plans、subagent、verification 等工作流，不要创建 `docs/superpowers/` 下的计划或设计文件，也不要重新进行分段设计确认。

请自行维护简短内部任务清单，直接完成实现、迁移、自动测试、真实联调、自我代码审查、修复和最终报告。不使用 Superpowers 不降低测试、联调和证据标准。只有第 15 节定义的真正阻塞事项才暂停提问。

开始前先只读确认：

```text
git status --short
git log -2 --oneline --decorate
git tag --list v0.4.0
git check-ignore -v reasonix.toml
```

预期：`HEAD` 为 `e33a09d`；工作区只包含 Codex 新增本指令和更新路线图所产生的两项变化；`v0.4.0` 标签不存在；本地 `reasonix.toml` 继续被精确忽略。若有其他用户修改，保留并按第 15 节报告，禁止覆盖或清理。

## 1. 本版目标与成功定义

在现有认证、会话与反馈基础上，完成多知识库、文件存储和 MySQL 持久任务的工程骨架：

1. 管理员可以创建、分页查看、查看详情和修改多个知识库。
2. 管理员可以安全上传 `.txt/.md`，服务端流式限流、检测内容、计算 SHA-256、使用系统存储键并立即返回文档与任务 ID。
3. 管理员可以查询文档列表、详情和最近任务，重试失败任务，幂等发起删除。
4. MySQL 持久 Worker 支持租约、并发安全领取、重试退避、过期恢复、成功/失败/取消状态迁移。
5. 本版真实处理 DELETE：安全删除原始文件并把文档置为 DELETED；重复执行仍安全。
6. INDEX 处理器使用可注入接口，为 v0.5 接入解析/Embedding/Qdrant 做准备，不在生产环境伪造索引成功。
7. 前端管理员可以完成知识库、上传、状态、重试和删除交互；普通用户不可访问。
8. 全新安装可通过受控本地命令把一个既有用户设为 ADMIN，不提供公开提权 API，不提供默认密码。

退出条件：上传立即返回任务标识；非法格式、超限、二进制伪装和活动重复内容有确定错误；任务租约/退避/恢复有测试；状态机可由处理器替身验证 PROCESSING→READY/FAILED；真实 DELETE 清理文件；跨角色和敏感路径无泄漏。

## 2. 关键语义：v0.4 不伪造真实索引

本版没有 Embedding 模型、Chunk 表、Qdrant 写入和真实 INDEX handler。必须遵守：

1. 上传创建 `documents(PROCESSING)` 和一个 `document_jobs(INDEX, PENDING)`。
2. 因尚无可复现的活动 `index_version`，上传产生的 INDEX job 的 `target_index_version_id` 暂为 `NULL`，称为“未绑定索引任务”。
3. 生产 Worker CLI **不得领取** target 为空或没有已注册 handler 的 INDEX job；这些任务保持 PENDING，等待 v0.5 创建真实 index version 后绑定并处理。
4. 不得把“文件存在、哈希正确”冒充为向量索引成功，不得在生产运行中把未真实索引的文档标记为 READY。
5. Worker 核心通过注入 `DocumentJobHandler`/测试替身验证成功、可重试失败和永久失败。真实 MySQL 联调可以创建临时测试 index version 并注入系统临时脚本中的受控 handler，验证状态机后必须删除全部测试数据；这不代表 Qdrant 已写入。
6. DELETE handler 本版是真实实现，只操作受控本地文件与 MySQL，不访问 Qdrant。v0.5 加入 Chunk/Qdrant 后再扩展同一幂等删除流程。
7. 运行指南和 UI 必须如实说明：v0.4 正常上传会停留在“处理中/等待索引”，直到 v0.5 的真实索引 Worker 可用。不得显示虚假进度或虚假“就绪”。
8. 测试 INDEX handler 只能定义在 tests 或系统临时联调脚本中；不得在 `app/` 生产包加入 fake/no-op handler，也不得提供环境变量把假 handler 开到生产 Worker。

## 3. 严格版本边界

### 3.1 必须实现

- `knowledge_bases`、`index_versions`、`documents`、`document_jobs` 四表与第三个 Alembic migration。
- 多知识库管理 REST API。
- TXT/MD multipart 流式上传、内容哈希、安全文件名、临时文件与原子移动。
- 活动文档内容哈希逻辑唯一，成功删除后允许重新上传相同内容。
- 文档列表、详情、失败重试、幂等删除 API。
- MySQL Worker queue、租约领取、过期恢复、退避、handler 接口和真实 DELETE handler。
- 基于精确 UUID 的本地用户角色管理 CLI。
- Vue 管理员知识库页面和文档状态交互。
- 配置、文档、自动测试、真实 MySQL/API/文件联调、安全扫描与自审。

### 3.2 明确不做

- 不接 OpenAI Embedding、Qwen 或其他外部模型 API。
- 不创建 Qdrant Collection，不 upsert/delete Qdrant Point，不修改容器或 VM。
- 不实现文档解析、清洗、切块、`document_chunks`、Dense/BM25、RRF、RAG 或 SSE。
- 不支持 PDF；`.pdf` 在本版明确返回 `415 UNSUPPORTED_FILE_TYPE`。
- 不实现 OCR、示例文档自动初始化、`seed.sql` 或默认管理员密码。
- 不实现知识库删除、知识库级用户权限、路由评分或普通用户知识库浏览。
- 不引入 Redis、Celery、RQ、Dramatiq、消息队列或调度框架。
- 不增加调试/测试 REST API，不提交临时 handler、测试文件或联调账号。
- 不开始 v0.5.0 功能。

## 4. 权限与管理员初始化

### 4.1 API 权限

- 本版所有 `/api/v1/knowledge-bases**` 和 `/api/v1/documents**` 接口均要求当前数据库用户为 `ADMIN + ACTIVE`。
- 复用 v0.2 的 JWT 与每请求查库；不得信任 Token 中陈旧 role。
- 普通 USER 统一返回 `403 FORBIDDEN`，并且角色检查发生在具体资源查询之前，不能用 404/409 差异探测管理员资源。
- 管理员访问不存在资源返回本版定义的 404。

### 4.2 本地角色管理命令

提供受控命令，例如：

```text
cd backend
python -m app.cli.users set-role --user-id <uuid> --role admin
python -m app.cli.users set-role --user-id <uuid> --role user
```

要求：

1. 只接受严格 UUID 和 `admin/user`，内部保存 `ADMIN/USER`。
2. 目标必须是已存在用户；不存在以非零退出，不创建用户。
3. 更新 role/updated_at，重复设置同一角色幂等成功。
4. 输出只能包含用户 UUID、旧/新角色和结果，不输出邮箱、手机号、Token、Hash 或连接信息。
5. 命令使用现有 Settings/异步 SQLAlchemy，正常关闭引擎；不得执行任意 SQL 参数或批量提权。
6. 不创建默认管理员、不读取密码、不新增提权 HTTP API。
7. README/运行指南说明：先正常注册，再从 `/auth/me` 获取自己的 UUID，在受信任的本机终端执行精确命令。
8. CLI 使用 Python 标准库 argparse 或等价现有能力，不为此新增 Typer/Click 等依赖。

## 5. 知识库 REST API

所有 JSON body 使用 `extra="forbid"`，统一 envelope、错误处理、Request ID 与现有认证规则不变。

### 5.1 创建知识库

```http
POST /api/v1/knowledge-bases
```

```json
{
  "name": "售后政策库",
  "description": "退换货、维修、物流异常和退款规则",
  "routing_keywords": ["退货", "换货", "维修", "退款"]
}
```

规则：

- `name` 必填，trim 后 1–150 个 Unicode 字符，保留合法大小写；数据库唯一比较沿用项目 MySQL collation，因此大小写不同但等价名称也冲突。
- `description` 必填，trim 后 1–5000 个 Unicode 字符。
- `routing_keywords` 可省略，默认 `[]`；最多 50 项，每项 trim 后 1–80 字符；按 Unicode casefold 去重并保留第一次出现的原文与顺序。
- 创建者为当前管理员，初始状态固定 ACTIVE。
- 命名唯一约束冲突返回 `409 KNOWLEDGE_BASE_ALREADY_EXISTS`；只映射指定约束。

成功 `201`，data：

```json
{
  "id": "69366555-009d-4cc9-86cf-7e03e4ba74a2",
  "name": "售后政策库",
  "description": "退换货、维修、物流异常和退款规则",
  "routing_keywords": ["退货", "换货", "维修", "退款"],
  "status": "active",
  "document_count": 0,
  "ready_document_count": 0,
  "created_at": "2026-08-29T03:00:00.000Z",
  "updated_at": "2026-08-29T03:00:00.000Z"
}
```

### 5.2 知识库分页列表

```http
GET /api/v1/knowledge-bases?page=1&page_size=20&status=active
```

- page 默认 1、最小 1；page_size 默认 20、范围 1–100。
- status 可省略；允许 `active/archived`。
- 固定按 `created_at DESC, id DESC`。
- `document_count` 排除 DELETED；`ready_document_count` 只统计 READY。
- 计数使用集合查询，不允许逐知识库 N+1。
- total_pages 为 ceil(total/page_size)，total=0 时为 0；超页返回空 items。

返回普通分页 envelope，item 字段与创建响应一致。

### 5.3 知识库详情

```http
GET /api/v1/knowledge-bases/{knowledge_base_id}
```

返回同一元数据和文档统计，不返回存储路径、任务租约、向量或路由分数。管理员访问不存在 ID 返回 `404 KNOWLEDGE_BASE_NOT_FOUND`。

### 5.4 修改知识库

```http
PATCH /api/v1/knowledge-bases/{knowledge_base_id}
```

- 可选字段：`name`、`description`、`routing_keywords`、`status`。
- 至少提供一个字段；显式 null 不允许。
- 字段规范与创建一致；status 只允许 `active/archived`。
- 使用行锁完成存在性、状态和唯一名称更新；更新 updated_at。
- ARCHIVED 不删除文档，但禁止新上传；允许重新改回 ACTIVE。
- 同名冲突仍为 `409 KNOWLEDGE_BASE_ALREADY_EXISTS`。
- 成功返回 `200` 和更新后完整 data。

## 6. 文件上传与存储安全

### 6.1 上传 API

```http
POST /api/v1/knowledge-bases/{knowledge_base_id}/documents
Content-Type: multipart/form-data

file=@example.txt
```

成功接收返回 `202`，严格保持 D0 `document + job` 结构：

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
      "created_at": "2026-08-29T03:00:00.000Z"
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

### 6.2 输入规则

1. 只接受单个 multipart 字段 `file`；缺失或多余业务字段返回安全 422。
2. 文件名扩展名大小写不敏感，只允许 `.txt/.md`；数据库统一保存小写带点扩展，API `file_type` 输出不带点。
3. `.pdf`、双扩展末尾非 txt/md、无扩展和其他格式返回 `415 UNSUPPORTED_FILE_TYPE`。
4. 最大大小默认 20 MiB，由 `MAX_UPLOAD_SIZE_MB` 配置；恰好上限允许，上限 +1 byte 立即停止读取并返回 `413 FILE_TOO_LARGE`。
5. 空文件返回 `422 VALIDATION_ERROR`，字段指向 file，不创建数据库记录或正式文件。
6. 不信任 Content-Length、浏览器 filename 或 Content-Type。使用 64 KiB 固定分块读取 `UploadFile`，边写临时文件边计数和计算 SHA-256，禁止把整个 20 MiB 文件读入内存。
7. 服务端执行确定性文本内容嗅探：保留最多 64 KiB 首部样本识别 PDF/ZIP、常见 PNG/JPEG/GIF 和 PE/ELF 等已知签名；流式遍历全部字节，任意分块出现 NUL 立即拒绝，并统计除 TAB/LF/CR 外的 C0 与 DEL 控制字节，全文占比超过 5% 时拒绝。不得仅靠扩展名或客户端 MIME 接受重命名二进制文件。
8. v0.4 不做完整编码解析；高位字节不因“非 UTF-8”直接判二进制，以便 v0.5 受控识别常见中文编码。
9. 服务端记录规范 MIME：txt=`text/plain`，md=`text/markdown`；客户端 MIME 只作为诊断输入，不直接持久化为事实。

### 6.3 文件名与 storage key

- 展示名同时按 `/` 和 `\` 取最后一段，移除 C0/DEL 控制字符，trim，限制 255 字符并保留最终扩展名；结果为空时使用 `document{ext}`。
- 展示名绝不参与磁盘路径拼接，响应/日志使用时仍按普通用户数据处理。
- `storage_key` 使用系统 ID，例如 `{knowledge_base_id}/{document_id}/{document_id}{ext}`，数据库只保存相对键。
- `DOCUMENT_STORAGE_ROOT` 相对路径从项目根解析，绝不依赖启动 cwd；也允许用户显式配置绝对目录。
- 解析后的 storage root 不得等于文件系统根、用户主目录或项目根本身；默认必须落在项目的 `storage/documents` 子目录。允许其他明确的专用绝对目录，但仍须通过上述危险根目录拒绝规则。
- 每次写入和删除都将目标 resolve 后验证仍位于 storage root 内；不得跟随不受信任的路径、通配符或目录删除。
- 临时上传写入 storage root 下受控 `.tmp`，正式目录与仓库均由 Git ignore。
- API 是异步路径；本地 open/write/flush/os.replace/unlink/mkdir 等阻塞文件操作使用 AnyIO 线程卸载或等价的现有线程能力，不能直接长时间阻塞事件循环，也不为此新增 aiofiles。

### 6.4 文件与数据库提交顺序

采用可补偿流程：

1. 先完成管理员权限检查，并用短只读查询确认知识库存在且为 ACTIVE；未通过时不得进入应用级文件分块读取和自有临时存储。随后在不持有长数据库事务时完成流式临时写入、大小/内容检测和 SHA-256。该预检只用于尽早拒绝，不能替代第 3 步的事务行锁复核。
2. 生成 document/job UUID 与 storage key。
3. 开启事务并锁定知识库，重新确认存在且 ACTIVE。
4. 插入 `documents(PROCESSING)` 与 `document_jobs(INDEX,PENDING,target=NULL)`；初始任务 idempotency key 为 `document:{document_id}:index:unbound:run:1`。先 flush，使活动哈希唯一约束在移动文件前得到验证。
5. 用同一文件系统的原子 `os.replace` 把临时文件移动到正式键，然后提交事务。
6. flush 或移动在 commit 前明确失败：rollback，并只清理本次精确临时/正式文件；清理失败只记录安全告警，不覆盖原始错误。
7. commit 抛错时结果可能不确定，禁止立即假定 rollback 并删除正式文件。关闭故障 session 后使用新 session 按 document UUID 只读确认，并再次核对精确正式文件：只有预期 document/job 已存在、关键字段一致且正式文件存在时，才保留文件并按已接收处理；若数据库明确不存在记录，才清理本次文件；若记录存在但字段/文件不一致，或数据库仍不可用而无法确定，则不删除任何可能已提交的数据或文件，记录安全对账告警并返回 503。
8. 响应只在数据库提交被确认且正式文件存在后返回 202。

进程在“移动完成、事务提交前”崩溃仍可能留下孤儿文件；本版文档说明该极小窗口，后续对账命令处理。禁止用分布式事务或全局目录清理掩盖。请求取消不能被吞掉，但进入 move/commit 后必须先完成受控补偿或结果确认再重新抛出取消；不得因 `CancelledError` 直接删除可能已经提交的正式文件。自动测试必须覆盖 commit 明确失败、commit 后连接结果不确定且新 session 查到一致记录与文件、记录存在但文件/字段不一致、以及无法确认时保留现场四类分支。

### 6.5 重复内容

- SHA-256 针对原始上传字节。
- 同一知识库内所有非 DELETED 文档共享逻辑唯一 `(knowledge_base_id, active_content_hash)`；文件名不同也返回 `409 DUPLICATE_DOCUMENT`。
- 不同知识库允许相同内容。
- DELETING/DELETE_FAILED 仍算活动，成功进入 DELETED 后唯一生成列为 NULL，才允许重新上传相同内容。
- 并发上传依靠指定数据库唯一约束兜底；只映射该约束，其他 IntegrityError 不得伪装成重复文档。
- 冲突路径必须关闭 UploadFile 并删除本次临时/正式文件。

## 7. 文档查询、重试与删除 API

### 7.1 文档分页列表

```http
GET /api/v1/knowledge-bases/{knowledge_base_id}/documents?page=1&page_size=20&status=processing
```

- 管理员且知识库存在；ARCHIVED 仍可读取。
- page/page_size 规则与知识库列表一致。
- status 可选：`processing/ready/failed/deleting/delete_failed`；省略时排除 DELETED 并返回其余状态。
- 固定 `created_at DESC, id DESC`；超页返回空 items。
- item：`id/name/file_type/file_size/status/chunk_count/uploaded_at/indexed_at`。
- 本版正常上传为 PROCESSING；受控 handler 测试产生的 READY 数据必须在真实联调后清除。

### 7.2 文档详情

```http
GET /api/v1/documents/{document_id}
```

返回：

- 文档公开元数据：ID、knowledge_base_id、name、file_type、server mime、size、content_hash、status、active_index_version（本版通常 null）、parser_version、chunk_count、failure_stage、error、indexed/deleted/created/updated 时间。
- `content_hash` 可返回用于管理员诊断；不得返回 storage_key、绝对路径、文件内容。
- `error` 仅为 `{code,message}` 安全摘要或 null。
- `recent_job` 为 null 或 `{id,operation,status,attempt_count,max_attempts,available_at,started_at,finished_at,last_error}`；不得返回 lease_owner、lease token 或内部堆栈。
- 文档不存在返回 `404 DOCUMENT_NOT_FOUND`；DELETED 文档允许按 ID 查看其删除状态，但不返回原路径。

### 7.3 重试失败任务

```http
POST /api/v1/documents/{document_id}/retry
```

- 在事务中 `SELECT ... FOR UPDATE` 锁定文档。
- FAILED → PROCESSING，创建新 INDEX/PENDING job，保留最近一个失败 INDEX job 的 target（本版通常 null），清空文档 failure/error；不修改原始文件。
- DELETE_FAILED → DELETING，创建新 DELETE/PENDING job，清空 failure/error。
- 新 job 使用递增 run generation 的唯一 idempotency key；同一文档并发 retry 只有一个 202，其他请求在锁后看到新状态并返回 409。
- key 格式固定为 `document:{document_id}:{operation}:{target_id_or_unbound}:run:{generation}`；generation 在文档行锁内按该 operation 既有任务确定并严格递增，长度不得超过 200。
- 其他状态返回 `409 DOCUMENT_NOT_RETRYABLE`。
- 成功 `202`，返回与上传相同风格的 document/job 摘要。

### 7.4 幂等删除

```http
DELETE /api/v1/documents/{document_id}
```

- PROCESSING/READY/FAILED：锁内改为 DELETING，取消该文档 PENDING/RETRY_WAIT 的 INDEX jobs，创建一个 DELETE/PENDING job，返回 `202`。
- DELETING：返回当前活动 DELETE job 的同一个 ID 和 `202`；若因异常缺少活动任务，在锁内补建一个，不产生并发重复任务。
- DELETE_FAILED：返回 `409 DOCUMENT_NOT_RETRYABLE`，管理员应调用 `/retry`。
- DELETED：返回 `204 No Content`，无 body 但有 X-Request-ID。
- 不存在：`404 DOCUMENT_NOT_FOUND`。
- 对 RUNNING INDEX job，删除请求不篡改其 lease；Worker 完成阶段重新锁文档，发现 DELETING 后把该 INDEX job 标记 CANCELLED，绝不能把文档改回 READY。

成功 `202`：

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

## 8. 稳定错误码

| HTTP | code | retryable | 场景 |
| --- | --- | --- | --- |
| 401 | `UNAUTHORIZED` | false | 未认证 |
| 403 | `FORBIDDEN` | false | 非管理员 |
| 404 | `KNOWLEDGE_BASE_NOT_FOUND` | false | 知识库不存在 |
| 404 | `DOCUMENT_NOT_FOUND` | false | 文档不存在 |
| 409 | `KNOWLEDGE_BASE_ALREADY_EXISTS` | false | 名称冲突 |
| 409 | `DUPLICATE_DOCUMENT` | false | 活动内容哈希重复 |
| 409 | `DOCUMENT_NOT_RETRYABLE` | false | 当前状态不能重试/需使用 retry |
| 409 | `INVALID_RESOURCE_STATE` | false | 例如向 ARCHIVED 库上传 |
| 413 | `FILE_TOO_LARGE` | false | 超过配置上限 |
| 415 | `UNSUPPORTED_FILE_TYPE` | false | 扩展名或内容类型不支持 |
| 422 | `VALIDATION_ERROR` | false | 字段/空文件等校验错误 |
| 503 | `STORAGE_UNAVAILABLE` | true | 受控存储不可写/不可读 |
| 503 | `DEPENDENCY_UNAVAILABLE` | true | MySQL 等依赖失败 |
| 500 | `INTERNAL_ERROR` | true | 未预期内部错误 |

所有错误复用统一 envelope 和 Request ID。文件系统/数据库异常只记录稳定 code、异常类型和资源 ID，不记录绝对路径、文件内容、连接串或原始异常消息。

## 9. 数据库迁移与模型

新增第三个 migration，例如 `0003_create_knowledge_metadata.py`；`down_revision` 必须精确为当前 `5bacd344b4eb`。使用 SQLAlchemy 2.x typed models、MySQL `DATETIME(fsp=6)`、明确命名的 FK/UK/CHECK/index。

`upgrade()` 顺序为 knowledge_bases → index_versions → documents → document_jobs；`downgrade()` 必须严格反序。真实开发库只执行 upgrade，不执行 downgrade。

### 9.1 `knowledge_bases`

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| id | CHAR(36) | PK UUID |
| name | VARCHAR(150) | not null，唯一 |
| description | TEXT | not null |
| routing_keywords | JSON | not null，应用写入数组 |
| status | VARCHAR(20) | ACTIVE/ARCHIVED，binary collation + CHECK |
| created_by | CHAR(36) | FK users.id RESTRICT |
| created_at/updated_at | DATETIME(6) | not null UTC |

命名：`uk_knowledge_bases_name`、`ck_knowledge_bases_status_valid`、`fk_knowledge_bases_created_by`、`ix_knowledge_bases_status_created(status,created_at DESC)`。

### 9.2 `index_versions`

严格使用 D0 字段：id、version_name、qdrant_collection、status、embedding_provider、embedding_model、embedding_dimensions、chunk_strategy、chunk_strategy_version、chunk_size、chunk_overlap、sparse_algorithm、sparse_tokenizer、config_json、config_hash、activated_at、created_at。

- version_name、qdrant_collection、config_hash 分别命名唯一约束。
- status 使用 BUILDING/ACTIVE/RETIRED/FAILED 大小写敏感 CHECK。
- dimensions/chunk_size 为正数，overlap 非负且小于 chunk_size。
- 除 activated_at 外，D0 列表中的字段全部 not null；config_json 必须是 JSON object。
- 本版迁移只建表，不创建任何 index version 行，不读取模型占位配置，不创建 Qdrant Collection。
- 同时只有一个 ACTIVE 的应用事务规则留到 v0.5 的 index service；本版不伪造 MySQL partial unique。

### 9.3 `documents`

严格使用 D0 字段，并增加为逻辑唯一服务的生成列：

```text
active_content_hash CHAR(64)
GENERATED ALWAYS AS (
  CASE WHEN status <> 'DELETED' THEN content_hash ELSE NULL END
) STORED
```

要求：

- `uk_documents_kb_active_hash(knowledge_base_id, active_content_hash)`。
- FK：knowledge_base_id→knowledge_bases RESTRICT；uploaded_by→users RESTRICT；active_index_version_id→index_versions RESTRICT。
- status：PROCESSING/READY/FAILED/DELETING/DELETE_FAILED/DELETED，大小写敏感 CHECK。
- `parser_version` nullable；chunk_count not null default 0；failure/error/indexed/deleted 均 nullable。
- knowledge_base_id、uploaded_by、original_name、file_extension、mime_type、file_size、storage_key、content_hash、status、created_at、updated_at 均 not null；active_index_version_id nullable。
- 索引：`ix_documents_kb_status_created(knowledge_base_id,status,created_at DESC)`、`ix_documents_active_index_version`。
- 生成列可以映射为只读属性，应用不得手工赋值。

### 9.4 `document_jobs`

严格使用 D0 字段：id、document_id、target_index_version_id、operation、status、idempotency_key、attempt_count、max_attempts、available_at、lease_owner、lease_expires_at、last_error_code/message、started_at、finished_at、created_at、updated_at。

- document_id→documents ON DELETE CASCADE；target_index_version_id→index_versions RESTRICT、nullable。
- operation：INDEX/DELETE/OCR；本版只创建 INDEX/DELETE。
- status：PENDING/RUNNING/RETRY_WAIT/SUCCEEDED/FAILED/CANCELLED。
- attempt_count 默认 0；max_attempts >0；attempt_count>=0。
- `uk_document_jobs_idempotency_key`。
- `ix_document_jobs_claim(status,available_at,lease_expires_at)`、`ix_document_jobs_document(document_id)`。
- operation/status 使用 binary collation 与命名 CHECK。
- document_id、operation、status、idempotency_key、attempt_count、max_attempts、available_at、created_at、updated_at 均 not null；target、lease、error、started/finished 字段按 D0 nullable。

### 9.5 `schema.sql`

- 更新为从空库按 users → chat/session/message/feedback → knowledge/index/documents/jobs 顺序创建全部当前表。
- 与三个 migrations 的类型、生成列、FK、约束、索引一致。
- 不包含账号、密码、管理员、index version、文档或任务数据。
- 真实开发库只 upgrade，不执行 downgrade/DROP/重建已有表。

## 10. Worker、租约与状态机

### 10.1 建议结构

```text
backend/app/
  workers/main.py
  workers/document_worker.py
  workers/handlers/base.py
  workers/handlers/delete_file.py
  repositories/document_job_repository.py
  services/document_service.py
  services/knowledge_base_service.py
  storage/local_document_storage.py
  cli/users.py
```

允许调整文件名，职责不能混淆。Worker/handler 不直接依赖 FastAPI Route。

### 10.2 领取任务

1. 每轮先在短事务中把到期 RETRY_WAIT 转回 PENDING。租约过期 RUNNING 的恢复必须同时锁定并复核文档状态：若它是 INDEX 且文档已为 DELETING/DELETE_FAILED/DELETED，则任务直接 CANCELLED，绝不能把文档反向写成 FAILED/PROCESSING；其他合法任务在 attempt_count<max_attempts 时恢复为 PENDING 并清空旧 lease，达到上限时才结束为 FAILED 并按 operation 将仍处于对应处理中状态的文档同步为 FAILED 或 DELETE_FAILED。恢复本身不得增加 attempt_count，任何恢复都不能倒退文档终态。
2. 使用 `SELECT ... FOR UPDATE SKIP LOCKED` 领取 `status=PENDING AND available_at<=now AND attempt_count<max_attempts` 且 operation 有已注册 handler 的任务，固定按 `available_at ASC, created_at ASC, id ASC`，最多 claim_limit 条。
3. INDEX 还必须 `target_index_version_id IS NOT NULL`；v0.4 普通上传的未绑定 INDEX 不被领取。
4. 将任务改为 RUNNING，attempt_count +1，设置首次 started_at、lease_expires_at。
5. `lease_owner` 使用每次 claim 唯一的 fence token（进程 worker ID + claim UUID，<=100 字符），不是可识别的主机名。
6. 提交领取事务后才调用 handler，不在数据库锁内执行文件/外部工作。
7. 两个 Worker 并发领取不能拿到同一 job。

### 10.3 完成、失败、续租

- handler 返回结构化成功结果或抛出明确 `RetryableJobError(code,safe_message)` / `PermanentJobError(code,safe_message)`；禁止持久化原始异常文本。Worker 还必须隔离每个任务的未预期异常：使用固定安全 code/message 按可重试错误处理到次数耗尽，记录异常类型而非原始消息，不能让一个任务崩溃整批或停止循环。
- 长任务提供按 job ID + fence token 续租方法；只有当前 RUNNING owner 可以延长。
- 完成阶段重新锁 job/document，只有 status=RUNNING 且 lease_owner 与 fence token 相同才能提交，防止旧 Worker 覆盖新租约结果。
- INDEX 完成前再次检查文档仍为 PROCESSING；若已 DELETING，任务置 CANCELLED，不把文档改回 READY。
- 受控 INDEX 成功结果必须携带与 job target 相同的 index_version_id、正数 chunk_count、非空 parser_version 和 indexed_at；完成事务把它们写入文档并置 READY、清空错误。target 为空、结果版本不匹配、chunk_count<1 或字段非法不得进入 READY。生产 v0.4 没有 INDEX handler，不会走此路径。
- DELETE 成功：确认受控文件不存在后，在 fence 仍有效且文档为 DELETING 时把文档置 DELETED、deleted_at=now、active_index_version_id=null、chunk_count=0，并清空 failure/error，任务 SUCCEEDED；若文档已是 DELETED，则只允许幂等收敛任务，其他不相容状态返回受控失败且不得倒退文档状态。保留原始名称、content_hash 和既有 indexed_at/parser_version 作为审计元数据，但 API 不暴露 storage key。
- Retryable 且 attempt_count<max_attempts：任务 RETRY_WAIT，available_at 使用指数退避（base×2^(attempt-1)，封顶 max，可注入小抖动），清空 lease；文档保持 PROCESSING/DELETING。
- Permanent 或次数耗尽：任务 FAILED；INDEX 对应文档 FAILED/failure_stage=INDEX，DELETE 对应 DELETE_FAILED/failure_stage=DELETE；保存稳定安全摘要。
- 所有终态设置 finished_at、清空 lease；成功时清空当前 job/document 的旧错误字段。Clock/random 注入以便确定性测试。

### 10.4 Worker CLI

提供一次性与循环模式，例如：

```text
python -m app.workers.main --once
python -m app.workers.main
```

- v0.4 生产 CLI 只注册 DELETE handler，因此不会领取未绑定 INDEX。
- 循环模式使用可配置 poll interval，响应 Ctrl+C，关闭引擎；不要以 Windows Service/Docker 为本版要求。
- `--once` 完成一次恢复/领取/处理后退出，便于真实联调。
- 不打印 storage 绝对路径、原文件名、正文或数据库 URL。
- Worker 是独立进程；FastAPI lifespan 不自动启动后台线程/轮询任务，避免多 uvicorn worker 时重复消费，也保证上传接口快速返回。
- 同一批领取后可用 asyncio TaskGroup/gather 做最多 claim_limit 的有界并发；每个任务使用独立 AsyncSession，严禁多个并发任务共享一个 SQLAlchemy AsyncSession。

### 10.5 删除文件 handler

- storage_key 只能来自数据库，仍须验证为相对键并 resolve 在 storage root 内。
- 只删除精确文件；文件已不存在视为成功。
- 不递归删除目录，不使用 glob，不删除 storage root 或知识库目录。
- 权限/暂时 IO 错误分类为 retryable；非法 storage key 为 permanent 安全错误。
- v0.4 不调用 Qdrant，不假装清理 Point/Chunk。

## 11. 配置与依赖

### 11.1 新增配置

```dotenv
DOCUMENT_STORAGE_ROOT=storage/documents
MAX_UPLOAD_SIZE_MB=20
DOCUMENT_JOB_MAX_ATTEMPTS=3
DOCUMENT_JOB_LEASE_SECONDS=60
DOCUMENT_JOB_RETRY_BASE_SECONDS=5
DOCUMENT_JOB_RETRY_MAX_SECONDS=300
DOCUMENT_JOB_POLL_INTERVAL_SECONDS=2
DOCUMENT_JOB_CLAIM_LIMIT=5
```

验证范围：upload size 1–100 MiB；max attempts 1–10；lease 10–3600 秒；claim limit 1–20；base/max/poll 为合理正值且 retry max>=base。路径解析不得在 Settings 导入时创建目录或连接依赖。

### 11.2 依赖

- 允许新增并精确锁定 `python-multipart`，这是 FastAPI multipart 上传的必要运行依赖。
- 文本嗅探使用本版自有小型确定性逻辑，不引入 `python-magic`、Tika 或平台相关二进制。
- 不新增其他后端依赖；前端不新增依赖。若确实需要，先按第 15 节提问。

### 11.3 版本

- 后端/前端/package/README/`.env.example`/页面版本同步为 `0.4.0`。
- 如果本地被忽略 `.env` 的 APP_VERSION 覆盖默认值，只允许把该项更新为 0.4.0；补充上述本地 storage/job 配置时不输出全文，不改变已有 MySQL/JWT/Qdrant 凭据。
- `.gitignore` 已覆盖 `uploads/` 与 `storage/`；保持精确 `reasonix.toml` 忽略，不添加宽泛 toml 规则。
- `项目说明.md` 如实记录 v0.4 继续由 Reasonix 直接执行 Codex 冻结规格、未使用 Superpowers；可以记录一次版本观察，不提前下永久优劣结论。

## 12. 前端管理员体验

扩展路由：

| 路径 | 权限 | 页面 |
| --- | --- | --- |
| `/admin/knowledge-bases` | ADMIN | 知识库列表/创建 |
| `/admin/knowledge-bases/:knowledge_base_id` | ADMIN | 详情、编辑、文档列表与上传 |

要求：

1. auth store 的当前数据库 role 为唯一前端判断来源；非 ADMIN 不显示管理入口，直接访问时重定向 `/` 并显示非敏感提示。后端 403 仍是最终安全边界。
2. 知识库列表包含状态、文档总数、就绪数、分页和创建表单。
3. 详情可编辑 name/description/keywords/status；关键词输入可用简单逗号/换行分隔，不引入标签组件库。
4. ARCHIVED 页面可读取和重新激活，但禁用上传并解释原因。
5. 上传控件 `accept=.txt,.md`，前端可提前提示大小/格式，但服务端验证为准。构造 FormData 时不得手工设置 multipart Content-Type/boundary。
6. 上传显示 loading，202 后加入 PROCESSING 状态；明确提示“等待索引处理”，不显示虚假百分比或 READY。
7. 文档列表显示名称、类型、大小、状态、chunk_count、上传/索引时间；支持状态筛选、分页和手动刷新。
8. 文档详情展示安全错误与最近任务摘要，不显示 storage key、路径、lease 或正文。
9. FAILED/DELETE_FAILED 显示重试；PROCESSING/READY/FAILED 显示删除；DELETING 防重复操作；DELETED 不在默认列表。
10. DELETE 首次/重复 202 更新为 deleting；204 从列表移除。破坏性操作使用明确确认，不在确认框展示路径。
11. 路由切换、用户切换和卸载取消旧请求；退出清空管理员页面数据，不能串账号。
12. 所有文件名、描述、关键词和错误文字用 Vue 文本插值，不使用 `v-html`。
13. 保持现有 typed native Fetch 客户端，正确处理 JSON、multipart、动态 200/201/202、204 无 body、分页和统一错误。
14. `/` 会话工作区、认证页面和 `/status` 不回退；本版不在普通用户页面加入知识库占位或聊天输入。
15. 回归本地前端来源的 CORS OPTIONS：POST multipart、PATCH、DELETE 与 Authorization/Content-Type/X-Request-ID 必须允许，origin 不能为 `*`。

## 13. 允许修改的范围

允许创建/修改：

- `backend/app/**`
- `backend/tests/**`
- `backend/alembic/versions/**`
- `backend/database/schema.sql`
- `backend/requirements.txt`、`backend/requirements-dev.txt`、`backend/pyproject.toml`
- `backend/README.md`
- `frontend/src/**`
- `frontend/package.json`、`frontend/package-lock.json`（只更新版本，无新依赖）
- `frontend/README.md`
- `.env.example`、`.gitignore`（仅确有本版运行数据忽略需要；现有规则足够则不改）
- `运行指南.md`、`项目说明.md`
- `docs/API文档.md`：同步本版权限、字段、错误、任务与“未真实索引”边界
- `docs/DEVELOPMENT_ROADMAP.md`：最终报告前更新进度
- 被 Git 忽略的本地 `.env`：只补本版配置/版本，不输出

禁止修改：

- `docs/数据库设计.md`、`docs/AI架构设计.md`、`docs/RAG评估报告.md`。
- v0.1.0/v0.2.0/v0.3.0 提交或标签。
- Qdrant、Docker、VM、MySQL 账号权限/服务设置。
- `reasonix.toml` 内容、`.reasonix/` 或 Superpowers 计划文件。

禁止执行 `git add/commit/push/reset/clean`、rebase、amend、tag 移动/删除和未授权广泛文件/数据库清理。完成后等待 Codex 验收。

## 14. 自动测试与真实联调

### 14.1 后端自动测试

全部旧测试继续通过。新增至少覆盖：

#### 模型、迁移和 schema

- 四表全部字段、类型、fsp、JSON、generated column、FK/on-delete、UK、CHECK、DESC index。
- revision/down_revision、建表/删表依赖顺序；schema.sql 与 migrations/models 关键一致。
- 未创建 document_chunks 或其他后续表，未创建 index version/管理员/种子数据。

#### 权限与知识库

- role CLI：严格 UUID、user↔admin、幂等、不存在、输出脱敏、资源关闭。
- USER 对每个知识库/文档接口均 403，且不会先查询具体资源；上传场景在进入应用级分块读取、哈希和自有临时存储前拒绝，不能产生本项目 storage 文件。框架为解析 multipart 进行的受控 spool 不作不现实的“零字节读取”承诺；ADMIN 成功。
- 创建 name/description/keywords 全部边界、trim、casefold 去重、未知字段、名称唯一竞争只映射指定约束。
- 列表 status/page/size/超页/稳定排序/counts/无 N+1；详情 404；PATCH 至少一项/null/状态/同名冲突/归档与恢复。

#### 上传与文件安全

- txt/md 大小写扩展成功；PDF/无扩展/双扩展/已知二进制签名/NUL/高控制字符拒绝。
- 空文件、恰好大小上限、上限+1、伪造 Content-Length、客户端 MIME 不可信。
- 64 KiB 首部嗅探、任意位置 NUL、确定 magic signatures、5% 控制字节边界和高位中文字节不过度拒绝。
- 上传按块读取而非一次 read(-1)；Hash/size/server MIME 正确。
- Windows/Unix traversal filename、控制字符、超长名清理；storage key 只含系统 ID且不泄漏绝对路径。
- relative/absolute storage root 与 cwd 无关；非法/逃逸 storage key 拒绝。
- flush/rename/commit/duplicate 各失败点 rollback 并只清本次文件；UploadFile 始终关闭。
- commit 结果不确定时使用新 session 并核对正式文件；记录和文件均一致才返回成功，明确未提交才清理，记录/文件不一致或无法确认时保留现场并安全失败。
- 请求取消/客户端断开和服务协程 CancelledError 路径不吞取消，关闭 UploadFile、清理仅本次尚未提交的临时文件，并且不创建半条 document/job。
- 同库相同活动 hash 409，不同库允许；并发重复只有一份；DELETING/DELETE_FAILED 仍冲突，DELETED 后允许重传。
- ARCHIVED 上传 409；普通用户在读取文件前 403。

#### 文档 API 与状态机

- 列表过滤/分页/排除 deleted；详情不含 storage/path/content/lease。
- retry FAILED/DELETE_FAILED 合法，其他状态 409；并发 retry 只创建一个新 job。
- delete 各状态、重复 deleting 同 job、异常缺 job 补建、deleted 204 无 body且有 Request ID。
- 删除取消 pending/retry-wait index；running index 完成时不能覆盖 deleting。

#### Worker

- due retry promotion、expired lease recovery、SKIP LOCKED 查询语义、attempt 递增与 started_at；过期 INDEX 遇到删除中/已删除文档必须 CANCELLED 且不能倒退文档状态。
- 两 Worker 并发不重复领取；unsupported/unbound INDEX 不领取；DELETE 可领取。
- fence token 防陈旧 Worker 完成/失败覆盖新租约；合法续租与错误 owner 拒绝。
- handler 成功、retryable backoff/封顶/次数耗尽、permanent/未预期异常隔离、safe error persistence、终态清 lease。
- INDEX 成功/失败映射和删除竞态通过注入 handler 验证；不宣称调用 Qdrant。
- DELETE handler 正常、文件已不存在、暂时 IO、非法 key、重复运行；绝不递归或越界删除。
- 上传与 DELETE 的阻塞文件操作已线程卸载，不在 FastAPI/Worker 异步事件循环中直接执行大文件同步 IO。
- Worker CLI `--once`、循环中断和资源关闭。
- 错误/日志/响应不含路径、正文、原始异常或凭据。

### 14.2 前端测试

- ADMIN/USER 路由与导航；刷新恢复 role；退出/切换清状态。
- 知识库 list/create/edit/archive/reactivate 的 loading/empty/error/success/分页。
- keyword 输入转换与服务器返回为准；422/403/404/409/503。
- multipart FormData 不手写 Content-Type；txt/md、前端超限提示、202 processing。
- 文档筛选/分页/刷新/详情；状态标签和允许动作。
- retry 202、delete 202/重复 202/204、确认与防重复、失败不伪造成功。
- 文件名/描述/错误纯文本渲染，无 v-html。
- API client 处理 multipart、202、204、分页、Request ID、Bearer 和 401 回归。
- v0.1 status、v0.2 auth、v0.3 workspace/feedback 全部回归。

### 14.3 真实 MySQL/API/文件/Worker 联调

自动测试与静态检查通过后执行：

1. 使用现有 `.env` MySQL/JWT/Qdrant 配置；本次 storage root 通过进程环境指向系统临时目录，绝不写测试文件到仓库。
2. `alembic upgrade head` 两次，`current=heads`；核对四表 schema/index/FK/check/generated column，确认没有后续表和 seed 行。
3. API 注册随机 admin-candidate 与普通用户；用新 CLI 按精确 UUID 提升 admin，验证旧 Token 立即从数据库看到 ADMIN；普通用户全部管理接口 403。
4. 管理员创建至少两个 KB，验证大小写同名 409、列表/详情/PATCH/归档上传 409/恢复。
5. 上传受控 TXT/MD；验证 202、文件 size/hash/key、临时文件清理、正式文件位于临时 root、API/日志不含绝对路径。
6. 验证同库重复 409、跨库相同内容 202、PDF/重命名二进制 415、空文件 422；不需要真的上传 20 MiB，可在自动测试覆盖边界。
7. 联调开始前对 Qdrant 做一次只读 collection/point 基线快照；确认普通上传产生 target=NULL 的 PENDING INDEX，运行生产 Worker `--once` 不领取它，文档保持 PROCESSING；联调结束再做同口径只读快照并证明 collection/point 数量无变化，不假定初始集合一定为空。
8. 创建一条完整的临时 test index_version（明显测试值，不创建 Qdrant Collection），把受控测试 INDEX job 绑定它；使用系统临时脚本中的 success/retryable/permanent handler 驱动真实队列，验证 READY、RETRY_WAIT→PENDING→SUCCEEDED 和 FAILED。测试结束删除这些数据。
9. 使用两个独立连接/Worker 并发 claim 多个受控 job，证明每个 job 只被一个 fence token 领取；验证一次 lease expiry recovery 和陈旧 owner 无法提交。
10. 对一个真实存储文档调用 DELETE：首次/重复均 202 同 job；生产 Worker `--once` 真实删除精确文件并置 DELETED；再次 DELETE 204。确认没有递归删除相邻哨兵文件。
11. DELETE 成功后重新上传相同内容应 202；DELETE_FAILED/retry 路径通过受控、可恢复文件错误或 handler 替身验证，不修改系统权限。
12. 回归 health（live 0.4.0；ready 当前预期 503 且 MySQL/Qdrant up、模型 not_configured）、auth、sessions/messages/feedback；Qdrant 只读，禁止写入。
13. 对本地前端来源实际执行 CORS OPTIONS，验证 multipart POST、PATCH、DELETE 和 Authorization/Content-Type/X-Request-ID，且 origin 不是 `*`。
14. 启动前端 dev server 与 production build；Chrome headless DOM 验证 `/login`、`/status`、未登录 `/admin/knowledge-bases` 重定向非白屏。认证管理员 UI 由 Vitest Vue 渲染测试 + 真实 API 矩阵共同证明，不新增 Playwright。
15. 按精确 ID 依次删除本次 job/document/knowledge_base/test index/user 数据；先验证随机测试标识，禁止模糊 DELETE。删除系统临时 storage/profile/script/results，确认仓库和进程无残留。

真实联调不得输出 Token、密码、Hash、完整测试账号、文件正文、storage 绝对路径或私有地址。

### 14.4 必须执行并报告

```text
Backend:
- dependency install/sync for python-multipart
- alembic upgrade head twice + current/heads
- ruff check
- mypy app
- pytest all

Frontend:
- lockfile consistency
- eslint
- vue-tsc/typecheck
- vitest run once
- production build

Integration:
- real schema/generated-column inspection
- real role CLI and USER/ADMIN API matrix
- real multipart/storage/duplicate matrix
- real queue/lease/concurrent-claim/handler state matrix
- real idempotent file delete + same-content reupload
- real CORS preflight for multipart POST/PATCH/DELETE
- health/auth/conversation/Qdrant read-only regression
- Chrome real DOM checks
```

仓库与安全：

- `.env`、storage、uploads、临时目录、reasonix.toml 均保持 ignore/未跟踪，不读取或输出全文。
- 扫描排除 `.env/.venv/node_modules/dist/.git/.reasonix/storage/uploads` 与系统临时目录。
- 确认无密钥、密码、Token、私有 IP、完整账号、文件正文、绝对 storage 路径、临时 handler/脚本/测试数据进入仓库。
- 执行 `git diff --check`；若 Markdown 两空格是 Codex 指令的明确硬换行，单独如实说明，不能误称为旧版本遗留。
- 完整报告 `git status --short`。
- 自审权限、上传内存、路径穿越、事务补偿、唯一竞争、状态迁移、租约 fence、重试、删除边界、前端陈旧请求和 XSS；修复后重跑受影响项及完整回归。

## 15. 阻塞提问格式

普通实现、测试、类型、SQLAlchemy/Alembic、CSS 和 Worker 调试由你自行解决。只有以下情况暂停：

- 必须改变本指令或 D0 API/数据库/状态机/版本边界。
- 需要 `python-multipart` 之外的新依赖。
- 需要真实 Embedding/Qwen Key、Qdrant 写入或模型选择。
- 需要破坏性数据库/Git/文件/Docker/VM 操作。
- 缺少只能由用户提供的本地配置且安全替代方案已耗尽。
- 工作区出现无法区分的用户并行修改。

格式：

```text
Context: 当前阶段、相关文件和已完成的非阻塞工作
Question: 一个明确问题
Options: 2–3 个选项及影响
Recommendation: 建议与理由
Evidence: 契约位置或脱敏错误摘要，不含凭据/路径/正文
```

## 16. 最终报告格式

一次性报告：

1. 新增/修改文件和职责；确认未使用 Superpowers。
2. revision/down_revision、真实 upgrade/head、四表 schema/index/generated column 证据。
3. 管理员 CLI、知识库、上传、查询、重试、删除和前端实际行为。
4. Worker claim/lease/fence/backoff/handler/DELETE 实现与“不伪造 INDEX”边界。
5. 全部命令和通过/失败/跳过数量，区分替身测试与真实联调。
6. USER/ADMIN、上传/重复/格式、任务状态、并发领取和删除状态矩阵。
7. storage/临时文件/测试数据/Qdrant 零写入清理证据，不泄漏路径或内容。
8. Chrome DOM 与前端组件/路由证据。
9. 自审发现、修正和重跑结果。
10. 安全扫描、未完成项、warning 和风险。
11. `git status --short` 完整输出。

不得隐藏失败/跳过，不得把 handler 替身描述为真实索引，不得创建 Git commit/tag，不得开始 v0.5.0。完成后等待 Codex 验收。
