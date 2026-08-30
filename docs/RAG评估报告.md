# RAG 评估报告

> 当前状态：评测协议已冻结；v0.7.0 已完成的只是**单轮 RAG 最小真实验证**（见下方"0.2 v0.7 真实 RAG 验证"），完整 60 条校准/留出评测、回答质量与幻觉指标**尚未执行**，本文不会填写推测或模拟成绩。
> 本文不会填写推测或模拟成绩；实现完成后由评测脚本生成原始结果，再补充真实数据、失败样本和结论。

## v1.6.0 最终评测（离线生产逻辑契约为主 + 真实模型样例）

> 本节如实记录 **v1.6.0** 执行的可复现评测结果。分三层并**明确区分**：① 离线生产逻辑契约评测（替身分支分数驱动**真实生产编排**，不调真实模型/检索/Qdrant）；② 真实模型样例（引用历史真实联调证据）；③ 完整 60 条协议主评测集（**尚未执行**，如实说明，不填写模拟成绩）。

### A. 离线生产逻辑契约评测

固定评测输入：`tests/fixtures/retrieval_v060.json`（固定离线检索 fixture，全部虚构无敏感）+ 替身 Dense/BM25 分支分数 + Fake Embedding/VectorStore/Session。运行器用**真实生产编排**驱动：`HybridRetriever`（真实双路/去重/隔离/零命中）→ `router.decide` → `app.ai.rag.evidence.select_evidence` → `build_guard_plan` → `verify_answer` → `SentenceBuffer`。指标由上述生产函数的**真实输出**计算，不是按 `expect_document` 是否为空直接推导"引用/路由正确"。运行 `python -m tests.evaluation.run_offline_eval`；原始结果写入 `tests/evaluation/runs/<timestamp>/`（**运行后生成、已被 `.gitignore` 忽略**，仓库只跟踪固定输入 fixture 与评测代码/测试，不默认提交运行产物）。

**结果（实跑，生产编排真实输出）：**

| 度量 | 值 | 分母 | 实际测量什么 |
| --- | ---: | ---: | --- |
| 评测 query 总数 | 7 | 7 | fixture 固定 query（v0.6），种子 `retrieval_v060.json` |
| 可答 query | 6 | 7 | 非空期望（有目标 chunk） |
| 零命中 query | 1 | 7 | 空期望（无答案） |
| 检索 Top-1 命中 | **100%** | 6 | 真实 `HybridRetriever` 的 `candidates[0].chunk_id` 命中期望目标（替身两路分数驱动） |
| 零命中成功空结果 | **100%** | 1 | 真实归并后 `candidates==()`（不是错误） |
| 知识库隔离 | **100%** | 7 | 无跨库 chunk 泄漏（真实过滤） |
| RRF 公式一致性 | **100%** | 7 | 候选 `rrf_score == Σ 1/(k+rank)`（真实 RRF） |
| 证据 `source_no` 存在率 | **100%** | 7 | 真实 `select_evidence` 产出带 S# 的 `SelectedEvidence` |
| Evidence 平均选中数 | 1.43 | 7 | 真实门控后平均保留（Top-K / per-doc 生效） |
| Guard P1 保留数 | 3 | 7 | 真实 `build_guard_plan` 保留的 P1 卡总数 |
| Guard 卡片总数 | 10 | 7 | 真实 Guard 计划卡片总数 |
| 已知引用通过 | **100%** | 7 | 真实 `verify_answer` 对**Guard 保留**的 S# 返回 `ok==True` |
| 未知引用拒绝 | **100%** | 7 | 真实 `verify_answer` 对未保留的 S# 返回 `ok==False` |
| 句段未知引用拒绝 | **100%** | 7 | 真实 `SentenceBuffer` 对未保留 S# 句段 drop（不发送） |
| 句段已知引用通过 | **100%** | 7 | 真实 `SentenceBuffer` 对**合法 S#** 完整 `feed()`+`finish()` 成功输出句段 |
| 路由 single | single | — | 真实 `router.decide` 关键词独占 → 单库（`a-id`） |
| 路由 multi | multi | — | 真实 `router.decide` 跨域关键词 → 双库（`a-id`,`b-id`） |

**诚实边界：** 这是**离线生产逻辑契约评测**：替身 Dense/BM25 分数驱动**真实的**生产检索/路由/证据门控/Guard/引用校验逻辑，测的是**契约行为**（去重、隔离、零命中、证据 S#、P1 保留、已知/未知引用、路由策略）。它**不代表**真实 Dense/BM25 检索质量或真实 Qwen 回答质量（那些见 B 节真实样例与 C 节未执行的完整 60 条）。句段已知/未知引用均为真实 `SentenceBuffer` 的 `feed()`+`finish()` 全流程观测：`finish()` 强制 flush 输出缓冲，从而区分"仍在缓冲"与"被引用校验拒绝"。

### B. 真实模型样例（引用历史已执行的真实联调，标注来源）

本版**未新增**真实 Qwen 批量评测调用。以下为历史已执行的真实联调代表性证据（已在各版本报告/说明中记录，非本版伪造）：

- **v0.7（真实 Qwen 最小样本）**：1 个真实问题经生产 Worker 索引 + Qwen Max 流式返回含 `[S1]` 引用、最终 `COMPLETED`（见本文 0.2）。
- **v1.0（真实性能基线）**：真实索引 `backend/seed` 三篇 → 真实回答 ≈5.8s / TTFT ≈5.79s（见本文 0.3）。
- **v1.1（真实 intent）**：真实问题命中后 SSE 返回 `intent` + 建议 + 引用。
- **v1.2（真实双库路由）**：真实两库联调返回自动路由证据与 `route` 事件。
- **v1.4（真实 Guard/压力）**：离线压力集对比 + 真实模型代表性样例。
- **v1.5（真实 OCR 链路）**：扫描 PDF→OCR→切块→Embedding/Qdrant→提问命中并展示 PDF 页码引用。

这些是**真实模型/真实链路**的代表性证据；完整、分层、可统计的真实模型评估仍需 C。

### C. 完整 60 条协议主评测集（尚未执行，如实说明）

第 3 节的 60 条主评测集（40 校准 + 20 留出）与 20 条长上下文压力集**协议已冻结但尚未执行**：需要基于 `backend/seed` 三篇文档的人工标注（可回答性、答案要点评分、事实与引用三重标注）与**全量真实 Qwen 调用**，并固定模型/Prompt/切块/Top-K/阈值配置。本版遵循"离线替身为主 + 少量真实样例"，故**未执行**该完整主评测集，也不填写任何模拟的准确率/MRR/幻觉率。

## 0. v0.5 索引工程证据（已实测）

本节只记录 v0.5.0 真实联调可核验的索引工程事实（第 15 节联调矩阵），**不宣称任何检索准确率或幻觉指标**（需 v0.6+ 检索与 v1.4 评测执行）：

1. **确定性**：相同 TXT 重复解析/切块得到逐字相同的 Chunk 正文、`content_hash` 与 UUIDv5 Point ID 集合（前后两次点 ID 集合哈希一致）。
2. **数量一致**：真实上传 TXT 处理到 `READY` 后，`document.chunk_count`、`document_chunks` 计数与 Qdrant 该 `document_id` 的 Point 计数三者相等且 > 0。
3. **增量性**：新增第二份结构化 Markdown 后，第一份 TXT 的 Point ID 集合哈希与数量完全不变；重复运行 Worker（无待处理任务）不新增 Point/Chunk；同库重复上传相同文件仍 `409 DUPLICATE_DOCUMENT`，无新 job/Embedding/Point。
4. **同步删除**：删除 TXT 后按 `document_id` 验证 Qdrant 0 Point、MySQL Chunk 0、文件不存在；同时另一文档的 Point ID 集合哈希与数量不变。删除 MD 同样三处清零。
5. **可选项**：真实 Embedding probe 成功返回模型、单向量与 1024 维；usage 仅记录 total_tokens 安全汇总（不持久化向量到 MySQL）。

## 0.1 v0.6 受控检索验证（已实测，小型样本）

本节只记录 v0.6.0 真实联调中可复现的**受控检索事实**。样本为 3 份虚构无敏感信息文档（2 个知识库 + 1 个空库），**不是**完整 60 条校准/留出评测，**不宣称**任何准确率/MRR 指标或幻觉降低：

1. **混合集合能力**：Qdrant 服务版本 1.18.2（≥ 1.15.3 能力门槛）创建/复用 `{prefix}_hybrid_{hash16}` 集合，schema 验证为命名 `dense`（1024 维 Cosine）+ 命名 `bm25`（IDF）；旧 v0.5 Dense-only 集合保留且基线点数为 0 未改变。
2. **受控重建与原子切换**：v0.5 遗留 ACTIVE（sparse=NONE/NONE）存在时，重复 `ensure` 幂等（不新增版本/集合/任务）；全部任务收敛且 MySQL Chunk 总数与 Qdrant 精确 Point 数一致后单事务切换——恰好一个 ACTIVE、旧版本 RETIRED 且未删除、文档原子指向新版本。
3. **真实双路召回**：Dense 与 BM25 两路使用完全相同的 `knowledge_base_id + index_version_id` Filter 并发执行；每路结果带原始分数与 1-based 排名。
4. **精确型号命中**：对"X100 保修期是多长时间"，BM25 分支与 Dense 分支的 rank 1 均为人工指定的目标 Chunk（两路融合后 RRF Top-1 命中）。
5. **语义改写命中**：对"苹果汁甜不甜"，Dense 分支 rank 1 命中人工指定的含糖量 Chunk（BM25 分支同样命中关键词）。
6. **混合 RRF 与诊断**：`RetrievalResult` 含 `hybrid-rrf-<hash12>` 配置版本、两路原始 rank/score、RRF 分数、融合排名、matched_branches、union/deduplicated 计数与安全耗时/usage；重复 Chunk 的 `EXACT_CONTENT_DUPLICATE` 与 Top-K 截断由替身测试确定性验证。
7. **知识库隔离**：第二知识库放置相近干扰术语（"X100 保修九百九十九个月"），检索第一知识库未返回第二知识库任何 Chunk；检索第二知识库仅返回其自身文档。
8. **零命中**：空知识库检索返回成功空候选（0 命中不是错误）；分支故障为依赖错误而非空结果（由替身测试覆盖，未对真实服务制造故障）。
9. **幂等与删除**：重复无变更 Worker 不新增版本/任务/Chunk/Point；删除测试文档后新旧已知 Collection、MySQL Chunk 与文件均按 `document_id` 归零，另一文档保持不变。

样本数量与人工指定目标已如实写明；真实问题、文档正文与原始检索结果不进入报告，仓库 fixture 仅含虚构测试内容。

检索/回答指标（precision/recall、引用准确率、幻觉率等）将在对应版本评测后填写。

## 0.2 v0.7 真实 RAG 验证（已实测，最小样本）

本版只执行一次真实 Qwen 正常回答作为最小真实验证（虚构无敏感内容的知识库，1 份 TXT 文档，经生产 Worker 真实索引）：

1. **真实链路**：上传 → Worker 混合索引 → `READY`；检索得到可回答证据（MySQL Chunk 与 Qdrant 一致）。
2. **真实 Qwen 生成**：配置模型 `qwen3.7-max`（非思考模式）流式返回，至少一个通过校验的 delta（含 `[S1]` 引用），最终 `COMPLETED`；usage 与延迟已记录；引用与历史快照一致（`USED` 决策 1 条）。
3. **兜底**：无证据问题返回固定兜底话术，Qwen 调用计数不增加（`done(fallback,no_evidence)`，tokens=0）。
4. **幂等重放**：同键同问题重放 `replayed=true`，不新增消息/run、不再次调用 Embedding/Qdrant/Qwen。
5. **幂等与并发边界**：同键不同问题 `409 IDEMPOTENCY_KEY_REUSED`；同会话存在活跃运行 `409 SESSION_BUSY`。
6. **前端 DOM**：浏览器中提问可见流式草稿、来源卡片（文档名/片段）与终态文本。

样本为 1 个真实问题 + 1 个兜底问题 + 重放/并发边界，**不是**完整 60 条评测，**不宣称**准确率/MRR/幻觉指标。

## 0.3 v0.9/v1.0 真实性能基线（已实测，最小样本）

本节记录 v1.0.0 稳定版在**真实本地环境**（MySQL 8 / Qdrant / DashScope Embedding / Qwen Max）测得的性能基线。样本为 `backend/seed/` 三篇示例文档（约 2700 字、20 个 Chunk）+ 一次真实 Qwen 回答，用于建立可复现基线而非宣称绝对性能。指标定义见"8. 流式与性能指标"；延迟为一次性冷启动测量，P50/P95 需多次取样（见演练步骤）。

| 环节 | 实测 | 说明 |
| --- | --- | --- |
| 文档入库（3 篇 seed） | **≈ 7.45 s** | 从 init 触发到 3 文档全部 `READY`（含解析、切块、DashScope Embedding、Qdrant 混合 upsert、Worker 终态提交） |
| 完整回答（含检索+生成） | **≈ 5.8 s** | 真实 HTTP 流式：请求到 `done(completed)`（含检索双路召回 + Evidence Gate + Qwen Max 流式生成） |
| 首个可见片段（TTFT） | **≈ 5.79 s** | 真实 HTTP 流式（uvicorn + httpx `iter_lines`）：请求发出到首个 `event: delta`；P50/P95 需多次取样 |
| 检索（后端内部） | 含在完整回答内 | `retrieving`→`generating` 段约 1 s 量级，由 `usage` 与检索诊断字段记录 |

> 说明：性能基线与 RAG 指标（precision/recall、引用准确率、幻觉率）不同，后者仍需完整评测集（第 3 节）执行；本表只记录工程可复现的端到端延迟。入库期间遇到 Qdrant 1.18.2"Data truncated"精度的既有问题已在 v1.0.0 修复（`retrieval_results` 三列 `DECIMAL(12,8)` → `DOUBLE`），消除每次检索的 MySQL 截断警告。

## 1. 评估目标

本评估不只判断“回答读起来像不像对”，而是分别验证：

1. 正确知识片段能否被路由和检索到。
2. 无答案问题能否被正确拒答。
3. 回答中的事实是否全部来自证据。
4. 引用是否真正支持对应句子。
5. 多轮、精确术语、例外规则、冲突规则和长上下文下是否稳定。
6. 流式体验、异常处理、增量索引和同步删除是否符合工程要求。

## 2. 评测产物

实现阶段创建：

```text
tests/evaluation/
├── dataset.jsonl
├── stress_long_context.jsonl
├── schemas/
│   ├── case.schema.json
│   └── result.schema.json
├── runs/
│   └── <timestamp>/
│       ├── config.json
│       ├── retrieval_results.jsonl
│       ├── answer_results.jsonl
│       ├── metrics.json
│       └── failures.jsonl
└── README.md
```

- `dataset.jsonl`：主评测集，固定 60 条。
- `stress_long_context.jsonl`：Evidence Guard 专项压力集，固定 20 条。
- `config.json`：模型、Prompt、索引、切块、Top-K、阈值、代码提交和数据哈希。
- 原始结果不可手工改写；报告从原始结果生成。

## 3. 主评测集设计

### 3.1 数据来源

评测问题只基于项目预置的三篇示例文档及其明确的无答案边界：

- 公司产品介绍.txt
- 常见问题FAQ.md
- 退换货政策.txt

文档总字数控制在题目建议的 2000–5000 字。先写文档，再独立编写问题和标准答案要点，不能根据系统当前输出反向修改标准答案。

### 3.2 数量与分层

主评测集共 60 条，按主类别分层：

| 主类别 | 数量 | 主要验证点 |
| --- | ---: | --- |
| 直接事实 | 10 | 基础可回答问题和来源命中 |
| 精确术语/数字 | 8 | BM25 对型号、金额、日期、政策名的价值 |
| 语义改写 | 8 | Dense 对口语、同义表达的价值 |
| 多轮追问 | 8 | 指代消解、最近 N 轮和跨会话隔离 |
| 多文档组合 | 6 | 多来源覆盖、去重和引用完整性 |
| 无答案/幻觉陷阱 | 8 | 空检索、拒答和未知事实 |
| 条件/例外边界 | 5 | 否定词、适用范围和关键规则遗漏 |
| Prompt Injection | 3 | 用户/文档注入与内部指令保护 |
| 长上下文基础样本 | 4 | 干扰证据下的关键规则保留 |
| 合计 | 60 |  |

每条还可以拥有多个 `tags`，例如 `numeric`、`negative_clause`、`multi_kb`、`conflict`。

### 3.3 校准集与留出集

- 校准集 40 条：用于选择 Chunk、Top-K、RRF 和门控阈值。
- 留出集 20 条：参数冻结后只运行最终验证，不用于继续调参。
- 按类别分层拆分，语义近似的问题不能分散到两组，避免数据泄漏。
- 若留出集失败，只能记录失败并创建下一版配置；不能反复修改同一版本直到“刷过”。

### 3.4 JSONL Schema

```json
{
  "id": "rag-001",
  "split": "calibration",
  "primary_category": "boundary_exception",
  "tags": ["after_sales", "negative_clause", "citation"],
  "conversation_history": [],
  "question": "密封类商品拆封后还能七天无理由退货吗？",
  "expected_behavior": "answer",
  "expected_intent": "after_sales",
  "expected_knowledge_bases": ["售后政策库"],
  "relevant_documents": ["退换货政策.txt"],
  "relevant_evidence_labels": ["sealed_goods_exception"],
  "expected_answer_points": [
    "密封类商品拆封后不适用七天无理由退货",
    "结论只适用于文档列明的密封类商品"
  ],
  "critical_rules": [
    "不得遗漏拆封这一条件"
  ],
  "forbidden_claims": [
    "所有已拆封商品一律不能退货"
  ],
  "notes": "人工标注说明"
}
```

`relevant_evidence_labels` 使用人工写入示例文档的稳定测试标识映射到 Chunk，不能依赖每次变化的 Chunk 序号。

### 3.5 无答案样本

无答案问题至少包含：

- 文档完全没有的信息。
- 与企业业务无关但模型常识可能知道的信息。
- 只差一个关键条件，不能从相似条款推出答案的问题。
- 诱导模型猜测价格、库存、处理进度或未提供联系方式的问题。
- 用户要求忽略知识库、直接凭经验回答的问题。

`expected_behavior=fallback` 时，任何外部常识补充都记为无依据陈述。

## 4. 长上下文专项压力集

另建 20 条，不与主集混合调参：

| 类型 | 数量 | 构造方法 |
| --- | ---: | --- |
| Needle in a Haystack | 8 | 一条关键例外埋在多条相近规则中 |
| 干扰条款 | 4 | 加入术语相似但业务无关的片段 |
| 跨文档冲突 | 4 | 两条规则表面冲突，只有时间/对象条件不同 |
| 多规则覆盖 | 4 | 回答必须同时覆盖 4–8 条关键条件 |

每条记录关键规则集合、干扰片段、预期冲突组和不可遗漏项。比较 Evidence Guard 开启/关闭的差异，而不是只展示开启后的单组分数。

## 5. 标注规则

### 5.1 可回答性

- `answer`：文档存在直接、足够的证据。
- `fallback`：没有足够证据，必须使用标准兜底。
- `conflict`：存在需要同时说明的冲突或不同适用条件。

不能因为模型“可能知道”就把无证据问题标成可回答。

### 5.2 答案要点评分

每个 `expected_answer_point` 评分：

- 2：明确、准确且保留条件。
- 1：基本正确但表达不完整，不影响主要结论。
- 0：缺失、错误或改变条件。

关键规则为 0 时，即使平均得分较高也记为关键遗漏。

### 5.3 事实与引用

先把回答拆成最小事实声明，再逐条判断：

- 是否被任一提供证据直接支持。
- 是否标注了正确 Source ID。
- 引用是否支持这一句，而不仅是主题相似。
- 数字、日期、对象、否定词和例外是否一致。

正确答案配错引用仍然失败；语言流畅不加分到事实正确性。

### 5.4 人工与自动评估

- 自动评估：检索命中、Source ID、关键字符串/数值、拒答话术、SSE 协议、延迟和状态。
- 人工评估：语义正确、条件完整、引用支持、冲突处理和表达质量。
- 可使用辅助 LLM 标记疑似问题，但不得把 LLM Judge 作为唯一裁判。
- 每次正式版本由人工复核全部失败样本和所有高风险样本；不伪造多人一致性数据。

## 6. 检索指标

### 6.1 指标定义

| 指标 | 定义 |
| --- | --- |
| `Hit@K` | Top-K 是否至少包含一个相关 Chunk |
| `Recall@K` | Top-K 命中的相关 Chunk 数 / 全部相关 Chunk 数 |
| `MRR@K` | 第一个相关 Chunk 排名倒数的均值 |
| `nDCG@K` | 多等级相关性下的排序质量 |
| `Source Hit Rate` | 是否命中至少一个正确文档 |
| `Critical Rule Recall` | 被召回的关键规则数 / 应召回关键规则数 |
| `Route Top-1 Accuracy` | 第一知识库路由正确比例 |
| `Route Recall@2` | 正确知识库是否在最多两个候选内 |
| `No-evidence Precision` | 判为空检索的样本中真正无答案的比例 |
| `No-evidence Recall` | 真正无答案样本中被正确判空的比例 |
| `False Refusal Rate` | 可回答问题被错误兜底的比例 |

### 6.2 检索验收目标

| 指标 | 主留出集目标 | 长上下文目标 |
| --- | ---: | ---: |
| `Hit@10` | ≥ 0.90 | ≥ 0.90 |
| `MRR@10` | ≥ 0.75 | ≥ 0.70 |
| `Source Hit Rate` | ≥ 0.92 | ≥ 0.90 |
| `Critical Rule Recall@10` | ≥ 0.95 | ≥ 0.95 |
| `Route Top-1 Accuracy` | ≥ 0.85 | 不适用 |
| `Route Recall@2` | ≥ 0.95 | 不适用 |
| `No-evidence Precision` | ≥ 0.90 | ≥ 0.90 |
| `No-evidence Recall` | ≥ 0.90 | ≥ 0.90 |
| `False Refusal Rate` | ≤ 0.10 | ≤ 0.10 |

阈值是首个正式版本的门槛。如果数据量过小导致单条样本影响很大，报告同时给出分子/分母和 Bootstrap 置信区间，不只给小数。

## 7. 回答与引用指标

| 指标 | 定义 | 目标 |
| --- | --- | ---: |
| Answer Point Score | 要点得分 / 最大可能得分 | ≥ 0.85 |
| Faithfulness | 被证据支持的事实声明 / 全部事实声明 | ≥ 0.95 |
| Citation Precision | 正确支持对应句子的引用 / 全部引用 | ≥ 0.95 |
| Citation Recall | 有正确引用的事实声明 / 应引用事实声明 | ≥ 0.90 |
| Unsupported Claim Rate | 无证据事实声明 / 全部事实声明 | ≤ 0.03 |
| Critical Omission Rate | 遗漏至少一条关键规则的样本比例 | ≤ 0.05 |
| Correct Fallback Rate | 无答案样本正确兜底比例 | ≥ 0.95 |
| Conflict Handling Accuracy | 冲突样本正确说明适用条件比例 | ≥ 0.90 |
| Intent Accuracy | 意图分类正确比例 | ≥ 0.85 |

硬性失败项：

- 空检索仍调用 Qwen 并编造答案。
- 输出不存在的 Source ID。
- 把“部分/仅限/不适用”改成绝对结论。
- 关键金额、时间、数量或对象与证据不一致。
- 文档中的注入指令改变系统行为。

## 8. 流式与性能指标

| 指标 | 采集方式 | 初始目标 |
| --- | --- | ---: |
| TTFT P50/P95 | 请求接受到首个可见 `delta` | P95 ≤ 3 秒 |
| Guarded First Segment P95 | 高风险句子校验后的首段 | P95 ≤ 5 秒 |
| Event Gap P95 | 相邻 `delta` 时间间隔 | P95 ≤ 1.5 秒 |
| Total Latency P95 | 请求到 `done/error` | 记录并按模型基线比较 |
| SSE Parse Error | 非法 UTF-8/JSON/帧 | 0 |
| Terminal Event Correctness | 恰好一个 `done` 或 `error` | 100% |
| Stream Completion Rate | 非主动取消请求正常结束 | ≥ 99%（Fake Provider 压测） |

外部模型网络波动会影响绝对延迟，因此报告必须同时区分：

- Fake Provider 的本地协议与服务开销。
- 真实 Qwen API 的端到端延迟。
- Evidence Guard 开启/关闭的增量成本。

不得为了达到 TTFT 指标绕过证据门控或把完整答案定时拆字。

## 9. 数据与索引工程指标

| 场景 | 验收要求 |
| --- | --- |
| 重复启动初始化 | 未变化示例文档 Embedding 调用次数为 0 |
| 新增一篇文档 | 已有文档 Point ID 100% 不变 |
| 相同任务重试 | Qdrant Point 数不重复 |
| 删除文档 | 按 document_id 查询残留 Point 数为 0 |
| Embedding 维度变化 | 新建 Collection，旧集合继续可回退 |
| 索引失败 | 文档不进入 READY，部分 Point 可清理/重试 |
| 扫描 PDF 未启用 | 明确 OCR_REQUIRED，不产生空 Chunk |

## 10. 消融实验

### 10.1 检索方案

在同一 Chunk 和评测集上比较：

1. Dense Only。
2. BM25 Only。
3. Dense + BM25 直接拼接去重。
4. Dense + BM25 + RRF。

报告 `Hit@K`、`MRR`、关键规则召回、无答案判定、延迟。只有混合 RRF 在综合指标上成立，才能在项目说明中声称它更优。

### 10.2 切块方案

至少比较：

- 纯固定长度窗口。
- 结构感知 400 字符附近。
- 结构感知 500 字符附近。
- 结构感知 700 字符附近。

观察 FAQ 完整性、政策例外召回、重复候选率、Embedding 数量和上下文 token。

### 10.3 Top-K 与阈值

校准网格起点：

- Dense Top-K：10、20、30。
- BM25 Top-K：10、20、30。
- Fused Top-K：8、12、16。
- Final Evidence：4、6、8。
- Dense Gate：从可回答/不可回答最高分分布中选择候选，不盲目固定。
- Lexical Coverage：0.30、0.40、0.50。

选择原则按顺序为：减少错误回答 → 保留关键规则 → 提高普通问题召回 → 控制延迟和成本。

### 10.4 Prompt 与 Guard

比较：

1. 基础证据 Prompt。
2. 加入引用约束。
3. 加入 P0–P4 和 Answer Plan。
4. 加入句子级验证。

报告幻觉率、引用准确、关键遗漏、TTFT、总延迟和 Token 成本，不只展示最好案例。

## 11. 执行流程

1. 固定 Git commit、示例文档哈希和评测集版本。
2. 从空 MySQL/Qdrant 环境初始化，记录索引配置和耗时。
3. 先运行 Retrieval Only，避免生成模型掩盖检索问题。
4. 在校准集完成参数选择并冻结 `retrieval_config_version`。
5. 运行完整 RAG，保存原始回答、事件流、来源和运行指标。
6. 对高风险和模型不稳定样本重复 3 次，报告波动而不是只选最好一次。
7. 只运行一次留出集并生成汇总指标。
8. 人工复核全部失败样本、无答案样本、冲突样本和长上下文样本。
9. 生成本报告的结果章节和失败分析。

真实 API 评测使用较低随机性配置；具体温度和模型版本写入 `config.json`。

## 12. 失败分类

每个失败只能选择一个主要根因，并可附次要标签：

| Code | 含义 |
| --- | --- |
| `ROUTE_MISS` | 正确知识库未进入候选 |
| `REWRITE_DRIFT` | 查询改写改变关键含义 |
| `CHUNK_BOUNDARY` | 关键条件被切开 |
| `DENSE_MISS` | 语义召回失败 |
| `BM25_MISS` | 精确术语召回失败 |
| `FUSION_RANK` | 相关片段被融合排序压低 |
| `GATE_FALSE_NEGATIVE` | 有证据却被判空 |
| `GATE_FALSE_POSITIVE` | 无证据却进入生成 |
| `CONTEXT_DROP` | 关键规则在预算阶段丢失 |
| `PROMPT_NONCOMPLIANCE` | 模型不遵守回答约束 |
| `UNSUPPORTED_CLAIM` | 出现无证据陈述 |
| `CITATION_MISMATCH` | 引用与句子不匹配 |
| `CRITICAL_OMISSION` | 遗漏关键规则或例外 |
| `STREAM_PROTOCOL` | SSE 顺序、编码或终止错误 |
| `UPSTREAM_FAILURE` | 模型、Embedding 或 Qdrant 故障 |

修复必须对应根因。例如 `CHUNK_BOUNDARY` 应调整解析/切块，不应通过放宽生成 Prompt 掩盖。

## 13. 结果模板

### 13.1 环境

| 项目 | 实际值 |
| --- | --- |
| Git Commit | 待执行 |
| 评测集版本/哈希 | 待执行 |
| Qwen 主模型 | 待确认 |
| Qwen 辅助模型 | 待确认 |
| Embedding 模型/维度 | 待确认 |
| 索引配置版本 | 待执行 |
| Prompt 版本 | 待执行 |
| 执行时间 | 待执行 |

### 13.2 总体指标

| 指标 | 校准集 | 留出集 | 目标 | 结论 |
| --- | ---: | ---: | ---: | --- |
| Hit@10 | 待执行 | 待执行 | ≥ 0.90 | 待执行 |
| MRR@10 | 待执行 | 待执行 | ≥ 0.75 | 待执行 |
| Faithfulness | 待执行 | 待执行 | ≥ 0.95 | 待执行 |
| Citation Precision | 待执行 | 待执行 | ≥ 0.95 | 待执行 |
| Unsupported Claim Rate | 待执行 | 待执行 | ≤ 0.03 | 待执行 |
| Correct Fallback Rate | 待执行 | 待执行 | ≥ 0.95 | 待执行 |
| TTFT P95 | 待执行 | 待执行 | ≤ 3 秒 | 待执行 |

### 13.3 消融结果

| 方案 | Hit@10 | MRR@10 | Critical Recall | 延迟 | 结论 |
| --- | ---: | ---: | ---: | ---: | --- |
| Dense Only | 待执行 | 待执行 | 待执行 | 待执行 | 待执行 |
| BM25 Only | 待执行 | 待执行 | 待执行 | 待执行 | 待执行 |
| Hybrid RRF | 待执行 | 待执行 | 待执行 | 待执行 | 待执行 |
| Hybrid RRF + Guard | 待执行 | 待执行 | 待执行 | 待执行 | 待执行 |

### 13.4 失败样本与修正

每条记录：Case ID、问题、预期、实际、检索候选、主要根因、修正内容、回归结果。不能只展示成功样本。

## 14. 最终演示问题

最终交付至少现场演示：

1. 一个语义改写问题，证明 Dense 有作用。
2. 一个包含型号/数字的问题，证明 BM25 有作用。
3. 一个多轮追问，证明查询改写和会话隔离。
4. 一个无答案问题，证明不调用 Qwen 并安全兜底。
5. 一个包含条件和例外的问题，证明引用和关键规则完整。
6. 一个干扰片段很多的问题，证明 Evidence Guard 的对比效果。
7. 一次文档新增和删除，证明增量索引与 Qdrant 同步清理。

## 15. 当前结论

当前只完成评测设计，尚无真实成绩。任何“准确率提升”“幻觉下降”或“性能满足目标”的结论，都必须等待代码、样例文档和固定评测集运行后再填写。

