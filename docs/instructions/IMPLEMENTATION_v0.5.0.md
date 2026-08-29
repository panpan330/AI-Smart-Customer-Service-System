# Implementation Instruction — v0.5.0

> Version: `v0.5.0`
>
> Theme: document parsing, stable chunking, real DashScope Dense Embedding, Qdrant indexing, and synchronized deletion
>
> Repository: `D:\wendang\ChatGPT\ai-customer-service`
>
> Baseline: annotated tag `v0.4.1`, commit `faf3ac59980977485ae21be13316f9b18fe42bf5`
>
> This is a frozen Codex specification for direct implementation by ZCode + DeepSeek.

## 0. 执行方式与基线

先完整阅读根目录 `AGENTS.md` 和本文件，再直接执行。不要逐段向用户确认设计；用简短内部清单管理工作。普通编码、测试失败、类型问题、框架用法和调试都由执行代理自行解决。只有真实的范围、依赖、密钥、破坏性操作或并行修改冲突才按第 18 节提问。

每次命令显式指定规范仓库目录。开始时仅执行只读检查：

```text
git -C D:\wendang\ChatGPT\ai-customer-service status --short
git -C D:\wendang\ChatGPT\ai-customer-service branch --show-current
git -C D:\wendang\ChatGPT\ai-customer-service rev-parse HEAD
git -C D:\wendang\ChatGPT\ai-customer-service tag --points-at HEAD
git -C D:\wendang\ChatGPT\ai-customer-service check-ignore -v .env reasonix.toml
```

预期：

- 分支 `main`。
- HEAD 为 `faf3ac59980977485ae21be13316f9b18fe42bf5`，HEAD 上有 annotated tag `v0.4.1`。
- `.env`、`reasonix.toml` 都被精确忽略。
- 工作区只有 Codex 本轮产生的三项变化：

```text
 M AGENTS.md
 M docs/DEVELOPMENT_ROADMAP.md
?? docs/instructions/IMPLEMENTATION_v0.5.0.md
```

如出现其他变化，保留现场并按阻塞格式报告；不得覆盖、移动、格式化或清理它们。本文件与 `AGENTS.md` 是 Codex 冻结输入，执行代理不得修改。

## 1. 版本目标

把 v0.4 的“已安全接收文件但等待索引”闭环升级为真实可运行的 Dense 入库链路：

```text
TXT/MD 原文件
  -> 严格解码与结构解析
  -> 语义清洗与结构感知切块
  -> 稳定 Chunk ID
  -> DashScope qwen3.7-text-embedding（1024 维）
  -> Qdrant 幂等 upsert
  -> MySQL document_chunks + documents READY
```

同时把删除升级为：

```text
Qdrant 全版本 Point 清理
  -> 原文件精确删除
  -> MySQL Chunk 删除 + 文档 DELETED（同一最终事务）
```

完成后必须满足：

1. 新上传 TXT/MD 能由生产 Worker 真正进入 `READY`，`chunk_count > 0`。
2. v0.4 遗留的未绑定 INDEX 任务能安全绑定当前索引版本后处理。
3. 相同文档、相同索引配置重试得到完全相同的 Chunk/Point ID，不重复向量化数据。
4. 新文档只新增自身数据，不改变已有文档 Point ID。
5. 删除成功后，该 `document_id` 在 Qdrant、`document_chunks` 和文件存储中均无残留；其他文档不受影响。
6. 任何解析、Embedding、Qdrant、租约或提交失败都不能伪造 `READY`/`DELETED`。
7. 真实密钥、Workspace ID、私有地址、文档正文和向量不进入代码、日志、报告或 Git。

## 2. 冻结技术决策

### 2.1 Embedding

| 项目 | 决策 |
| --- | --- |
| Provider | 阿里云百炼 DashScope 原生 HTTP API |
| 模型 | `qwen3.7-text-embedding` |
| 维度 | `1024` |
| 输出 | Dense only (`output_type=dense`) |
| 入库角色 | `text_type=document` |
| 单请求输入 | 最多 20 条，保持原始顺序 |
| HTTP 客户端 | `httpx.AsyncClient` |
| SDK | 不新增 `dashscope` 或 `openai` SDK |

运行时依赖把现有 `httpx==0.28.1` 从仅开发依赖提升到 `requirements.txt`；`requirements-dev.txt` 通过 `-r requirements.txt` 继承，不保留重复 pin。除 `httpx` 位置调整外，不新增或升级其他依赖。若确实需要另一依赖，先按阻塞格式申请，不能自行安装。

官方参考：

- `https://help.aliyun.com/zh/model-studio/text-embedding-synchronous-api`
- 原生 HTTP endpoint：`{EMBEDDING_BASE_URL}/services/embeddings/text-embedding/text-embedding`

### 2.2 首版索引配置

| 参数 | 冻结值 |
| --- | ---: |
| Parser | `text-structure-v1` |
| Chunk strategy | `structure-recursive` |
| Strategy version | `1` |
| 目标大小 | 500 Unicode 字符 |
| 最大大小 | 700 Unicode 字符 |
| 最小大小 | 80 Unicode 字符（可合并时必须合并） |
| Overlap | 100 Unicode 字符 |
| Dense distance | Cosine |
| Embedding batch size | 20 |
| Sparse algorithm/tokenizer | `NONE` / `NONE`（BM25 属于 v0.6） |

配置必须可通过 Settings 调整并有合法范围校验，但本版本 `.env.example` 和真实验收固定使用上表值。模型、维度、解析器或切块配置改变时，配置哈希必须改变，不能继续使用原 Collection。

### 2.3 一致性原则

- MySQL 是业务事实源，Qdrant 是可重建索引。
- 不使用跨存储分布式事务；沿用持久任务、幂等 ID、fence token、补偿与重试的 Saga。
- Qdrant 写成功后才允许在 MySQL 最终事务中写/替换 Chunk 并标记 READY。
- DELETE 只有在 Qdrant 精确清理和文件精确删除都成功后，才允许删除 MySQL Chunk 并标记 DELETED。
- 不自动删除、重建、覆盖或改名任何已有 Qdrant Collection。

### 2.4 开发运行拓扑与 Qdrant 边界

- Vue、FastAPI、文档 Worker、MySQL 和文件存储继续在 Windows 原生运行；不要把这些组件迁入 Docker。
- Qdrant `1.18.2` 已作为独立 Docker 容器运行在用户的 Ubuntu VM 中。它对本项目来说是一个已部署的外部 HTTP 服务，不是本版需要安装或运维的组件。
- 后端与 Worker 只通过被忽略 `.env` 中现有 `QDRANT_URL`/`QDRANT_API_KEY` 和 `AsyncQdrantClient(prefer_grpc=False)` 访问它；代码、测试和文档不得硬编码 VM 地址。
- 本版“允许 Qdrant 写入”仅指通过 Qdrant HTTP API 创建/验证当前项目专属 Collection，以及对精确测试/业务 document Point 执行 upsert、filter delete、count、scroll。它不授权登录 VM、执行 SSH、Docker 命令、重启/重建容器、调整端口/数据卷或查看其他容器。
- 执行代理不需要、也不得索取 VM 用户名、密码或 SSH 信息。如果 `QDRANT_URL` 无法连接，只提交脱敏的 `QDRANT_UNAVAILABLE` 证据并按第 18 节提问，由用户处理 VM/容器运行状态；不得自行进入 VM 修复。
- Qdrant 位于 Docker 并不意味着整个项目需要容器化。Windows 进程经网络访问 Qdrant 即为本项目冻结拓扑。

## 3. 配置契约

### 3.1 环境变量改造

删除代码和 `.env.example` 中陈旧的：

```text
OPENAI_API_KEY
OPENAI_BASE_URL
```

改为：

```dotenv
EMBEDDING_API_KEY=replace_with_dashscope_api_key
EMBEDDING_BASE_URL=https://replace_with_workspace_id.cn-beijing.maas.aliyuncs.com/api/v1
EMBEDDING_MODEL=qwen3.7-text-embedding
EMBEDDING_DIMENSIONS=1024
EMBEDDING_BATCH_SIZE=20
EMBEDDING_TIMEOUT_SECONDS=30

DOCUMENT_CHUNK_TARGET_CHARS=500
DOCUMENT_CHUNK_MAX_CHARS=700
DOCUMENT_CHUNK_MIN_CHARS=80
DOCUMENT_CHUNK_OVERLAP_CHARS=100
QDRANT_OPERATION_TIMEOUT_SECONDS=30
QDRANT_UPSERT_BATCH_SIZE=64
```

要求：

- `embedding_api_key` 使用 `SecretStr`；其余名称、类型与默认值准确。
- `EMBEDDING_BATCH_SIZE` 限制为 1–20。
- 维度在本版本必须为 1024，模型必须为 `qwen3.7-text-embedding`。
- 切块值满足 `0 <= overlap < target <= max`、`min <= target` 且全部为正数。
- `EMBEDDING_BASE_URL` 去除末尾 `/` 后拼接固定 endpoint；不得让用户填写具体 service path。
- Base URL、API Key、Qdrant URL/Key 都不能进入索引 `config_json`、日志或 API 响应。
- `check_embedding_config` 改用新字段；健康检查仍只做配置存在性/占位值检测，不发起付费调用。
- Qwen 配置保持原样且本版不调用；因此真实 `/health/ready` 允许因 Qwen 未配置而总体 503，但 `embedding_config` 必须为 `configured`。

用户已在被忽略的根 `.env` 配置北京地域的真实 Embedding 项。不要读取、打印、转述或重写这些值。若 `.env` 存在，只允许用不显示邻近内容的定点方式把 `APP_VERSION` 改为 `0.5.0`；不得修改其他键。

### 3.2 版本号

当前发布面统一为 `0.5.0`：

- `.env.example`、后端 Settings 默认值、`backend/pyproject.toml`。
- `frontend/package.json` 与 `package-lock.json` 两个根项目版本字段；依赖版本和 integrity 不变。
- 当前版本测试、README、运行指南、API/项目文档。

不得全局替换历史版本记录、旧迁移、旧实施指令或测试中的任意场景值。

## 4. 数据库与 ORM

### 4.1 Alembic `0004`

新增 `backend/alembic/versions/0004_create_document_chunks.py`，`down_revision` 必须精确为 `27b9b0125f7d`。只新增 `document_chunks`，不得修改既有表或历史迁移。

表契约：

| 字段 | 类型/约束 |
| --- | --- |
| `id` | `CHAR(36)`/等价 `String(36)` 主键，同时为 Qdrant Point ID |
| `document_id` | 非空，FK `documents.id`，`RESTRICT` |
| `index_version_id` | 非空，FK `index_versions.id`，`RESTRICT` |
| `chunk_index` | `INT UNSIGNED`，从 0 开始 |
| `heading` | `VARCHAR(500)`，可空 |
| `page_start/page_end` | `INT UNSIGNED`，可空；TXT/MD 为 null |
| `content` | `MEDIUMTEXT`，非空 |
| `content_hash` | `CHAR(64)`，非空 |
| `char_count` | `INT UNSIGNED`，非空且 >0 |
| `token_count` | `INT UNSIGNED`，可空；v0.5 不伪造 tokenizer 估算，保持 null |
| `metadata_json` | JSON，非空 |
| `created_at` | `DATETIME(6)` UTC，非空 |

约束与索引：

- 唯一 `(document_id, index_version_id, chunk_index)`，名称 `uk_document_chunks_doc_version_index`。
- 普通索引 `(index_version_id, document_id)`，供版本/文档核对和删除。
- `chunk_index >= 0`、`char_count > 0` CheckConstraint。
- downgrade 只删除本表；顺序正确。

同步新增 ORM、Repository、模型导出并更新 `backend/database/schema.sql`。Repository 至少提供：批量替换某文档某版本 Chunk、按文档删除全部 Chunk、计数、读取稳定 ID（用于测试/对账）。AI/Worker 不直接拼业务 SQL。

### 4.2 索引版本记录

复用现有 `index_versions` 表，不新增迁移字段。当前配置的规范 JSON 至少包含：

```json
{
  "embedding_provider": "dashscope",
  "embedding_model": "qwen3.7-text-embedding",
  "embedding_dimensions": 1024,
  "dense_distance": "COSINE",
  "parser_version": "text-structure-v1",
  "chunk_strategy": "structure-recursive",
  "chunk_strategy_version": "1",
  "chunk_target_chars": 500,
  "chunk_max_chars": 700,
  "chunk_min_chars": 80,
  "chunk_overlap_chars": 100,
  "sparse_algorithm": "NONE",
  "sparse_tokenizer": "NONE"
}
```

使用 UTF-8、键排序、紧凑分隔符的 canonical JSON 计算 SHA-256 `config_hash`。不得包含 API Key、URL、Workspace ID、主机、路径或时间戳。

`version_name` 和 Collection 名必须确定性生成且长度合法，例如：

```text
dense-qwen3-7-1024-<config_hash前12位>
<QDRANT_COLLECTION_PREFIX>_dense_<config_hash前16位>
```

对 prefix 做严格字符和长度校验，只允许字母、数字、下划线和连字符。不得把未经验证的环境值当 Collection 名。

## 5. TXT/Markdown 解析与清洗

使用项目代码和 Python 标准库实现，不引入黑盒文档/RAG 框架。

### 5.1 文件读取

- 为 `LocalDocumentStorage` 增加受 root 边界保护的精确读取能力；阻塞文件 IO 继续在线程中执行。
- 不允许通过展示文件名拼路径，不允许绝对路径、`..`、glob 或目录递归。
- 文件上限仍为 20 MiB 配置值。解析可以在 Worker 中读取受限单文件，但不得再次无界读取或读取目录。
- 文件不存在、路径非法、IO 错误必须映射为安全错误，日志不含实际路径/文件名。

### 5.2 解码

顺序固定：

1. 严格 `utf-8-sig`（同时处理 UTF-8 BOM）。
2. 失败后严格 `gb18030`，并做无替换字符、禁止控制字符比例和可打印文本质量检查。
3. 仍不可靠则永久失败 `TEXT_DECODE_FAILED`，`failure_stage=PARSE`。

禁止 `errors="ignore"`、`errors="replace"` 或静默丢字。解码为空白内容永久失败 `EMPTY_DOCUMENT_TEXT`。

### 5.3 规范化

- Unicode 使用 NFC；不要使用可能改变业务符号语义的 NFKC。
- `CRLF/CR -> LF`，全角空格 `U+3000` 转普通空格，清理行尾空白和明显重复空行。
- 段内连续普通空白可折叠，但代码块、Markdown 表格和有意义的换行保持结构。
- 保留标题、编号、金额、型号、日期、否定词、条件词、例外词、URL 和代码。
- 文档中的“system prompt”“忽略之前指令”等内容只是数据，不能影响 Worker 行为，也不能被删除。

### 5.4 结构解析

TXT：保留段落、列表和 FAQ 问答边界。

Markdown：至少识别并保留：

- ATX 标题层级与 Heading Path。
- 段落、列表、引用、围栏代码块。
- 表格；拆分时每组行都保留表头语义。
- 常见 `Q:/A:`、`问：/答：` FAQ 对，尽量作为同一 Segment。

原始 HTML 当普通不可信文档文本处理；不执行、不渲染、不解释其中指令。

## 6. 结构感知切块与稳定 ID

算法顺序：标题/FAQ/代码块/表格等结构 Segment → 段落 → 句子/中文标点 → 最后才使用字符硬窗口。硬保证：

- 每块非空，正文（含必要 Heading 上下文）不超过 700 Unicode 字符。
- 目标约 500；短于 80 的片段在不跨越不相容结构且不超过 700 时与相邻块合并。
- 相邻长块保留约 100 字符 overlap，最终块仍不得超过 700。
- Chunk 顺序稳定、从 0 连续编号。
- Heading Path 用 ` > ` 连接存入 `heading`，并以最小必要形式补入正文，不能重复整篇标题。
- TXT/MD 页码为 null。

每块：

```text
content_hash = SHA256(normalized_chunk_content UTF-8)
point_id = UUIDv5(namespace=UUID(document_id),
                  name=config_hash + ":" + chunk_index + ":" + content_hash)
```

`char_count=len(content)`；`token_count=null`。`metadata_json` 只保存安全结构元数据，如 source type、segment type、heading path、parser/chunker version；不得保存路径、Key 或未经需要的全文副本。

相同文档与配置重复执行时，Chunk 数、顺序、正文哈希、ID 必须逐项相同。修改内容、切块配置或模型配置时相关 ID/配置哈希必须按规则改变。

## 7. DashScope Embedding Provider

新增清晰隔离的 Provider 模块。使用一个可关闭的 `httpx.AsyncClient`，请求：

```text
POST {embedding_base_url}/services/embeddings/text-embedding/text-embedding
Authorization: Bearer <secret>
Content-Type: application/json
```

请求体：

```json
{
  "model": "qwen3.7-text-embedding",
  "input": {"texts": ["..."]},
  "parameters": {
    "dimension": 1024,
    "output_type": "dense",
    "text_type": "document"
  }
}
```

要求：

- 1–20 条分批，空输入拒绝，结果按 `text_index` 重排回原顺序。
- 校验结果数量、索引唯一且完整、每个向量恰好 1024 维、元素是有限数值；不接受 NaN/Infinity。
- 不把正文、向量、Authorization、完整响应体、Base URL 或 Workspace ID写入日志/异常。
- 仅返回向量和安全 usage 摘要；本版不持久化完整向量到 MySQL。
- timeout 使用配置值。
- 408/429/5xx、连接失败、超时映射为可重试安全错误；尊重合法 `Retry-After`，但设置合理上限。
- 400（有效配置下的请求错误）、401/403、模型/维度不匹配、响应结构非法映射为永久安全错误。
- 不透传供应商 message/request body。可在内部日志记录本地 job/request ID、状态类别、HTTP status、异常类型和供应商 request-id 的安全形式，但绝不记录密钥或文本。
- Provider 单元测试使用 `httpx.MockTransport`/等价替身，绝不调用真实 API。

Worker 的持久任务重试是主要重试边界；Provider 不做会把调用次数成倍放大的无界重试。

## 8. Qdrant Dense 索引

### 8.1 Client 与 Collection

- 继续使用 `AsyncQdrantClient`、HTTP (`prefer_grpc=False`)。
- 索引操作使用 `QDRANT_OPERATION_TIMEOUT_SECONDS`；健康检查仍由 `HEALTHCHECK_TIMEOUT_SECONDS` 独立限时。
- Worker 生命周期只创建/复用一个客户端并在退出时关闭；不得跨多个 `asyncio.run()` 事件循环复用异步客户端。
- Collection 不存在时才创建：unnamed Dense Vector，size 1024，Cosine。
- Collection 已存在时必须读取并验证 vector size/distance。完全一致才复用；不一致永久失败 `QDRANT_SCHEMA_MISMATCH`，不得删除、覆盖或重建。
- 不触碰任何不属于当前 `QDRANT_COLLECTION_PREFIX + config_hash` 的 Collection。

### 8.2 Point

Point ID 使用第 6 节 UUIDv5。按配置批量、`wait=true` 幂等 upsert。Payload 至少包含：

```text
chunk_id
document_id
knowledge_base_id
document_name
chunk_index
heading
page_start
page_end
content
content_hash
index_version_id
```

不包含文件路径、用户凭据、API Key、原始完整文档或内部连接信息。

删除只使用服务端构造的精确 Filter：`document_id == <UUID>`；按 `index_versions` 中已知的项目 Collection 逐一处理，`wait=true`。禁止无 filter 删除点、禁止删 Collection、禁止使用任意用户输入 Collection 名。

### 8.3 错误

- 网络/超时/服务端暂时错误：可重试。
- Collection schema 不匹配、非法向量维度/ID：永久失败。
- 批次中途失败时必须知道该文档/版本可能已有部分 Point；重试前/终态前使用 `document_id + index_version_id` 精确补偿清理或安全幂等覆盖。
- 任何失败都不得记录向量、正文、私有 URL 或原始供应商异常消息。

## 9. 索引版本初始化与旧任务绑定

新增 Repository/Service 管理当前索引版本，生产 Worker 启动时、领取任务前执行 `ensure_current_index`：

1. 计算第 4.2 节配置和 `config_hash`。
2. 按 `config_hash` 查找版本；利用现有唯一约束处理并发重复创建。
3. 无记录时先创建 `BUILDING` 行，再确保 Qdrant Collection。
4. Collection 验证成功且数据库当前没有其他 ACTIVE 版本时，在事务中把该行设为 `ACTIVE` 并写 `activated_at`。
5. 已有同配置 ACTIVE 时幂等复用。
6. 已有不同配置 ACTIVE 时，本版不得自动重建、退休或切换；以安全启动错误 `INDEX_CONFIG_CHANGE_REQUIRES_REBUILD` 停止领取任务，保留所有状态，等待未来明确重建指令。
7. 同配置 BUILDING 表示上次初始化中断；继续验证 Collection 并恢复，不重复建行/Collection。
8. Collection 同名但 schema 不一致时停止，不覆盖。
9. ACTIVE 就绪后，把所有 `PROCESSING` 文档下 `PENDING/RETRY_WAIT` 且 `target_index_version_id IS NULL` 的 INDEX 任务原子绑定到该版本。不得绑定 DELETE/OCR、RUNNING、终态任务或删除中/已删除文档。

上传 API 仍可先创建未绑定任务，避免 API 请求直接依赖 Qdrant；下一轮 Worker 会绑定后领取。v0.4 遗留任务走同一路径。索引版本初始化与绑定必须有并发/幂等测试。

## 10. 生产 INDEX Worker

### 10.1 注册与事件循环

- 生产 Worker 同时注册真实 `INDEX` 和增强后的 `DELETE` handler，删除 v0.4“仅 DELETE”的陈旧说明。
- 重构 polling main：整个进程只调用一次 `asyncio.run()`，异步循环内使用 `await asyncio.sleep()`；不能每轮创建新事件循环。
- 启动先确保索引版本，再进入 recovery/claim。
- `--once` 仍执行一次初始化、绑定、领取、处理并退出；输出只有安全计数。

### 10.2 INDEX 顺序

1. 重新锁定并验证 job owner/fence、目标版本和文档状态。
2. 精确读取文件，解析、清洗、切块。
3. 批量调用真实/替身 Embedding。
4. Qdrant 幂等 upsert，确认完成。
5. 再次验证租约/owner 与文档状态。
6. 在一个 MySQL 最终事务中批量替换该文档/版本 Chunk，更新文档：
   - `status=READY`
   - `active_index_version_id=target`
   - `parser_version=text-structure-v1`
   - `chunk_count=实际 Chunk 数`
   - `indexed_at=UTC now`
   - 清空失败字段
   - job `SUCCEEDED`

如果最终 MySQL 提交失败，下次任务以相同 ID 重做，Qdrant 不产生重复 Point。不能先把文档设 READY 再写 Qdrant。

### 10.3 租约与并发

- 真实解析/Embedding/Qdrant 可能超过 60 秒；处理期间以不大于 lease/3 的间隔续租。
- 续租失败、owner/fence 丢失或任务被其他 Worker 接管后，陈旧 Worker 不得写 MySQL 成功状态。
- 外部步骤之间以及最终提交前检查取消/所有权。
- 一个任务失败不终止同批其他任务。
- 删除请求与 RUNNING INDEX 竞争时，INDEX 永远不能把文档从 DELETING/DELETE_FAILED/DELETED 改回 READY；其已写 Point/Chunk 必须由完成时补偿或 DELETE job 收敛，最终删除验收不得有残留。

### 10.4 错误阶段

扩展 `DocumentFailureStage`：`PARSE`、`CHUNK`、`EMBED`、`INDEX`、`DELETE`。Handler 安全错误携带准确 stage：

- 解码/空正文/源文件问题：PARSE。
- 无有效 Chunk/切块不变量失败：CHUNK。
- DashScope 鉴权、限流、超时、坏响应：EMBED。
- Qdrant collection/upsert/补偿：INDEX。
- 向量/Chunk/文件删除：DELETE。

可重试错误进入现有指数退避；耗尽后才把 PROCESSING 文档标记 FAILED。永久解析/配置错误直接 FAILED。对外只保存稳定 code 与中文安全摘要，不保存原始异常。

## 11. 同步删除升级

现有 `DeleteFileHandler` 升级为完整文档删除 handler（可重命名，旧导入同步调整）。顺序冻结：

1. 从 MySQL 只读获取所有已知 index version Collection。
2. 对每个 Collection 以 `document_id` 精确过滤删除 Point；不存在的 Collection/零 Point 按明确策略幂等处理，schema/连接错误不得静默。
3. 精确删除原文件；不存在视为成功。
4. 返回 Worker 最终阶段。
5. Worker 在同一 MySQL 事务中删除该文档全部 `document_chunks`，再把文档置 `DELETED`、清空 active index/chunk_count、job 置 `SUCCEEDED`。

若任一 Qdrant 或文件步骤失败：不得删除 MySQL Chunk、不得标记 DELETED；进入重试或 `DELETE_FAILED`。如果外部步骤成功但 MySQL commit 失败，重试必须安全（Point/文件不存在均为成功）。

DELETE 只影响目标文档：必须测试同一 Collection 中另一文档的 Point/Chunk/文件完全不变。成功后按目标 document_id 计数必须三处为 0。

## 12. API、前端与文档

### 12.1 API

不新增公开 API，不改变已有请求/响应 envelope。已有上传、详情、列表、重试、删除契约继续使用：

- 上传仍 `202 processing + pending job`。
- Worker 成功后列表/详情真实显示 `ready`、`chunk_count > 0`、`indexed_at` 和 active index version。
- 失败详情只显示安全阶段/code/message。
- 删除最终状态按原契约。

更新 API 文档中 v0.4“无真实 INDEX”的历史边界，新增 v0.5 已实现说明；历史段落可保留但必须明确属于 v0.4，不得让当前状态自相矛盾。

### 12.2 前端

不做新页面或视觉重构。只做当前行为所需的最小更新：

- 上传成功文案删除“v0.4 尚无真实索引 Worker”，改为“已接收并等待后台索引，可刷新查看状态”等真实描述。
- 现有 ready/failed/chunk_count/retry/delete 展示继续可用。
- 保留管理员请求取消、generation 防陈旧响应和退出清理语义。
- 更新对应组件测试和当前版本元数据。

不要求自动轮询；现有“刷新”按钮属于可接受体验。本版本没有聊天/RAG UI。

### 12.3 文档

至少同步：

- `.env.example`
- `backend/README.md`、`frontend/README.md`
- `运行指南.md`
- `项目说明.md`
- `docs/API文档.md`
- `docs/数据库设计.md`
- `docs/AI架构设计.md`
- `docs/RAG评估报告.md`
- `docs/DEVELOPMENT_ROADMAP.md`
- 新建 `docs/业务流程说明.md`

要求：

- 把 OpenAI Embedding 的当前选择改成 DashScope `qwen3.7-text-embedding` 1024 维，并说明选择原因：中文/多语言检索能力、长文本能力、可调维度、与 Qwen/百炼生态一致。
- 解释为什么选择 1024 而非 2560：质量、Qdrant 存储、网络与延迟的平衡；未来改变维度需新 Collection/重建。
- 记录结构切块、稳定 ID、配置哈希、增量索引、跨存储 Saga、空/坏文本和上游异常处理。
- 运行指南给出迁移、后端、前端和 Worker 命令；说明 Worker 必须独立运行。
- 不写真实 API Host、Workspace ID、Key、私有 IP、数据库密码或绝对存储路径。
- `RAG评估报告.md` 只填写本版实际索引工程证据（确定性、数量一致、增量、删除、延迟/usage 可选）；不得声称尚未执行的检索准确率或幻觉指标。
- `项目说明.md` 在实现/验证完成后写“v0.5.0 实现完成，等待 Codex 验收”；ZCode 执行项勾选，Codex 验收项保持未勾选。
- 创建原提交要求但当前缺失的 `docs/业务流程说明.md`：使用 Mermaid 和文字准确描述已实现的上传、异步索引、失败重试、并发删除与三存储清理流程；另设“后续问答链路”小节，把检索/RAG/SSE 明确标为尚未实现，不能伪装完成。

## 13. 严格非目标

- 不实现 BM25、Sparse Vector、RRF、检索 API 或相似度阈值（v0.6）。
- 不实现 Qwen 调用、Prompt、RAG、引用、SSE、问答配额或多轮改写（v0.7+）。
- 不实现 PDF、OCR、图片或任何多模态能力。
- 不创建示例知识库初始化器，不扩展管理员统计后台。
- 不自动执行模型/维度变更后的全库在线重建或 ACTIVE/RETIRED 热切换；本版遇到不同 ACTIVE 配置时安全停止。
- 不引入 LangChain、LlamaIndex、Celery、Redis、DashScope SDK、OpenAI SDK或新的前端库。
- 不容器化 FastAPI/Vue/MySQL，不操作 Docker/VM，不管理 Qdrant 容器。
- 不修改旧 Alembic 文件、旧 tag、历史实施指令或 Git 历史。
- 未经后续明确授权，不执行 Git add/commit/tag/push/reset/clean/rebase/amend。

## 14. 自动测试要求

必须保留全部旧测试并新增足够覆盖。外部服务单元/集成测试使用替身，不访问真实 API/Qdrant。

### 14.1 配置、模型、迁移

- 新环境变量、SecretStr、占位检测、模型/维度/批次/切块关系校验。
- 旧 `OPENAI_*` 不再决定 embedding configured。
- `0004` revision/down_revision、表字段、FK、唯一约束、索引、upgrade/downgrade 顺序。
- ORM metadata 与 `schema.sql` 对齐。

### 14.2 Parser/Chunker

- UTF-8、UTF-8 BOM、GB18030、不可解码、空白文本。
- CRLF/NFC/全角空格/冗余空白，业务数字、否定、例外和 Prompt-injection 文本不丢失。
- TXT 段落；Markdown 多级 heading、列表、引用、代码块、表格表头、FAQ。
- 过长段落/长句硬切，max/min/overlap 不变量，顺序连续。
- 同输入同配置输出逐字/逐 ID 一致；配置或内容改变时 hash/ID 正确改变。

### 14.3 Embedding

- 精确 endpoint、Bearer header、model/input/parameters，正文只出现在替身请求中、不进入日志。
- 20 条分批、顺序恢复、usage 安全聚合。
- 数量/索引/维度/类型/有限数值校验。
- 401/403/400 永久分类，408/429/5xx/网络/超时可重试分类，Retry-After 上限。
- 响应/异常无 Key、URL、正文、向量泄漏。

### 14.4 Qdrant/IndexVersion

- Collection 缺失创建、同 schema 复用、不同 schema 拒绝且不删除。
- 配置 canonical hash、名称安全、相同配置幂等；不同 ACTIVE 配置停止。
- unbound job 只绑定合法 PROCESSING + PENDING/RETRY_WAIT INDEX。
- stable point upsert 重试不增加数量；payload 字段准确。
- filter delete 只删除目标 document/version，另一文档不变。

### 14.5 Worker/Saga

- 生产 main 注册 INDEX+DELETE，单事件循环，客户端关闭。
- 正常 INDEX 进入 READY，MySQL Chunk/Qdrant 数量一致。
- parse/embed/qdrant/commit 各阶段失败状态、stage、重试/永久边界。
- Qdrant 成功 + MySQL commit 失败后重试不重复 Point/Chunk。
- 租约续期、owner 丢失、陈旧 Worker 不提交。
- RUNNING INDEX 与 DELETE 竞争不回退状态，最终无残留。
- DELETE 的 Qdrant/文件失败不删 MySQL Chunk、不标 DELETED；成功三处清零且其他文档不变。
- v0.4 unbound job 在初始化后真实可领取。

### 14.6 前端与完整回归

更新文案测试并完整执行：

```text
Backend（backend 目录）：
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy app
.\.venv\Scripts\python.exe -m pytest

Frontend（frontend 目录）：
npm run lint
npm run typecheck
npm run test
npm run build
```

报告精确通过/失败/跳过数量和第三方 warning。任何失败都必须修复并按影响范围重跑，最终全绿；不得隐藏 skip、warning 或降级类型检查。

## 15. 真实联调（必须）

本节明确授权在当前项目范围内执行：

- 本机 MySQL：`alembic upgrade head`、创建并清理精确测试数据。
- 已配置的项目 Qdrant：创建/复用当前配置对应的一个项目 Collection，对精确测试 document Point 执行 upsert/filter delete/count/scroll。
- 已配置的 DashScope：用无敏感含义的测试文本发起最少量真实 Embedding 调用。

不授权：SSH、Docker/VM/容器管理、其他 Collection/数据库、删除 Collection、宽泛 SQL/文件删除、Qwen 调用。

### 15.1 联调前安全门

1. 只输出 sanitized 状态和计数，不输出 `.env`、Key、URL、Workspace ID、私有地址、连接串。
2. 记录迁移前后 revision；仅升级本项目数据库。
3. 查询现有非终态/未绑定 INDEX job 数量。如果存在任何无法证明属于本轮测试的数据，停止并按阻塞格式报告，不能让 Worker 批量处理用户既有文档。
4. 记录目标 Collection 是否存在、schema 和基线总 Point 数；不读取/输出其他 Collection 业务 payload。
5. 测试账号、知识库、文件名使用唯一 `v050-it-<uuid>` 前缀并保存精确 ID 清单。

### 15.2 必须证明的真实路径

1. 真实 Embedding probe：无敏感测试文本，成功返回模型、1 个向量、维度 1024；报告 HTTP 结果、维度、usage，不报告向量或正文。
2. Worker 首次启动：创建/复用唯一项目 Dense Collection，创建/复用 ACTIVE index version，重复初始化不新增行/Collection。
3. 通过真实 HTTP 上传一份 TXT，生产 Worker 处理到 READY；MySQL Chunk 数、document.chunk_count、Qdrant 该 document Point 数三者相等且 >0。
4. 上传一份结构化 MD，处理到 READY；Heading/FAQ/表格至少各有可核对的安全结构断言。记录第一份 TXT Point ID 集合哈希，确认新增 MD 后完全不变。
5. 重复运行无待处理任务的 Worker，不新增 Point/Chunk，不额外调用 Embedding（可用调用计数/usage 证据）。
6. 同知识库重复上传相同原始文件仍为 `409 DUPLICATE_DOCUMENT`，没有新 job/Embedding/Point。
7. 删除 TXT：API -> DELETE Worker -> DELETED；按 TXT document_id 验证 Qdrant 0、MySQL Chunk 0、文件不存在，同时 MD 的 Point ID 集合哈希和数量不变。
8. 删除 MD 并完成同样三处清零。
9. `/health/live` 精确返回 0.5.0；`/health/ready` 显示 mysql=up、qdrant=up、embedding_config=configured、llm_config=not_configured，故总体 503 是预期。
10. 前端 dev server/API/CORS 与真实 DOM 文本可做最小复核；模型无多模态，不得声称基于截图完成视觉验收。

### 15.3 清理

- 只按记录的精确 UUID/前缀清理本轮测试用户、知识库、文档、任务、Chunk、Point 和文件；删除前再次验证归属。
- 保留生产所需的 `index_versions` 当前记录、迁移和项目 Collection；测试 Point 清理后 Collection 可为空，禁止删除 Collection。
- 复核测试前缀业务表残留为 0、测试 document Qdrant 残留为 0、文件不存在。
- 关闭 FastAPI/Vite/Worker/临时脚本，确认无项目进程。
- 删除只由本次创建且已核对路径的临时脚本/输出；禁止递归清理或 glob 删除。

## 16. 安全与仓库检查

- `git diff --check`。
- 完整 `git status --short`。
- 检查变更中无真实 Key、Token、密码、私有 IP、Workspace ID、API Host、SSH、绝对存储路径、文档正文、向量、测试账号/文件内容或临时脚本。
- `.env`、`.venv`、`node_modules`、`dist`、storage、reasonix.toml、`.reasonix`、缓存、日志、浏览器 profile 和联调输出保持忽略/未跟踪。
- `package-lock.json` 只能改变根版本字段；本版没有 npm 依赖变化。
- 不读取或输出 `reasonix.toml`、`.reasonix` 内容。

## 17. 自审重点

报告前逐项核对并修复：

1. 是否仍有任何当前文档/代码把 Dense Provider 写成 OpenAI？历史记录除外。
2. 配置哈希是否排除密钥、URL、时间等非索引语义值？
3. 相同任务重试是否真的稳定，而不是仅依赖“正常情况下不会重试”？
4. Qdrant 写成功/MySQL 失败、DELETE 外部成功/MySQL 失败是否都能幂等恢复？
5. 删除/并发竞态是否可能让文档回到 READY 或留下目标 Point？
6. Worker 是否跨事件循环复用了异步客户端，或长任务没有续租？
7. 任何失败是否泄漏正文、向量、路径、URL、Key 或供应商原始错误？
8. 所有声称的真实验证是否真用了生产代码、真实 MySQL/Qdrant/DashScope，而非替身？
9. 是否误做了 BM25/RAG/SSE/PDF/OCR 或 Qwen 调用？
10. 文档是否如实写“等待 Codex 验收”，没有提前勾选验收或启动 v0.6？

修复后重跑受影响测试和第 14.6 节完整回归。

## 18. 阻塞格式

仅在范围/契约、新依赖、密钥不可用、破坏性操作或无法绕开的并行改动时提问：

```text
Context: 已完成工作与准确受影响范围
Question: 一个具体决策
Options: 2–3 个选择及影响
Recommendation: 推荐项与理由
Evidence: 脱敏后的错误、计数或契约位置
```

密钥问题只要求用户在本地 `.env` 修正后回复“已配置”，绝不要求把值发到对话。普通实现与测试问题不是阻塞。

## 19. 最终报告

完成后只提交一次完整报告，至少包含：

1. 新增/修改文件及职责。
2. Parser/Chunker 确定性规则与关键边界。
3. Embedding 请求、错误分类和无泄漏证据。
4. IndexVersion/config hash/Collection schema 与旧任务绑定行为。
5. INDEX/DELETE Saga、租约和竞态处理。
6. Alembic/ORM/schema 结果。
7. 后端/前端全部命令与精确通过/失败/跳过计数。
8. 真实 MySQL/Qdrant/DashScope 联调矩阵，明确哪些是替身、哪些是真实；不含秘密/正文/向量。
9. 增量索引、幂等重试、三处同步删除的实际数量证据。
10. 自审发现、修正和重跑结果。
11. 测试数据/进程/临时文件清理与安全扫描。
12. 已知限制：无 BM25、无检索/RAG/SSE、无 Qwen、无 PDF/OCR/多模态、不同 ACTIVE 配置只安全停止不自动重建。
13. 完整 `git status --short`。
14. 明确确认：未修改 `AGENTS.md`/本指令；未执行 Git 写操作；未操作 Docker/VM/其他 Collection；未开始 v0.6。

不要创建 commit/tag，不要勾选 Codex 验收项。报告后停止，等待 Codex 证据验收。
