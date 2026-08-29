# Implementation Instruction — v0.6.0

> Version: `v0.6.0`
>
> Theme: Qdrant BM25 sparse indexing, controlled hybrid-index rebuild, Dense/BM25 retrieval, and observable application-level RRF
>
> Repository: `D:\wendang\ChatGPT\ai-customer-service`
>
> Baseline: annotated tag `v0.5.0`, commit `b4c49317ce7bd67707b797b830b980396c1dd1d6`
>
> This is a frozen Codex specification for direct implementation by ZCode + DeepSeek.

## 0. 执行方式与基线

先完整阅读根目录 `AGENTS.md` 和本文件，再直接执行。不要逐段请求设计确认；只用简短内部清单管理工作。普通编码、依赖使用、测试失败、类型问题、调试、自审和修复都由执行代理处理。只有第 17 节定义的真实阻塞才询问用户。

不得使用 Superpowers、Goal Mode、子代理、项目 Memory 或额外规划工作流。本版继续由 ZCode + DeepSeek 直接执行。

每次命令显式指定规范仓库目录。开始时只执行只读检查：

```text
git -C D:\wendang\ChatGPT\ai-customer-service status --short
git -C D:\wendang\ChatGPT\ai-customer-service branch --show-current
git -C D:\wendang\ChatGPT\ai-customer-service rev-parse HEAD
git -C D:\wendang\ChatGPT\ai-customer-service tag --points-at HEAD
git -C D:\wendang\ChatGPT\ai-customer-service check-ignore -v .env reasonix.toml
```

预期：

- 分支 `main`。
- HEAD 为 `b4c49317ce7bd67707b797b830b980396c1dd1d6`，HEAD 上有 annotated tag `v0.5.0`。
- `.env` 与 `reasonix.toml` 被精确忽略。
- 工作区只有 Codex 本轮产生的三项变化：

```text
 M AGENTS.md
 M docs/DEVELOPMENT_ROADMAP.md
?? docs/instructions/IMPLEMENTATION_v0.6.0.md
```

如出现其他变化，保留现场并按第 17 节报告；不得覆盖、移动、格式化或清理。`AGENTS.md` 与本文件是 Codex 冻结输入，执行代理不得修改。

## 1. 版本目标

把 v0.5 的 Dense-only 入库能力升级为可用于后续 RAG 的混合检索底座：

```text
现有 v0.5 ACTIVE Dense 索引（继续可用）
  -> 创建新的 BUILDING 混合集合
  -> 为活动文档写入 named Dense + named BM25 Sparse
  -> 对账 MySQL Chunk 与 Qdrant Point
  -> 全部成功后原子切换 ACTIVE，旧版本 RETIRED 但不删除

用户问题
  -> DashScope query-role Dense Embedding
  -> Dense 与 BM25 两路 Qdrant 召回
  -> 应用层稳定排序、RRF 融合、精确去重
  -> 带完整两路分数/排名的内部 RetrievalResult
```

完成后必须满足：

1. Qdrant 混合集合同时包含名为 `dense` 的 1024 维 Cosine 向量和名为 `bm25`、启用 IDF 的 Sparse Vector。
2. BM25 使用 Qdrant 原生 `qdrant/bm25`，中文/混合文本使用 `multilingual` tokenizer；不增加 FastEmbed、Jieba、Elasticsearch 或另一套检索服务。
3. v0.5 Dense-only Collection 不被原地改造、删除、清空、改名或覆盖；旧 ACTIVE 在新版本完整构建前持续有效。
4. 重建中断或任一文档失败时，新版本保持 BUILDING，旧版本继续 ACTIVE；不能出现两个 ACTIVE。
5. 混合版本完全就绪后，在单个 MySQL 事务内把旧版本置 RETIRED、新版本置 ACTIVE，并切换已完成文档的 `active_index_version_id`。
6. 查询 Dense 使用 `text_type=query`；文档 Dense 继续使用 `text_type=document`，两者不得混用。
7. Dense/BM25 分支都按同一个服务端知识库与活动索引过滤，并保存原始分数、1-based 排名、RRF 分数、融合排名和精确去重原因。
8. RRF 只用于排名，绝不能当相似度、可信度或“是否有答案”的阈值。
9. 任一路依赖失败必须返回安全的依赖错误，不能静默降级成空结果或只用另一路伪装成功。
10. 本版不新增公开检索接口、不调用 Qwen、不生成回答、不实现 SSE 或证据门控。

## 2. 冻结技术决策

### 2.1 Qdrant 与版本能力

- 开发环境继续使用 Ubuntu VM 中既有的独立 Qdrant `1.18.2` Docker 服务；Windows 后端/Worker 仅通过 `.env` 中的 HTTP 地址访问。
- 使用现有 `qdrant-client==1.19.0`、`AsyncQdrantClient(prefer_grpc=False, cloud_inference=False)`。
- Qdrant `qdrant/bm25` 原生透传要求服务端至少 `1.15.3`。初始化混合集合前用安全、只读的版本能力检查验证；低于该版本时以 `QDRANT_BM25_UNSUPPORTED` 停止，不安装本地模型兜底。
- 当前服务端 `1.18.2` 尚不支持 `1.19.0` 才加入的 per-tenant IDF corpus 参数。本版使用 Collection/shard 级 IDF 统计，同时用严格 `knowledge_base_id` Filter 保证结果隔离；不得擅自发送服务端不支持的 `search_params.idf`，也不得为此升级容器。该限制必须如实写入文档。
- 不 SSH、不执行 Docker 命令、不重启/重建容器、不修改端口或数据卷、不查看其他容器。
- 不新增 Python 或 npm 依赖；如现有依赖确实无法满足，必须先按阻塞格式申请。

官方实现依据：

- `https://qdrant.tech/documentation/search/text-search/full-text-search/`
- `https://qdrant.tech/documentation/manage-data/indexing/#idf-modifier`
- `https://qdrant.tech/documentation/search/text-search/hybrid-search/`
- `https://help.aliyun.com/zh/model-studio/text-embedding-synchronous-api`

### 2.2 混合集合 Schema

新集合使用确定性新名称：

```text
<QDRANT_COLLECTION_PREFIX>_hybrid_<index_config_hash前16位>
```

Schema 冻结为：

```text
vectors_config:
  dense:
    size: 1024
    distance: COSINE

sparse_vectors_config:
  bm25:
    modifier: IDF
```

要求：

- Dense 从 v0.5 的 unnamed vector 改为 named vector `dense`，只能发生在新集合。
- Sparse vector 名固定为 `bm25`。
- Collection 不存在时创建；已存在时同时严格验证 Dense 名称/维度/距离与 Sparse 名称/IDF。缺项或不一致均为永久 `QDRANT_SCHEMA_MISMATCH`，不得原地修补。
- 不创建无关 payload index，不调 HNSW/quantization/replication 等参数。
- 创建并验证本版查询/删除必需的三个 Keyword Payload Index：`knowledge_base_id`、`index_version_id`、`document_id`。缺失时只允许幂等创建这三个精确索引；类型不一致时安全失败。不得为正文创建全文 Payload Index。
- Point Payload 沿用 v0.5 安全字段；Point ID 继续由新 index config hash 参与 UUIDv5，因此新旧版本 ID 不混用。

### 2.3 BM25 文本处理

文档入库和查询必须使用同一配置：

```json
{
  "model": "qdrant/bm25",
  "options": {
    "tokenizer": "multilingual",
    "lowercase": true,
    "ascii_folding": false,
    "stemmer": {"type": "none"},
    "stopwords": {"languages": [], "custom": []},
    "k": 1.2,
    "b": 0.75,
    "avg_len": 256
  }
}
```

选择理由：`multilingual` 处理中文及中英混合文本；禁用 stemming 和 stopword 删除以保留型号、数字、否定词、条件词与例外词；IDF 由 Qdrant Collection 统计并在查询时应用。不得用 Python `hash()` 生成词项 ID，不自行复制一套近似 BM25 公式，不使用 DashScope Sparse 输出替代本版冻结方案。

上述 Sparse 参数属于索引语义，必须进入 index config canonical JSON 和 hash；任何变化都需要新索引版本和新 Collection。

### 2.4 Dense 查询角色

扩展现有 DashScope Provider，职责明确分离：

- `embed_documents`/现有文档批量路径：`text_type=document`。
- `embed_query`：只接收一个非空查询，`text_type=query`、`output_type=dense`、维度 1024。
- 查询指令冻结为英文：`Given a customer service question, retrieve relevant enterprise knowledge base passages.`
- `instruct` 只在 query 请求发送，并进入 retrieval config，不进入 index config。
- 继续校验数量、顺序、维度、有限数值及安全 usage；继续禁止正文、查询、向量、Key、Base URL、完整响应体进入日志或异常。
- Provider 不做无界重试；调用失败沿用安全的 retryable/permanent 分类。

### 2.5 RRF 与初始参数

本版冻结可运行基线：

| 参数 | 值 |
| --- | ---: |
| Dense Top-K | 20 |
| BM25 Top-K | 20 |
| Fused Top-K | 12 |
| RRF k | 60 |
| Dense weight | 1.0 |
| BM25 weight | 1.0 |

公式使用 1-based rank：

```text
rrf(chunk) = dense_weight / (rrf_k + dense_rank)
           + bm25_weight / (rrf_k + bm25_rank)
```

缺失分支不贡献该项。禁止直接相加/归一化 Dense 与 BM25 原始分数。并列时按下面顺序稳定决胜：

1. RRF 分数降序。
2. 同时出现在两路的候选优先。
3. 最佳分支排名升序。
4. `chunk_id` 字典序升序。

这些参数组成 canonical retrieval config，并生成 `hybrid-rrf-<SHA256前12位>` 形式的 `retrieval_config_version`。检索参数变化不触发向量重建，但必须产生新的 retrieval config version。`FINAL_EVIDENCE_TOP_K`、Dense 门槛、Lexical Coverage 与空检索门控属于 v0.7，不在本版使用。

## 3. 配置与版本号

### 3.1 Settings 与 `.env.example`

保留现有 Embedding/Qdrant 配置，新增或正式接入：

```dotenv
QDRANT_BM25_MODEL=qdrant/bm25
QDRANT_BM25_TOKENIZER=multilingual
QDRANT_BM25_K=1.2
QDRANT_BM25_B=0.75
QDRANT_BM25_AVG_LEN=256

EMBEDDING_QUERY_INSTRUCT=Given a customer service question, retrieve relevant enterprise knowledge base passages.
DENSE_TOP_K=20
BM25_TOP_K=20
FUSED_TOP_K=12
RRF_K=60
```

校验要求：

- model/tokenizer 本版分别严格冻结为 `qdrant/bm25`、`multilingual`。
- `k > 0`、`0 <= b <= 1`、`avg_len > 0`。
- Top-K 均为正数且设置合理上限 100；`FUSED_TOP_K <= DENSE_TOP_K + BM25_TOP_K`。
- `RRF_K > 0`。
- query instruct 去除首尾空白后非空，并设置合理长度上限；不得含密钥或环境地址。
- v0.5 已存在但未进入 Settings 的相关 `.env.example` 参数应正式接入，不能维护两套来源。

本地 `.env` 只允许不显示邻近内容地定点更新 `APP_VERSION=0.6.0`。BM25 和检索项可依赖代码默认值，不要求用户提前手工填写；不得读取、展示或重写 `.env` 其他键。

### 3.2 版本面

统一当前发布版本为 `0.6.0`：

- `.env.example`、Settings 默认值、`backend/pyproject.toml`。
- `frontend/package.json` 与 `package-lock.json` 两个根版本字段；依赖/integrity 不变。
- 当前测试、README、运行指南、API/架构/项目文档。

不得全局替换历史版本、旧迁移、旧实施指令或场景 fixture 中的历史值。

## 4. IndexConfig 与可恢复混合重建

### 4.1 新 IndexConfig

索引 canonical JSON 在 v0.5 Dense/Parser/Chunk 配置上改为并补充：

```json
{
  "dense_vector_name": "dense",
  "sparse_vector_name": "bm25",
  "sparse_algorithm": "QDRANT_BM25",
  "sparse_model": "qdrant/bm25",
  "sparse_tokenizer": "multilingual",
  "sparse_lowercase": true,
  "sparse_ascii_folding": false,
  "sparse_stemmer": "NONE",
  "sparse_stopwords": "NONE",
  "bm25_k": 1.2,
  "bm25_b": 0.75,
  "bm25_avg_len": 256
}
```

其余 Embedding/Parser/Chunk 字段保持 v0.5 值。`version_name` 使用 `hybrid-qwen3-7-bm25-<hash前12位>`。继续排除 Key、URL、Workspace ID、主机、路径、时间和检索 Top-K/RRF 参数。

### 4.2 不新增数据库迁移

现有 `index_versions`、`document_jobs`、`document_chunks`、`documents.active_index_version_id` 已能表达本版状态；不得创建空的 `0005`，不得修改历史 Alembic。Alembic head 继续是 `0004_create_document_chunks`。

需要扩展 Repository/Service，但 AI 模块仍不得直接拼业务 SQL。

### 4.3 重建状态机

当当前配置已有 ACTIVE 版本时，幂等复用并正常运行。只有下面的 v0.5 → v0.6 升级被允许自动进入重建：旧 ACTIVE 的 Dense 模型/维度、Parser 与 Chunk 配置均与当前相同，且旧 sparse algorithm/tokenizer 为 `NONE/NONE`。其他配置差异仍返回 `INDEX_CONFIG_CHANGE_REQUIRES_REBUILD`，不能猜测迁移。

允许的升级流程：

1. 保持旧 Dense 版本 ACTIVE。
2. 查找或创建当前 hybrid config 对应的 BUILDING `index_versions` 行。
3. 创建/验证新的 hybrid Collection。
4. 为每个当前 `READY` 且尚未拥有 target version Chunk 的文档创建一个目标版本 INDEX job：
   - operation 仍为 `INDEX`，不扩展枚举。
   - idempotency key 确定性包含 target version id 与 document id。
   - 相同文档/目标版本不得重复建 job。
   - 文档继续 `READY` 并继续指向旧 ACTIVE，重建期间可用。
5. 在领取任务前完成旧任务收敛：
   - 先用现有恢复逻辑把租约已过期的旧 RUNNING job 恢复到安全状态。
   - 若旧 ACTIVE 版本仍有租约未过期的 RUNNING INDEX job，以 `INDEX_REBUILD_WORKER_CONFLICT` 停止迁移，不能与旧 Worker 并行改写。
   - 把合法 `PROCESSING + PENDING/RETRY_WAIT` 且 target 为 null 或旧 ACTIVE 的 INDEX job 原子改绑到 BUILDING hybrid；不得改绑 RUNNING、终态、DELETE/OCR 或删除中/已删除文档。
   - 相同文档已有 hybrid target job 时不得再改绑/新建第二个活动 job。
6. Worker 可处理 target BUILDING 的 INDEX：
   - 对原 `READY` 文档，成功后写入 target version Chunk、job `SUCCEEDED`，但不提前更改文档状态、active version、旧 chunk_count 或旧 indexed_at。
   - 对原 `PROCESSING` 文档，成功后写入 target Chunk、job `SUCCEEDED`，在 hybrid 激活前仍保持 PROCESSING，不提前伪造 READY。
   - 失败的旧 READY 文档继续由旧索引服务；失败 job 阻止切换。PROCESSING 文档沿用安全失败语义。
7. Worker 每轮在安全位置尝试 `try_activate_building`，零文档时允许立即激活。

### 4.4 激活前对账与原子切换

激活必须同时满足：

- target version Collection schema 完全匹配。
- target version 不存在 PENDING/RUNNING/RETRY_WAIT/FAILED INDEX job。
- 旧 ACTIVE 不存在仍未收敛的 PENDING/RUNNING/RETRY_WAIT INDEX job；旧终态 job 不阻塞。
- 每个当前 READY 文档都存在 target version Chunk；删除中/已删除/失败文档不要求参与。
- 每个已成功 target INDEX 的 PROCESSING 文档存在 target Chunk。
- MySQL target version Chunk 总数与 Qdrant `index_version_id == target` 的精确 Point 总数一致；数量可以为 0（空库）。
- 不存在相同配置的另一 ACTIVE/BUILDING 冲突。

随后在一个 MySQL 事务中锁定相关版本、文档和任务并重新检查关键条件，然后：

1. 旧 ACTIVE → RETIRED。
2. target BUILDING → ACTIVE，写 `activated_at`。
3. 对具有 target Chunk 且仍为 READY/PROCESSING 的文档，更新 `active_index_version_id`、准确 `chunk_count`、`indexed_at`；PROCESSING 成功文档此时才变 READY。
4. 删除/删除失败/已删除文档绝不被切回 READY。

如果事务、对账或所有权条件变化，整个切换回滚；旧 ACTIVE 保持。任何时刻最多一个 ACTIVE。旧 `index_versions`、旧 MySQL Chunk 和旧 Qdrant Collection 均保留用于回退与删除 fan-out，本版不自动清理。

为运维恢复提供本地索引 CLI（沿用现有 CLI 风格）：

- `python -m app.cli.indexes status`：只读输出版本状态和安全计数，不输出 Collection 地址、文档名或正文。
- `python -m app.cli.indexes retry-failed --version-id <UUID>`：只允许精确 BUILDING hybrid version，把属于该目标且当前 FAILED、文档未进入删除状态的 INDEX job 受控重置为 PENDING；清空租约/安全错误并重置 attempts。不得影响 DELETE/OCR、其他版本或其他状态。参数错误时不写入。

CLI 必须有自动测试；真实联调正常成功时不必故意制造失败后调用写命令。

## 5. 混合 Point 入库

扩展生产 INDEX handler，使每个 Point 一次 upsert 同时写：

```text
vector["dense"] = 1024 维 DashScope document-role vector
vector["bm25"]  = Qdrant Document(text=chunk.content,
                                  model="qdrant/bm25",
                                  options=<冻结 BM25 options>)
payload          = v0.5 安全 payload
```

要求：

- Dense 仍通过 DashScope 生成；BM25 不调用 DashScope，也不把 sparse 权重存 MySQL。
- 原始 Chunk 正文已是 Qdrant Payload，本版允许同一正文作为 Qdrant BM25 Document 输入，但不得进入日志/报告。
- 文档与查询的 BM25 options 必须由同一不可变构造函数生成，防止配置漂移。
- 批量 upsert `wait=true`、稳定 Point ID、续租心跳、失败补偿和删除竞态沿用 v0.5。
- 重试前按精确 `document_id + index_version_id` 清理或幂等覆盖目标版本 Point；不得误删旧 ACTIVE 点。
- Qdrant 过滤删除辅助函数升级为同时支持精确 `document_id` 与可选 `index_version_id`；调用方不得传任意用户构造 Filter。
- DELETE 继续遍历所有已知项目 Collection 并按 document_id 删除，再删全部 MySQL Chunk/文件；因此新旧版本都能收敛。

## 6. HybridRetriever 契约

### 6.1 模块边界

在 `backend/app/ai/retrieval/` 建立明确模块，建议职责：

```text
models.py            # branch hit、fused candidate、diagnostics
config.py            # retrieval canonical config/version
rrf.py               # 纯函数融合与精确去重
hybrid_retriever.py  # query embedding、过滤、并行召回、错误边界
```

具体文件可按现有风格微调，但职责必须清楚：

- Provider 负责供应商/API/Qdrant 调用。
- Retriever 负责编排。
- RRF 是无 IO 纯函数。
- Repository 解析当前 ACTIVE index version 和活动知识库，不允许 Retriever 拼 SQL。
- 本版只接受由服务端传入的一个已验证 `ACTIVE` knowledge base id。不得实现自动路由，也不得让浏览器直接传知识库进入未来问答接口。

### 6.2 两路召回

调用流程：

1. 去除查询首尾空白；空查询受控拒绝。查询只在内存中使用，不写日志。
2. Repository 解析唯一 ACTIVE hybrid index version；不是 hybrid/无 ACTIVE 时返回安全依赖错误。
3. 验证目标 knowledge base 为 ACTIVE。
4. DashScope `embed_query` 生成 1024 维 query vector。
5. 使用相同精确 Filter：
   - `knowledge_base_id == trusted_id`
   - `index_version_id == active_version_id`
6. 在同一事件循环中并发执行：
   - named vector `dense`，limit=`DENSE_TOP_K`。
   - named sparse vector `bm25`，query 为 `qdrant/bm25` Document 与冻结 options，limit=`BM25_TOP_K`。
7. 两路都只请求白名单 Payload 字段、`with_vectors=false`。
8. 任一分支失败时取消并等待仍在运行的同级任务，返回安全 `RETRIEVAL_DEPENDENCY_UNAVAILABLE`；不能遗留后台任务。

Query Embedding 可以先完成再并发发起两个 Qdrant 搜索；“并行召回”指两路 Qdrant 查询并发，不要求把依赖 query vector 的 Dense 搜索提前伪并行。

### 6.3 分支规范化与 Payload 验证

每路结果先按 `score DESC, chunk_id ASC` 得到稳定 1-based rank。每个候选必须校验：

- point id 与 payload `chunk_id` 一致且是合法 UUID。
- `document_id`、`knowledge_base_id`、`index_version_id` 与请求过滤一致。
- `chunk_index`、`content_hash`、`content` 等必需字段类型正确。
- 不能返回路径、凭据、向量或任意额外内部字段。

发现缺失/跨库/跨版本/类型非法 Payload 时返回 `RETRIEVAL_INDEX_CORRUPT`，不得静默丢弃后假装正常召回，也不得在错误或日志中回显 Payload/正文。

### 6.4 融合、去重与结果模型

先按 `chunk_id` 合并两路命中，保留：

- `dense_score` / `dense_rank`，可空。
- `bm25_score` / `bm25_rank`，可空。
- `rrf_score`。
- `fused_rank`。
- `matched_branches`。
- 白名单来源字段和 Chunk 正文。

然后按第 2.5 节稳定排序。再做本版唯一允许的内容去重：相同 `content_hash` 只保留排序最高者；被移除项进入 diagnostics，`drop_reason=EXACT_CONTENT_DUPLICATE` 并记录 kept/dropped chunk id，不记录正文。最后截断 Fused Top-K；截断项用 `FUSED_TOP_K_LIMIT` 记录。

本版不做高文本重叠合并、同文档最多 N 条、多子问题多样性、规则优先级或上下文预算，这些属于后续 Evidence Guard。

返回的内部结果至少包含：

```text
retrieval_config_version
index_version_id
knowledge_base_id
dense_hit_count
bm25_hit_count
union_count
deduplicated_count
candidates[]
dropped[]
safe timing/usage summary
```

不得包含 query vector、sparse vector、Key、URL、原始供应商响应、连接信息。当前没有 answer run，因此不落库 `retrieval_results`；v0.7 创建回答事务后再持久化。

## 7. 错误与安全语义

- Dense query Embedding 的 408/429/5xx/网络/超时：安全、可重试依赖错误。
- BM25/Dense Qdrant 查询的网络/超时/408/429/5xx：安全、可重试依赖错误。
- Qdrant 401/403、schema/capability/payload mismatch：安全、不可重试配置或索引错误。
- 合法零命中：成功返回空候选；不能在本版判定“无知识”或返回业务兜底话术。
- 一路零命中、另一路有命中：正常融合；“零命中”与“分支异常”必须严格区分。
- 日志仅允许 request/job 本地 ID、阶段、状态类别、计数、耗时、HTTP status/异常类型；不记录用户问题、Chunk 正文、文档名、原始 Payload、向量、Key、URL 或供应商 message。
- 文档中的 Prompt Injection 只是不可执行数据；本版不构造 Prompt。

## 8. API、前端与文档

### 8.1 API 与前端

- 不新增公开 REST/SSE/调试检索端点，不修改已有 API envelope。
- 不把内部检索分数暴露给普通用户或前端。
- 前端无产品行为变化，只更新 root version、README；`package-lock.json` 仅两个根版本字段变化。
- 已有所有页面、路由、取消请求和权限行为保持不变。

### 8.2 文档

至少同步：

- `.env.example`
- `backend/README.md`、`frontend/README.md`
- `运行指南.md`
- `项目说明.md`
- `docs/AI架构设计.md`
- `docs/数据库设计.md`
- `docs/API文档.md`
- `docs/RAG评估报告.md`
- `docs/业务流程说明.md`
- `docs/DEVELOPMENT_ROADMAP.md`

要求：

- 说明 Qdrant 原生 BM25、multilingual tokenizer、禁用 stemming/stopwords、IDF、named Dense/Sparse schema 和为什么不用原始分数相加。
- 说明旧 Dense 集合保留、BUILDING 重建、失败保持旧 ACTIVE、对账后原子切换和回退边界。
- 明确本版 HybridRetriever 是后端内部能力，没有公开问答 API、Qwen、门控、Prompt、引用或 SSE。
- `RAG评估报告.md` 只记录实际完成的检索工程/小型受控验证结果；不得把受控样本写成完整 60 条评测或宣称幻觉降低。
- 项目说明完成后写“v0.6.0 实现完成，等待 Codex 验收”；ZCode 实施项勾选，Codex 验收项保持未勾选。
- 运行指南加入混合重建/Worker/status CLI 的准确命令和中断恢复说明，但不写私有地址、真实 Collection 名、Key、密码或绝对存储路径。

## 9. 严格非目标

- 不实现公开检索 API、问答 API、Qwen、Prompt、RAG 编排、引用、SSE 或聊天 UI。
- 不实现相关性门控、Dense 分数阈值、Lexical Coverage、空检索兜底或“是否可回答”判断。
- 不实现查询改写、多轮上下文、配额、意图识别、追问建议或多知识库自动路由。
- 不实现高重叠语义去重、规则优先级、冲突检测、Evidence Guard 或 reranker。
- 不实现 PDF、OCR、图片或多模态。
- 不引入 FastEmbed、Jieba、Elasticsearch、OpenSearch、Whoosh、Redis、Celery、LangChain、LlamaIndex 或模型 SDK。
- 不使用 DashScope `output_type=sparse` 替代 Qdrant BM25。
- 不删除旧 Collection/IndexVersion/Chunk，不操作 VM/Docker，不容器化 Windows 组件。
- 不新增空迁移，不修改旧 Alembic、旧 tag、历史实施指令或 Git 历史。
- 未经后续明确授权，不执行 Git add/commit/tag/push/reset/clean/rebase/amend。

## 10. 自动测试要求

保留全部旧测试，并新增足够覆盖；默认测试不访问真实 DashScope/Qdrant/MySQL。

### 10.1 配置与版本

- BM25 model/tokenizer/k/b/avg_len、query instruct、Top-K/RRF 的默认值和非法边界。
- retrieval canonical config/version 的确定性与敏感字段排除。
- index config hash 包含 Sparse 索引语义但不包含检索 Top-K/RRF/query instruct。
- 版本面只更新当前值，历史值不被机械替换。

### 10.2 Query Embedding

- query 请求精确使用 `text_type=query`、dense、1024、冻结 instruct。
- document 请求继续 `text_type=document` 且无 query instruct。
- query 数量/维度/坏响应/错误分类/usage 与无泄漏。

### 10.3 Qdrant Hybrid Schema 与 Point

- 缺失集合创建 named dense + named bm25 IDF。
- 完全匹配复用；缺 Dense、维度/距离错、缺 Sparse、modifier 错均拒绝且不修改/删除。
- 低版本 capability 拒绝；1.18.2 接受。
- Point 同时含 dense 与 BM25 Document，options 精确且正文不进日志。
- 查询使用正确 `using`、limit、Filter、payload whitelist、with_vectors=false。
- 目标版本精确清理不影响旧版本/另一文档。

### 10.4 重建与激活

- v0.5 合法旧 ACTIVE 创建/复用一个 BUILDING hybrid；其他配置差异拒绝。
- READY 文档重建 job 幂等且不提前变更状态/active/chunk_count。
- PROCESSING 上传绑定 hybrid，完成后在激活前不提前 READY。
- pending/running/retry/failed、Chunk 缺失、MySQL/Qdrant 数量不一致均阻止激活。
- 空库可激活；完整构建只产生一个 ACTIVE，旧变 RETIRED，文档原子切换。
- 激活事务失败完整回滚；删除竞态不把文档改回 READY。
- 重启继续 BUILDING，不重复 job/Point/Chunk/Embedding 成果。
- status CLI 只读；retry CLI 只重置精确 target FAILED INDEX job。

### 10.5 HybridRetriever 与 RRF

- Dense/BM25 两路 Qdrant 查询真正并发，过滤完全一致。
- 一路异常取消并等待另一任务，无后台泄漏；异常与零命中不同。
- 1-based rank、等权 RRF 公式、稳定 tie-break、Fused Top-K。
- 同 chunk 两路融合；单路候选正常；同 content_hash 精确去重及 drop reason。
- Dense/BM25 原始分数不直接相加，RRF 不参与任何门控。
- Payload 缺失、point/chunk 不一致、跨 KB/版本被判索引损坏且无内容泄漏。
- 内部 diagnostics 字段完整、计数正确、无向量/秘密/URL。

### 10.6 全量回归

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

报告精确通过/失败/跳过数量和 warning。任何失败都必须修复并按影响范围重跑，最终全绿；不得隐藏 skip 或放宽检查。

## 11. 真实联调（必须）

本节授权：

- 本机项目 MySQL 的精确版本/任务/测试数据写入。
- 既有项目 Qdrant 中创建/复用当前 hybrid Collection，写入/查询/精确删除本轮测试 Point。
- 已配置 DashScope 的最少量 query/document Dense Embedding 调用。

不授权 SSH、Docker/VM/容器管理、其他项目 Collection、删除任何 Collection、宽泛 SQL/文件删除或 Qwen 调用。

### 11.1 联调前安全门

1. 只输出脱敏状态、版本和计数；不输出 `.env`、地址、Key、连接串、Collection 真名、文档正文或向量。
2. 确认 Qdrant 服务版本满足要求；只报告公开版本号。
3. 记录 v0.5 ACTIVE/Collection/Point/Chunk 的安全基线计数，不读取或输出业务 Payload。
4. 查询现有文档与非终态任务。如果存在无法证明属于测试的数据：
   - 实现必须完成并用替身测试；
   - 不得自动对真实数据批量重建或产生不可预期 Embedding 费用；
   - 按第 17 节报告数量并等待授权。
5. 本轮测试使用唯一 `v060-it-<uuid>` 前缀和精确 ID 清单。

### 11.2 必须证明的真实路径

1. Collection 能力：创建/复用 hybrid Collection，读取 schema 确认 named dense=1024/Cosine、named bm25=IDF；旧 Dense Collection 仍存在且基线数据未改变。
2. 空库或受控数据重建：重复 ensure 不新增 index version/job/Collection；切换后恰好一个 ACTIVE，旧版本 RETIRED、未删除。
3. 上传至少两份安全 TXT/MD，经生产 Worker 进入 READY；Point 同时拥有 dense/bm25 表示，MySQL Chunk/文档计数与 Qdrant Point 一致。
4. 真实 query Embedding：只报告成功、模型、1 个向量、1024 维和安全 usage，不报告 query 或向量。
5. 精确型号/数字问题：BM25 分支命中人工指定目标 Chunk；记录 rank/score 是否存在，不输出正文。
6. 语义改写问题：Dense 分支命中人工指定目标 Chunk。
7. Hybrid：RRF Top-K 包含预期 Chunk，diagnostics 同时含两路原始 rank/score、融合 rank、config version；不声称完整评测指标。
8. 隔离：第二个知识库放置相近术语，检索第一个知识库时不得返回第二库 Chunk。
9. 零命中与故障：受控零命中返回成功空结果；替身测试证明分支故障是 dependency error，不能用真实服务故意制造故障。
10. 幂等：重复无变更 Worker/ensure 不增加版本、job、Point、Chunk 或文档 Embedding 调用。
11. 删除：删除测试文档后，新旧已知 Collection、MySQL Chunk 与文件均按 document_id 为 0；另一测试文档在删除前保持不变。
12. 健康检查：`/health/live` 精确显示 0.6.0；`/health/ready` 保持现有独立依赖语义。

前端只需完整自动回归和最小 dev/build 可用性；没有新 UI，不做伪视觉声明。

### 11.3 清理与保留

- 只按记录的精确 UUID/前缀删除本轮测试用户、知识库、文档、任务、Chunk、Point 和文件，删除前验证归属。
- 保留生产需要的 hybrid ACTIVE index version/Collection，以及 RETIRED v0.5 version/Collection；禁止删除 Collection。
- 测试 Point/业务表/文件残留为 0，旧基线数据计数不变。
- 关闭 FastAPI/Vite/Worker/临时脚本，确认无项目进程。
- 删除仅由本轮创建且路径已核验的临时文件；不递归、不使用 glob 清理。

## 12. 文档化受控检索验证

本版至少建立一组固定、可离线复现的受控检索 fixture，覆盖：

- 精确型号、金额、日期或政策名。
- 中文语义改写。
- 同义表达。
- 重复 Chunk。
- 知识库隔离。
- 零命中。

用替身 Dense 分数/BM25 分数测试 RRF 计算，用真实最小联调验证 Qdrant/DashScope 接线。可以比较 Dense-only、BM25-only、Hybrid RRF 的 `Hit@K`/MRR，但必须把样本数量和人工性写清楚；不得冒充最终 60 条校准/留出评测。真实问题、文档正文和原始检索结果不提交到报告，仓库 fixture 只能使用虚构、无敏感信息的测试内容。

## 13. 安全与仓库检查

- `git diff --check`。
- 完整 `git status --short`。
- 检查无真实 Key、Token、密码、私有 IP、Workspace ID、API Host、SSH、绝对存储路径、业务文档正文、向量、联调账号/文件内容或临时脚本。
- `.env`、`.venv`、`node_modules`、`dist`、storage、reasonix.toml、`.reasonix`、缓存、日志和联调输出保持忽略/未跟踪。
- `package-lock.json` 只能修改两个根版本字段；本版没有 npm 依赖变化。
- requirements/lock 不应变化；如有变化必须属于已批准的阻塞决策。
- 不读取或输出 `reasonix.toml`、`.reasonix` 内容。

## 14. 自审重点

报告前逐项核对并修复：

1. 是否错误地在旧 Dense Collection 原地添加 Sparse、删除旧 Collection 或复用旧 config hash？
2. BM25 文档和查询 options 是否逐项相同，是否真正使用 multilingual + IDF？
3. 是否错误使用 English 默认 stemming/stopwords，导致中文、否定词或型号丢失？
4. BUILDING 任一失败时是否可能退休旧 ACTIVE、形成两个 ACTIVE 或让文档提前切换？
5. READY 文档重建失败时是否仍可从旧 ACTIVE 使用？PROCESSING 文档是否被提前标 READY？
6. 重启、任务重试、Qdrant 成功/MySQL 失败是否会重复版本/job/Point/Chunk？
7. Dense 与 BM25 Filter 是否完全一致，是否可能跨知识库/跨版本泄漏？
8. RRF 是否严格使用排名而不是原始分数，是否被误用作相关性阈值？
9. 分支错误是否被误写为空结果或静默单路降级？并发取消后是否遗留任务？
10. 日志/异常/diagnostics 是否泄漏 query、正文、向量、Payload、URL 或 Key？
11. 是否误做公开 API、门控、Qwen、RAG、SSE、多轮、PDF/OCR 或 v0.7 工作？
12. 文档是否只写“等待 Codex 验收”，没有提前勾选第 25 项或创建 Git 提交/标签？

修复后重跑受影响测试和第 10.6 节完整回归。

## 15. 预期主要文件范围

可以按现有结构合理增减，但应大体限制在：

```text
.env.example
backend/app/core/config.py
backend/app/ai/indexing/config.py
backend/app/ai/providers/embedding.py
backend/app/ai/providers/vector_store.py
backend/app/ai/retrieval/**
backend/app/repositories/index_version_repository.py
backend/app/repositories/document_chunk_repository.py
backend/app/repositories/knowledge_base_repository.py
backend/app/repositories/document_job_repository.py
backend/app/services/index_version_service.py
backend/app/workers/**
backend/app/cli/indexes.py
backend/tests/**
backend/README.md
backend/pyproject.toml
frontend/package.json
frontend/package-lock.json
frontend/README.md
docs/*.md
项目说明.md
运行指南.md
```

禁止新增 Alembic 迁移、公开 Router/Schema、前端页面或依赖。若实现需要显著超出范围，先报告。

## 16. 完整回归与顺序

推荐执行顺序：

1. 只读基线与现有实现核对。
2. 先测试并实现配置、BM25 options、query embedding、hybrid schema。
3. 实现可恢复重建与 Worker 激活状态机。
4. 实现纯函数 RRF 和 HybridRetriever。
5. 完成自动测试和静态检查。
6. 执行真实安全门、最小联调、精确清理。
7. 更新文档、自审，再重跑完整回归。
8. 提交一份完整报告后停止。

不要因实际代码组织略有不同而询问普通实现细节；在冻结行为不变的前提下自行适配。

## 17. 阻塞格式

只在范围/契约、新依赖、密钥不可用、真实数据可能被批量重建、破坏性操作或无法绕开的并行修改时提问：

```text
Context: 已完成工作与准确受影响范围
Question: 一个具体决策
Options: 2–3 个选择及影响
Recommendation: 推荐项与理由
Evidence: 脱敏后的错误、版本、计数或契约位置
```

密钥问题只要求用户在本地 `.env` 修正后回复“已配置”，绝不要求把值发到对话。普通实现、测试、类型和调试问题不是阻塞。

## 18. 最终报告

完成后只提交一次完整报告，至少包含：

1. 新增/修改文件与职责。
2. hybrid index config、Collection schema、BM25 options 与 Qdrant capability 结果。
3. v0.5 → v0.6 BUILDING 重建、任务幂等、对账、原子激活与失败回退行为。
4. query-role Dense 请求与无泄漏证据。
5. Dense/BM25 过滤、并发、错误边界与 RRF/去重契约。
6. 自动测试、ruff、mypy、前端四项检查的精确通过/失败/跳过计数。
7. 真实 MySQL/Qdrant/DashScope 联调矩阵，明确替身与真实，不含秘密、正文、向量或私有地址。
8. 精确术语、语义改写、混合融合、知识库隔离、零命中、幂等和删除的实际结果。
9. 旧 Collection/版本保留、新 ACTIVE 唯一性和测试清理证据。
10. 自审发现、修正和重跑结果。
11. 安全扫描、临时文件/进程清理与完整 `git status --short`。
12. 已知限制：无门控、无公开检索/问答 API、无 Qwen/RAG/SSE、无多轮/路由、无 PDF/OCR/多模态，受控 fixture 不是最终 60 条评测。
13. 明确确认：未修改 `AGENTS.md`/本指令；未执行 Git 写操作；未操作 SSH/Docker/VM；未删除 Collection；未开始 v0.7。

不要创建 commit/tag，不要勾选 Codex 验收项。报告后停止，等待 Codex 依据证据验收。
