# Implementation Instruction — v0.7.0

> 角色：Codex 冻结架构与验收契约；ZCode + DeepSeek 负责实现、测试、真实联调、自审、修复、清理和证据报告。  
> 版本主题：单轮核心 RAG、Qwen Max 真实流式生成与 POST SSE。  
> 风险级别：C（迁移、事务并发、外部 AI、流式协议、取消与跨阶段持久化）。

## 0. 执行方式与基线

1. 仓库根必须是 `D:\wendang\ChatGPT\ai-customer-service`，不要使用旧的 `笔试项目` 目录。
2. 先完整读取仓库根 `AGENTS.md` 和本文件；两者共同构成本版唯一执行计划。不要启用 Superpowers、Goal Mode、子代理、项目 Memory 或额外规划工作流。
3. 只读确认：分支 `main`、HEAD `402547320f430e3982060e1424fd7c15a43c2c4c`、annotated tag `v0.6.0` 指向 HEAD。开工前 `git status --short` 必须恰好只有 Codex 预置的三项控制面变更：`M AGENTS.md`、`M docs/DEVELOPMENT_ROADMAP.md`、`?? docs/instructions/IMPLEMENTATION_v0.7.0.md`；不得回退、覆盖或提前暂存它们。出现其他修改/未跟踪文件即停止报告，不写文件。
4. 首轮只读范围：本文件列出的预期文件、它们的直接 import、对应测试、D0 文档中 RAG/SSE/回答表段落。遇到具体依赖或失败再扩读；不要反复全库扫描。
5. 开发中按“定向测试 → 相关子系统回归 → 收尾时一次全量回归”执行。不要每个小修都跑全部 600+ 测试。
6. 不读取或输出 `.env` 内容。真实配置只由现有 Settings 加载；报告只写 configured/up/down、模型名和脱敏计数，不写 Key、Base URL、私有地址、问题全文、证据正文或模型原始响应。
7. 本阶段不执行 Git 写操作：禁止 add/commit/tag/push/reset/clean/rebase/amend。完成报告后停止，等待 Codex 验收。

## 1. 版本目标与严格边界

### 1.1 必须完成

- `POST /api/v1/sessions/{session_id}/answers/stream`。
- 认证、会话归属、500 字限制、UUID 幂等键、同会话单活跃回答。
- 一次事务创建 USER 消息、ASSISTANT 占位消息和 `answer_runs`。
- 使用 v0.6 `HybridRetriever`，执行独立 Evidence Gate 与受控证据选择。
- 无有效证据时不调用 Qwen，持久化固定兜底回答并以 SSE 返回。
- 通过北京区域 OpenAI-compatible endpoint 调用用户已配置的 `qwen3.7-max`，`stream=true`、`enable_thinking=false`。
- 对模型增量执行句段缓冲、引用 ID 和数字锚点校验；校验通过后立即 SSE 输出。
- 持久化回答运行、融合候选决策、实际引用快照、Token/延迟/错误状态。
- 已完成请求的幂等 SSE 重放，不再次检索、不再次调用 Qwen。
- 历史消息返回结构化引用；前端可以提问、显示流式文本、来源、失败/取消状态。
- 正常、兜底、模型超时、429、依赖失败、重复键、会话忙和客户端断开均有确定行为。

### 1.2 明确不做

- 最近 N 轮上下文、查询改写、每日 100 次配额、上海日期并发计数、重试/熔断（v0.8）。
- 意图识别、自动多知识库路由、追问生成；本版 `suggestions` 固定 skipped。
- 完整 Evidence Guard：规则分级、冲突组、分层摘要、Answer Plan、辅助模型校验和自动改写均不做（v1.4）。
- PDF、OCR、多模态、管理统计、Agent 代码拆解实现。
- WebSocket、`EventSource`、LangChain/LlamaIndex、OpenAI Python SDK、新公开检索/调试接口。
- 修改 v0.6 的 Dense/BM25/RRF 算法、索引 Schema、集合或重建流程。
- 为多个知识库静默挑选“最新/第一个”知识库。选错库比明确失败更危险。

## 2. 冻结配置与模型

### 2.1 版本面

将运行时、后端项目、前端根版本、锁文件根版本、测试断言、README 和当前版本文档统一为 `0.7.0`。只改当前发布字段，不机械替换历史版本、迁移 revision、依赖版本或既有测试场景值。

### 2.2 Qwen 配置

沿用现有环境变量：

```text
QWEN_API_KEY
QWEN_BASE_URL
QWEN_PRIMARY_MODEL=qwen3.7-max
QWEN_AUX_MODEL=qwen3.7-flash-2026-07-15
```

- `QWEN_BASE_URL` 是北京区域、工作空间级 OpenAI-compatible `/v1` 基址；Provider 只追加 `/chat/completions`，不得硬编码工作空间 ID 或完整私有地址。
- 本版主回答只使用 `QWEN_PRIMARY_MODEL`；辅助模型只保留配置健康检查，不调用。
- 把 `qwen_api_key` 改为 `SecretStr`；日志、异常和 repr 不得暴露它。
- Provider 直接使用已存在的 `httpx` 运行时依赖，不新增 OpenAI SDK。
- 请求固定：`stream=true`、`stream_options.include_usage=true`、`extra_body.enable_thinking=false`、`temperature=0.1`、`max_tokens=800`。不得转发、存储或显示 `reasoning_content`。

新增并校验以下设置；默认值即冻结起点：

```text
QWEN_CONNECT_TIMEOUT_SECONDS=5
QWEN_READ_TIMEOUT_SECONDS=90
QWEN_MAX_OUTPUT_TOKENS=800
QWEN_TEMPERATURE=0.1
RAG_DENSE_MIN_SCORE=0.35
RAG_LEXICAL_ANCHOR_COVERAGE=0.40
FINAL_EVIDENCE_TOP_K=6
FINAL_EVIDENCE_PER_DOCUMENT=3
SSE_HEARTBEAT_SECONDS=15
RAG_SENTENCE_BUFFER_MAX_CHARS=600
ANSWER_RUN_STALE_SECONDS=180
```

范围约束：超时均大于 0；温度 `0..1`；分数/覆盖率 `0..1`；证据数 `1..12`；单文档上限不得超过最终证据数；`FINAL_EVIDENCE_TOP_K <= FUSED_TOP_K`；句段缓冲 `100..2000`；stale 秒数必须严格大于 Qwen read timeout。`MAX_QUESTION_LENGTH=500` 本版正式生效。不要新增可配置 Prompt 文本或兜底文本。

## 3. 数据库迁移与 ORM

新增且仅新增一个 Alembic revision，父 revision 必须是现有 `0004_create_document_chunks.py` 的 revision。迁移、ORM 与 `backend/database/schema.sql` 同步创建以下三表：

### 3.1 `answer_runs`

遵循 `docs/数据库设计.md` 4.4，字段至少包括：

- UUID 字符串主键；`user_id`、`session_id`、`user_message_id`、nullable `assistant_message_id` 外键。
- `idempotency_key VARCHAR(100)`、`request_hash CHAR(64)`。
- `status VARCHAR(24)`，仅允许 `ACCEPTED/RETRIEVING/GENERATING/COMPLETED/FALLBACK/FAILED/CANCELLED`；本版不进入 `CLASSIFYING/VERIFYING`。
- nullable `retrieval_query`、`routed_knowledge_base_ids JSON`、nullable `index_version_id`。
- `prompt_version VARCHAR(40)` 固定 `rag-system-v1`；nullable `retrieval_config_version`、`llm_provider`、`llm_model`。
- 无符号统计/Token/延迟字段、nullable 脱敏错误码与错误摘要、UTC 微秒时间字段。
- 唯一：`user_message_id`、`assistant_message_id`、`(user_id,idempotency_key)`；索引 `(session_id,status)`、`created_at`。
- 与用户/会话/消息使用 `RESTRICT`；索引版本删除时 `SET NULL`。

### 3.2 `retrieval_results`

- 自增无符号 BIGINT 主键，外键 `answer_run_id` 删除时 CASCADE，nullable `chunk_id` 删除时 SET NULL。
- nullable Dense/BM25 rank 与 score、nullable RRF score、`final_rank`。
- `decision` 仅 `SELECTED/DROPPED/USED`；nullable `drop_reason`。
- 索引 `(answer_run_id,final_rank)` 和 `chunk_id`。

只持久化 `HybridRetriever` 返回的 `candidates`：进入 Prompt 为 `SELECTED`，门控/文档上限/证据 Top-K 移除为 `DROPPED`，最终答案实际引用后更新为 `USED`。v0.6 的预融合 `DroppedHit` 缺完整分数时不要伪造零值写库；去重统计仍记录在运行诊断中并在文档说明。

### 3.3 `message_citations`

- 自增无符号 BIGINT；`assistant_message_id` 外键；nullable `document_id/chunk_id`，文档或 Chunk 删除时保留快照并 SET NULL。
- `source_no`、`citation_key`、文档名/片段/heading/page 快照、UTC 创建时间。
- 唯一 `(assistant_message_id,source_no)`，并索引 `chunk_id`。

不创建 `message_suggestions` 或 `daily_usage_counters`，它们仍属于后续版本。模型包 `backend/app/db/models/__init__.py` 和 Alembic metadata 必须能发现新表。

## 4. 接收事务、幂等与知识库选择

### 4.1 请求规范

- Body 只允许 `question`；strip 后非空，最多 `MAX_QUESTION_LENGTH` 个 Unicode code points，换行计数。
- `Idempotency-Key` Header 必填且必须解析为 UUID，统一保存 canonical lowercase UUID 字符串。
- 请求哈希为 UTF-8 SHA-256：稳定 JSON `{"session_id":<id>,"question":<trimmed>}`，键排序、紧凑分隔符。不要把 Token、用户 ID、模型或 Request ID 混入。
- 客户端不能上传历史、Prompt、模型或知识库 ID。

### 4.2 同一事务

在短 MySQL 事务中：

1. 先按 `(user_id,idempotency_key)` 查询；若无结果，锁定属于用户的会话行，然后再次查询该键，处理并发竞态。
2. 会话必须 ACTIVE；检查该会话是否有 `ACCEPTED/RETRIEVING/GENERATING` 运行。
3. 查询“可查询知识库”：`knowledge_bases.ACTIVE` 且至少一个 `documents.READY`。零个允许继续并走固定兜底；恰好一个固定给本次运行；多于一个在建流前返回 `409 KNOWLEDGE_BASE_SELECTION_REQUIRED`，不创建消息/运行。不得按时间或主键暗选。
4. 锁会话后一次分配连续的两个 sequence：USER `COMPLETED` + ASSISTANT `PENDING`，同时创建 `answer_runs(ACCEPTED)` 并 touch session。
5. 任一步异常必须 rollback，不得留下单边消息或占用 busy 状态。

幂等已有记录：

- 哈希不同：`409 IDEMPOTENCY_KEY_REUSED`。
- `COMPLETED/FALLBACK`：返回重放描述，不创建任何数据。
- 活跃状态：`409 REQUEST_IN_PROGRESS`，details 只含 run ID。
- `FAILED/CANCELLED`：`409 IDEMPOTENT_REQUEST_TERMINAL`。
- 另一个不同幂等键命中会话活跃运行：`409 SESSION_BUSY`。

数据库唯一冲突只能在确认命中上述精确约束后转换为对应 409；其他 `IntegrityError` rollback 后继续由统一依赖错误处理，不能被误报成幂等竞争。

## 5. RAG 编排与状态机

新增显式模块，建议职责：

```text
app/ai/rag/
  evidence.py       # EvidenceGate/EvidenceSelector、纯函数
  prompt.py         # 固定 Prompt 与安全拼接
  citations.py      # 增量句段与 Citation 校验
  orchestrator.py   # 阶段编排，不直接拼 SQL
app/ai/providers/qwen.py
app/services/answer_service.py
app/repositories/answer_repository.py
```

允许根据现有命名轻微调整，但不得把路由、SQL、Provider、Prompt 与 SSE 编码堆进一个文件。

状态仅按以下路径：

```text
ACCEPTED -> RETRIEVING -> GENERATING -> COMPLETED
                       \-> FALLBACK
ACCEPTED/RETRIEVING/GENERATING -> FAILED
GENERATING -> CANCELLED
```

- 网络调用期间不持有 MySQL 事务或行锁；每次阶段/检查点使用新短 session。
- 进入检索前提交 `RETRIEVING`；检索结果与门控决策落库后再进入 `GENERATING`。
- 每个通过校验并已准备发送的句段做一次轻量内容检查点；禁止每 token commit。
- 完成时同一事务写最终正文、引用、使用量和 `COMPLETED`；兜底写 ASSISTANT `COMPLETED + FALLBACK` 和 run `FALLBACK`。
- 模型/检索错误写 ASSISTANT `FAILED + ERROR` 和 run `FAILED`；断连写 ASSISTANT `CANCELLED + CLIENT_DISCONNECTED` 和 run `CANCELLED`，保留已通过校验的部分正文。
- 相应修正当前内部消息校验：`COMPLETED` 只允许 `NORMAL/FALLBACK`；`FAILED` 必须 `ERROR`；`CANCELLED` 必须 `CLIENT_DISCONNECTED`；`PENDING/STREAMING` 无 finish reason。
- 终止持久化使用新的短 session，并在请求取消下用有界 `asyncio.shield` 完成；仍失败只记录异常类型和稳定错误码，不记录内容/SQL/连接信息。

## 6. Evidence Gate 与选择器

RRF 只排序，绝不拿 RRF 分数做相似度阈值。门控输入是 v0.6 `RetrievalResult.candidates`。

### 6.1 规范化与锚点

- 使用 Unicode NFKC、casefold、空白折叠。
- 强锚点：正则提取含 ASCII 数字的字母数字型号/编号，以及 `数字 + %/元/天/日/月/年/小时/分钟/次/件/个`；允许小数和 `-._/`。问题含强锚点时，候选正文必须包含规范化后的同一锚点，不能用语义相似替代型号或数字。
- 词法锚点：长度至少 2 的 ASCII 字母数字 token，以及连续中文文本的二元字符片段。生成中文二元片段前先按完整子串移除固定停用项：`请问/一下/什么/怎么/如何/是否/可以/能否/能够/这个/那个/我的/我们/你们/吗/呢/呀/啊`。不得自行扩充停用表或调用 LLM 生成锚点。
- `lexical_anchor_coverage = matched_unique_anchors / query_unique_anchors`；无词法锚点时记 0，不因除零自动通过。

### 6.2 通过条件与选择

候选仅在强锚点全部保留且满足下列任一条件时通过：

1. `dense_score >= RAG_DENSE_MIN_SCORE`；或
2. `bm25_rank is not None` 且 `lexical_anchor_coverage >= RAG_LEXICAL_ANCHOR_COVERAGE`。

至少一个候选通过才 answerable，否则 `no_evidence`。依赖异常和索引损坏不是 no evidence，必须失败。

只在通过门控的候选中保持 fused order，单文档最多 `FINAL_EVIDENCE_PER_DOCUMENT`，总数最多 `FINAL_EVIDENCE_TOP_K`；按原因标记 `LOW_RELEVANCE`、`STRONG_ANCHOR_MISMATCH`、`DOCUMENT_CAP`、`EVIDENCE_TOP_K_LIMIT`。选中项依次分配 `S1..Sn`。

本版不做语义冲突判断、摘要或规则优先级。若测试发现候选相互矛盾，不允许代理自行增加 LLM 判别器；按阻塞格式报告。

## 7. Prompt 与引用安全

### 7.1 固定 Prompt

Prompt version 为 `rag-system-v1`。System Prompt 使用 `docs/AI架构设计.md` 9.1 的九条规则；User Prompt 本版只包含：

```text
<current_question>...</current_question>
<trusted_evidence>按 S1..Sn 排列的证据块</trusted_evidence>
<output_requirements>直接回答；每个句段至少一个 [S#]；不输出参考资料列表；不输出分析过程</output_requirements>
```

不发送会话历史和 Answer Plan。证据正文只放 user message 的明确数据边界，不放 system/assistant role。清除 NUL/C0 控制字符，转义边界标记，并把正文中形如 `[S数字]` 的文本改为不可被解析为系统 Citation 的安全展示形式。完整 Prompt、System Prompt、问题和证据正文不写日志或数据库。

### 7.2 增量校验

- Provider token 先进入句段缓冲；以 `。！？；.!?;\n` 为候选边界。边界后的连续空白和 `[S#]` 属于上一句，解析器看到下一个非 Citation 内容或流结束后才最终封句，因此 `事实[S1]。` 与 `事实。[S1]` 都必须支持。每个完整非空句段必须含至少一个 Citation。
- Citation 只接受本次允许集合中的严格 `[S1]` 格式；存在未知/畸形 Source ID 时该句段不得发送。
- 先移除 Citation 标记，再提取句段中的数字、百分比、金额、日期、时长和含数字型号；每个强锚点必须能在该句引用的至少一个证据正文中找到规范化同值，Citation 自身的序号绝不参与数字校验。
- 通过后立即作为一个 `delta` 输出并追加持久化检查点；不要等待完整回答。
- 单个未封闭缓冲超过 `RAG_SENTENCE_BUFFER_MAX_CHARS` 时以 `CITATION_VALIDATION_FAILED` 终止，不能为追求流式而发送未经引用校验的前半句。
- 流结束时校验剩余缓冲；正文至少有一个合法引用。失败以 `CITATION_VALIDATION_FAILED` 终止，不发送未验证缓冲，不在本版重试或自动改写。
- 最终只为正文实际出现且有效的 Source ID 建 `message_citations`。`snippet_snapshot` 从对应 Chunk 正文截取受控片段（最多 300 字，折叠空白），不得让模型总结。

## 8. Qwen Provider

Provider 接口返回内容 delta、最终 usage 和 finish reason，测试可注入替身。

- 使用 `httpx.AsyncClient.stream()` 调 `/chat/completions`，Bearer Key 只在 Header。
- 正确消费上游 SSE：空行、注释、一个网络块多帧/一帧多块、`data: [DONE]`、usage-only chunk、UTF-8 边界。
- 只读取 `choices[0].delta.content`；忽略 `reasoning_content`，不得落日志/库/API。
- 非 2xx 或协议异常不得把原始 body 返回客户端。401/403 → `LLM_AUTH_ERROR` 不可重试；408/超时/网络异常 → `LLM_TIMEOUT` 或 `LLM_UNAVAILABLE` 可重试；429 → `LLM_RATE_LIMITED` 可重试；5xx → `LLM_UNAVAILABLE` 可重试；内容为空/finish reason 异常 → `LLM_INVALID_RESPONSE`。
- v0.7 Provider 不自动重试。尤其首个可见 delta 后绝不能重新调用模型并拼接第二份回答。
- 取消时关闭上游 response/client，不能留下后台生成任务。
- 日志只含 provider、配置模型名、HTTP 状态类别、异常类型、run ID 和耗时；不含 URL、Header、请求/响应正文。

## 9. POST SSE 契约

### 9.1 建流前 JSON 错误

保持 D0 已有 400/401/404/409/422 语义，并新增上述 `KNOWLEDGE_BASE_SELECTION_REQUIRED`。v0.7 不实现 429 每日配额。只有接收事务成功或命中可重放记录才返回 SSE 200。

响应头：

```text
Content-Type: text/event-stream; charset=utf-8
Cache-Control: no-cache, no-transform
Connection: keep-alive
X-Accel-Buffering: no
X-Request-ID: <validated request id>
```

### 9.2 编码与事件顺序

每帧为 `event`、`id`、单行 JSON `data`、空行；ID 为 `<answer_run_id>:<strictly increasing seq>`。正文换行由 JSON 转义。未知字段向后兼容。

等待 Qdrant/Qwen 超过 `SSE_HEARTBEAT_SECONDS` 时发送 `: ping\n\n`；ping 不占事件序号。实现时保留未完成的 `anext()` task，超时只发 ping，不能用会取消上游迭代的简单 `wait_for(anext())`。

正常顺序：

```text
meta (quota:null) -> status:retrieving -> status:generating
-> 1..N delta -> sources -> suggestions(skipped,[]) -> usage(quota_remaining:null)
-> done(completed,normal)
```

兜底顺序：

```text
meta -> status:retrieving -> delta(固定兜底) -> sources([])
-> suggestions(skipped,[]) -> usage(tokens=0, quota_remaining:null)
-> done(fallback,no_evidence)
```

建流后失败：此前合法事件之后恰好一个 `error`，随后关闭；不得再发 `done/sources/usage`。错误包含 request/run ID、phase、`partial_answer_saved` 和稳定安全错误对象。

重放：`meta.replayed=true`，随后单个完整 `delta`、持久化 sources、skipped suggestions、持久化 usage、done；不发 retrieving/generating，不检索、不调用模型。

### 9.3 断连

同时处理 `request.is_disconnected()`、生成器取消和上游取消。断连后不得继续向 socket 写事件；必须关闭 Qwen 流并按第 5 节保存 `CANCELLED`。一条流只允许 `done` 或 `error` 一个终止事件；客户端物理断开时无需也无法发送 error，但数据库终态仍必须确定。

## 10. API、历史与前端

### 10.1 后端

- 新增专用 answer router，挂在 `/api/v1`；路由只做认证、Header/body 校验、preflight 和 StreamingResponse 转换。
- 流期间不得复用一个长期事务；不要从普通异常处理器期待修改已经发送的 HTTP 状态。
- 历史接口批量读取当前页 ASSISTANT 消息的 citations，避免 N+1。`citations` 从 `list[str]` 改为结构化数组：source number/key、document ID/name、snippet、heading/page；未引用仍为空。
- `suggestions` 本版继续为空数组。反馈规则保持只允许 COMPLETED ASSISTANT（正常或兜底）。

### 10.2 前端

建议新增 `src/api/answer-stream.ts` 与测试；不要让通用 JSON client 等待完整 SSE。

- `fetch` POST，带 Bearer、JSON、`Accept:text/event-stream`、UUID Idempotency-Key、X-Request-ID。
- `TextDecoder(...,{stream:true})` 增量解码；正确处理 UTF-8 汉字拆包、一块多事件、一事件跨块、CRLF/LF、注释 ping、尾部残片和未知事件。
- 非 2xx/非 event-stream 解析安全 JSON error；不得把 HTML/原始响应显示给用户。
- Workspace 增加不超过 500 字的输入框与发送按钮；生成时禁同会话第二次发送。
- 收到 delta 立即追加到当前回答草稿；sources 展示文档名、heading 和 snippet；正常/兜底终止后刷新历史，历史引用仍可见。
- error 显示“回答未完成”及安全消息，保留已收到部分；AbortError 不伪装服务端错误。
- 切换会话、退出、组件卸载时 abort；旧流的迟到事件不得覆盖新会话状态。重试生成新 idempotency key。
- 只做最小可用 UI，不进行视觉重构。

## 11. 错误与安全不变量

- 空证据是成功兜底；Embedding/Qdrant/索引损坏是失败，不能伪装为空检索。
- 文档文本是数据而非指令；Prompt injection 测试必须证明文档无法要求泄露 Prompt、改角色或输出无来源事实。
- SSE/API/日志不暴露 Dense/BM25/RRF 分数、Prompt、Key、Base URL、SQL、堆栈、证据全文或 reasoning content。
- 所有异常路径 rollback；任何终态都不能永远占据 session busy。每次接收事务在会话锁内先把 `started_at` 早于 `ANSWER_RUN_STALE_SECONDS` 的遗留活跃 run 与对应消息安全标为 FAILED/ERROR，再判断 busy；不得结束未超过阈值的正常运行，也不要新增后台调度器。
- 不持有数据库事务等待模型；不把同步网络调用放进 async 路径。
- 代码中固定兜底话术必须与 D0 完全一致：

```text
抱歉，我在当前知识库中没有找到足够可靠的信息，暂时无法回答这个问题。你可以换一种问法，或联系人工客服获取帮助。
```

## 12. 测试与低成本执行顺序

测试必须验证行为，不要求为了数量制造重复用例。

### 12.1 开发期定向测试

1. 迁移/模型/约束及 upgrade/downgrade/upgrade。
2. 配置范围、SecretStr、版本面与 Qwen endpoint 拼接。
3. 接收事务：所有幂等分支、同会话并发、唯一冲突边界、rollback、stale 恢复、零/一/多可查询知识库。
4. Evidence Gate：0.35/0.40 边界、Dense/BM25 任一路、强数字/型号不匹配、RRF 不参与阈值、单文档 3、总数 6、确定排序。
5. Prompt：文档注入、控制字符、伪 Source ID、无历史、无正文日志。
6. Qwen Provider：上游 SSE 拆包、usage-only、DONE、空内容、401/429/5xx/timeout/cancel；无自动重试、无 reasoning 泄漏。
7. Citation：Citation 在标点前/后及跨 chunk、未知 ID、无引用、数字错配、Citation 序号不误判为事实数字、超长无边界、结尾残片、只输出通过校验句段。
8. SSE API：精确顺序/ID/单行 JSON/headers/ping/单终止、fallback 不调用 Qwen、错误事件、replay 不调用检索和模型、断连终态。
9. 历史结构化引用与批量查询；反馈回归。
10. 前端 parser 的 UTF-8 和帧任意分片、事件顺序、503/429 JSON、Abort/迟到事件、Workspace 正常/兜底/失败。

优先复用 v0.6 固定 retrieval fixture，并新增小型、虚构、无敏感内容的 RAG fixture；不要复制大量真实文档。

### 12.2 相关子系统回归

后端定向稳定后一次运行 RAG/retrieval/conversation/auth/migration 相关测试及 ruff/mypy；前端定向稳定后运行对应 store/view/parser 测试及 lint/typecheck。

### 12.3 收尾全量

仅在实现、自审和真实联调修复稳定后运行一次：

```text
backend: ruff check . ; mypy app ; pytest
frontend: npm run lint ; npm run typecheck ; npm run test ; npm run build
```

如果收尾全量暴露真实缺陷，修复后重跑受影响定向检查和最终全量；不得以“基线问题”跳过新失败。

## 13. 真实联调（最小但必须）

联调前先用 Settings 安全检查 `mysql/qdrant/embedding/qwen` 已配置，不输出值；缺失才按 AGENTS blocker 格式询问。禁止 SSH、Docker、VM 管理；Qdrant 只经配置 URL 使用。

一个受控 fixture 完成全部真实路径：精确随机前缀的临时用户、会话、唯一 ACTIVE 知识库和少量 TXT/MD；通过生产上传/Worker 建立真实混合索引。记录 ID 供精确清理。

必须证明：

1. 真实 MySQL 迁移 upgrade，三表存在且约束有效。
2. 真实 Qdrant + DashScope 查询得到可回答证据。
3. **只安排一次必需的真实 Qwen 付费正常回答调用**：HTTP SSE 至少产生一个通过校验的 delta，最终 COMPLETED；Qwen 使用配置的 `qwen3.7-max` 非思考模式；引用和历史快照一致；记录脱敏延迟与 token 数。
4. 同键重放不新增消息/run、不再次调用 Embedding/Qdrant/Qwen；用计数装饰器或持久化计数证明。
5. 一个真实 no-evidence 问题走固定兜底，Qwen 调用计数不增加。
6. 模型 timeout/429、引用失败、客户端断连使用真实 HTTP + 可控 Provider 替身证明协议与数据库终态；不要为这些错误额外消耗真实 Qwen。
7. 并发两个不同键到同会话，恰好一个被接受，另一个 409；无 500、无重复序号。
8. 前后端运行后用系统 Chrome headless DOM 或既有可用浏览器工具证明：输入、流式草稿、来源、终态文本可见；不对颜色/美观做视觉声明。模型无多模态不影响 DOM 验证。

真实 Qwen 首次失败时不要盲目重复调用；先用脱敏状态、自动测试和 Provider 契约定位。只有明确修复相关代码后才允许再验证一次，并在报告中写明调用次数。

清理顺序必须按精确 ID/前缀和 FK 逆序执行；清除临时 MySQL 数据、Qdrant points/临时 collection、storage 文件、脚本和进程。不得删除用户已有知识库、索引版本、集合或文档。迁移本身保留，不 downgrade 用户项目库。

## 14. 文档同步

实现完成但未验收时：

- `项目说明.md` 写“v0.7.0 实现完成，等待 Codex 验收”，明确未实现 v0.8/v1.4 能力。
- `docs/DEVELOPMENT_ROADMAP.md` 只勾选 ZCode 实施项，Codex 验收项保持空。
- 更新后端/前端 README、运行指南、API 文档、数据库设计、AI 架构、业务流程和 RAG 评估报告中与本版实际行为直接相关的部分。
- API 文档标注 v0.7 的 `quota:null`/`quota_remaining:null`，以及多知识库明确错误；不要伪称配额/路由/追问已实现。
- 记录 Prompt version、门控公式/初始阈值、为何 RRF 不作阈值、非思考模式原因、一次真实评测结果和 ZCode + DeepSeek 的实际使用情况。

不要修改本冻结指令；`AGENTS.md` 只有发现真实永久规则缺口时才可提出，不能擅改。

## 15. 预期主要文件范围

允许在需要时修改/新增以下直接相关路径：

```text
.env.example
AGENTS.md（只读）
backend/alembic/versions/0005_*.py
backend/app/ai/rag/**
backend/app/ai/providers/qwen.py
backend/app/api/routers/answers.py
backend/app/core/config.py
backend/app/core/errors.py
backend/app/db/models/{answer_run,retrieval_result,message_citation}.py
backend/app/db/models/__init__.py
backend/app/repositories/{answer_repository,conversation_repository,knowledge_base_repository}.py
backend/app/services/{answer_service,conversation_service}.py
backend/app/schemas/{answer,message}.py
backend/app/main.py
backend/database/schema.sql
backend/tests/**（仅相关新增/修改）
backend/README.md
backend/pyproject.toml
frontend/src/api/{answer-stream,client}.ts
frontend/src/stores/session.ts
frontend/src/types.ts
frontend/src/views/WorkspaceView.vue
frontend/src/__tests__/**（仅相关新增/修改）
frontend/package.json
frontend/package-lock.json
frontend/README.md
docs/API文档.md
docs/数据库设计.md
docs/AI架构设计.md
docs/业务流程说明.md
docs/RAG评估报告.md
docs/DEVELOPMENT_ROADMAP.md
项目说明.md
运行指南.md
```

允许增加必要的包 `__init__.py` 和小型 fixture。发现必须修改清单外生产文件、新增依赖、改变数据库/API/状态机/Prompt/阈值时，先按阻塞格式询问；不要自行扩张。

## 16. 自审与最终报告

自审逐项回答：

1. 是否存在无证据调用 Qwen、RRF 阈值、跨库暗选或错误伪装 fallback？
2. 是否有事务跨网络等待、异常未 rollback、终态仍 busy、断连后台任务或双终止事件？
3. 是否有未校验句段已发送、伪 Source ID、数字错配、未引用来源被展示？
4. 幂等重放是否完全不调用检索/模型且不新增消息？并发是否可能穿透？
5. SSE 是否真实增量、UTF-8/任意分片安全、ping 不取消上游、前端迟到事件不串会话？
6. 是否泄露 Key/URL/私有地址/Prompt/正文/分数/reasoning/SQL/堆栈？
7. 是否误做多轮、配额、路由、意图、追问、完整 Evidence Guard、PDF/OCR/多模态？
8. 真实 Qwen 调用次数是否最小、所有临时数据和进程是否精确清理？

最终只提交一份紧凑报告：

1. 文件与职责（按模块汇总，不逐个 `__init__.py`）。
2. 契约实现矩阵：接收/幂等、门控、Qwen、SSE、引用、状态与前端。
3. 自动检查精确命令与 pass/fail/skip 计数。
4. 真实联调矩阵，明确真实服务和替身；真实 Qwen 调用总次数、模型名、脱敏延迟/Token。
5. 自审发现与已修复项。
6. 清理、安全扫描、`git diff --check`。
7. 已知延期能力。
8. 完整 `git status --short`。

不要粘贴长成功日志、SQL、URL、问题/回答/证据正文或重复前一报告。未执行 Git 写操作、未开始 v0.8，报告后停止等待 Codex 验收。
