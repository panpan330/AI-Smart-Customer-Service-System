# Development Roadmap

> 本文是项目的开发控制面，用于约束版本范围、验收门槛和 AI 编程工具的工作边界。  
> 状态：架构基线 v1，后续只有在测试或需求证据表明需要调整时才修改。

## 1. 项目成功标准

本项目不是一个普通聊天页面，而是一套可以被复现、测试和解释的企业级 RAG 智能客服系统。最终交付必须同时满足以下条件：

1. 用户可以完成注册、登录、会话管理、历史查询和回答反馈。
2. 管理员可以上传、查看和删除知识库文档，文档状态清晰且向量数据同步变化。
3. 问答链路完整经过查询理解、混合检索、证据筛选、Prompt 构造、通义千问生成和 SSE 流式返回。
4. 回答只使用检索证据，空检索必须直接返回固定兜底话术，引用能够追溯到文档和片段。
5. 支持最近 N 轮上下文、500 字限制、每日可配置配额及外部服务异常处理。
6. 通过可复现的评测集证明检索、引用、拒答、抗幻觉和关键规则召回效果。
7. 仓库不包含真实密钥，可以由面试官按照运行指南从全新环境启动。

## 2. 已冻结的技术基线

| 层级 | 决策 |
| --- | --- |
| 前端 | Vue 3、TypeScript、Vite |
| 后端 | Python、FastAPI、REST + SSE |
| 业务数据库 | MySQL |
| 向量与稀疏检索 | Qdrant，Dense Vector + BM25 |
| 检索融合 | 两路并行召回，使用 RRF 融合；相关性门控单独处理 |
| 生成模型 | 通义千问 API，具体模型通过环境变量配置 |
| Dense Embedding | 阿里云百炼 DashScope 原生 HTTP API；`qwen3.7-text-embedding`，1024 维 |
| RAG 实现 | 直接调用模型和数据库 SDK，自行实现核心流程，不使用黑盒 Chain |
| 流式协议 | 后端 POST SSE；前端使用 Fetch + ReadableStream 消费 |
| 开发运行 | 按组件选择最合适的环境：能在 Windows 稳定运行且便于调试的组件优先原生运行；Linux/容器版本更成熟或安装隔离更有价值的组件运行在 Ubuntu Docker；全部地址通过环境变量配置 |

`v0.5.0` 首版索引参数冻结为：`qwen3.7-text-embedding`、1024 维、结构感知目标 500 字符、最大 700、最小 80、Overlap 100；这些值同时进入索引配置哈希，变更时不得复用旧 Collection。Dense/BM25 Top-K、最终证据数量、相关性阈值、历史轮数和 Qwen 生成模型仍需在后续对应版本通过评测冻结。

### 2.1 已验证的开发环境拓扑

| 组件 | 开发环境 | 约束 |
| --- | --- | --- |
| 项目源码、Git | Windows | 项目根目录使用英文路径；不依赖 Reasonix 本地元数据 |
| Vue、Vite、Node.js、浏览器 | Windows 原生 | 不制作无必要的前端 Docker 镜像 |
| FastAPI、Python、文档解析与入库 Worker | Windows 原生 | 使用项目虚拟环境，不把解释器路径写入代码 |
| MySQL 8 | Windows 原生 | 只通过环境变量连接并使用独立项目数据库；当前本地开发允许复用已有管理员账号，生产部署建议改用最小权限账号 |
| 上传文件与本地运行数据 | Windows 原生 | 目录可配置并由 Git 忽略 |
| Qdrant 1.18.2 | Ubuntu VM 上的独立 Docker 容器 | 本项目使用独立容器、独立数据卷和独立宿主机端口；不得操作同一 VM 上其他项目的容器或数据卷 |
| RRF、证据门控、Prompt 与 SSE 编排 | Windows FastAPI 进程 | 属于应用业务逻辑，不下沉到容器脚本 |
| 通义千问、DashScope Embedding | 外部 API | Key 只保存在本地 `.env`；Dense 模型已冻结为 `qwen3.7-text-embedding` 1024 维，Qwen 生成模型后续冻结 |
| OCR（后续版本） | 待实测后决定，倾向 Ubuntu Docker | 不在核心版本前引入 |

仓库和公开文档不记录开发机私有 IP、登录凭据或真实 API Key。面试官可以把 Qdrant 部署在任意主机，只需修改 `QDRANT_URL`；代码不得依赖固定网络拓扑。

## 3. 总体架构边界

```mermaid
flowchart LR
    U[Vue Web] -->|REST / POST SSE| A[FastAPI API]
    A --> S[Application Services]
    S --> M[(MySQL)]
    S --> R[RAG Orchestrator]
    R --> Q[(Qdrant)]
    R --> E[Embedding API]
    R --> L[Qwen API]
    W[Ingestion Worker] --> M
    W --> Q
    W --> E
    A --> F[(Document Storage)]
    W --> F
```

核心边界如下：

- API 层只负责认证、校验、权限和协议转换，不承载 RAG 业务逻辑。
- Application Service 负责用例编排和事务边界。
- Repository 负责 MySQL 持久化，不允许 AI 模块直接拼接业务 SQL。
- RAG Orchestrator 负责查询改写、检索、证据治理、Prompt、流式生成和引用解析。
- Provider 接口隔离 Qwen、DashScope Embedding 和 Qdrant，便于替换模型及编写测试替身。
- 文档入库异步执行；上传接口只创建文档和任务，Worker 负责解析、切块和索引。
- MySQL 保存业务事实和状态，Qdrant 保存可重建的检索索引；两者通过稳定的 document_id/chunk_id 关联。

## 4. 不可破坏的工程规则

1. 浏览器不得持有或直接调用任何 LLM、Embedding 或 Qdrant 凭据。
2. 所有配置来自环境变量；真实 `.env` 永不提交，`.env.example` 只放占位值。
3. 每个 Chunk 使用稳定 ID，并记录文档、页码/标题、序号、内容哈希和索引版本。
4. RRF 分数只用于排序，不能冒充语义相似度；是否“有足够证据”由单独的门控规则决定。
5. 无有效证据时不调用生成模型，直接返回统一兜底话术。
6. 只展示回答实际引用的来源，不能把所有召回片段都当作引用。
7. SSE 必须来自模型的真实增量输出，不能把完整答案用定时器伪装成流式。
8. 文档删除必须同步处理 Qdrant 数据；失败任务必须可重试且不能静默留下脏状态。
9. 模型、切块或检索配置变更必须记录索引版本；Embedding 模型/维度变更必须重建新集合。
10. 每个版本只能在当前执行代理完成自动测试、真实联调和自我代码审查，并由 Codex 对验收证据确认后进入下一版。

## 5. 小版本路线

### D0：架构与契约冻结（已完成）

范围：版本路线、数据库 ER/状态机、REST/SSE 契约、RAG 设计和评测设计。

退出条件：核心表、跨存储 ID、主要状态迁移、接口输入输出、SSE 事件顺序、RAG 各步骤及异常行为都不存在关键歧义。

非目标：不编写业务实现，不决定尚未经过评测的阈值和模型版本。

### v0.1.0：仓库与可运行骨架

范围：最终目录骨架、配置加载、Windows 原生 MySQL 与 Ubuntu Docker Qdrant 连接、FastAPI 健康检查、Vue 空壳页、后端/前端最小测试和启动说明。当前版本中 FastAPI、Vue、MySQL 适合 Windows 原生运行，Qdrant 适合在 Ubuntu Docker 运行；后续组件继续按相同原则评估。

退出条件：全新克隆后复制 `.env.example` 并按运行指南安装依赖，可以分别启动后端和前端；前端能展示后端、MySQL、Qdrant 的健康状态；测试命令通过。Qdrant 可连接既有服务，也可按单独的 Docker 启动说明运行。

非目标：用户、知识库、RAG 业务；不为能够稳定原生运行的组件无必要制作 Docker 镜像，不进行整套应用容器化部署。

### v0.2.0：用户认证闭环

范围：邮箱或手机号注册/登录、密码哈希、JWT、当前用户接口、前端注册登录页和路由保护。

退出条件：两种账号类型、重复账号、错误密码、未授权访问和正常登录均有测试；日志不泄漏密码或 Token。

### v0.3.0：会话、消息与反馈闭环

范围：创建会话、会话分页列表、详情、消息持久化、点赞/踩及可选文字反馈、前端历史与反馈交互。

退出条件：只能访问自己的数据；消息顺序稳定；同一用户对同一 AI 消息的反馈可更新或取消且不会重复。

### v0.4.0：知识库元数据与异步任务

范围：多知识库基础表、TXT/MD 上传、文档列表和状态、文件存储、入库任务模型、Worker 骨架、删除状态机。

退出条件：上传立即返回任务标识；Worker 状态机通过可注入处理器和真实 MySQL 任务联调证明可从处理中进入就绪或失败；在 v0.5 真实索引处理器加入前，生产 Worker 不领取未绑定的 INDEX 任务，不伪造向量化成功；非法格式、重复文件、失败重试和真实文件删除行为明确。

非目标：这一版只验证任务闭环，不接真实 Embedding。

### v0.4.1：执行代理交接与版本元数据校正

范围：新增仓库级 `AGENTS.md`，验证 ZCode + DeepSeek 可以按 Codex 冻结规格完成受控写入、完整回归、自审与证据报告；统一当前后端、前端和文档版本元数据，修正运行指南陈旧标题与健康检查示例。

退出条件：所有当前发布面一致为 `0.4.1`；历史版本记录和依赖版本未被机械替换；业务逻辑、数据库与外部服务状态不变；完整自动回归及只读健康冒烟通过。

非目标：不修改产品行为，不新增依赖/迁移，不启动 v0.5 文档解析、Embedding 或 Qdrant 写入。

### v0.5.0：文档解析、切块与 Dense 索引

范围：TXT/MD 解析清洗、稳定切块、DashScope `qwen3.7-text-embedding` Provider、Qdrant 1024 维 Dense Vector、真实 INDEX Worker、增量索引和跨 MySQL/Qdrant/文件的同步删除。

退出条件：相同文件与相同索引配置不会重复向量化；变更文件只重建自身数据；删除后按 document_id 无残留；Provider 可用测试替身离线测试。

### v0.6.0：BM25 混合检索

范围：使用 Qdrant 原生 `qdrant/bm25`、`multilingual` tokenizer 与 IDF Modifier 建立新的命名 Dense + BM25 Sparse 混合集合；通过可恢复重建和原子 ACTIVE 切换从 v0.5 Dense-only 索引迁移；查询侧使用 DashScope `text_type=query`，并行召回两路候选，在应用层执行可解释、确定性的 RRF、精确去重和内部检索诊断。

退出条件：旧 Dense 集合不被原地破坏或删除；重建失败继续使用旧 ACTIVE，完整成功才切换；精确型号/数字问题和语义改写问题均能命中；两路原始分数/排名、融合排名、去重原因和检索配置版本可观察；任一路失败不能伪装为空检索；没有把 RRF 分数当相似度阈值。

### v0.7.0：核心 RAG 与真实 SSE

范围：在 v0.6 混合检索上实现单轮证据门控、受控证据选择、Prompt 构造、Qwen Max 非思考模式真实流式调用、POST SSE、幂等接收与会话互斥、回答/检索轨迹/引用快照持久化、空检索固定兜底和最小聊天 UI。问答入口同时执行 500 字硬限制；每日配额及其上海时区并发语义仍由 v0.8 完成。

退出条件：模型产出的首个通过引用校验的片段立即显示，不能等待完整答案或伪造流式；正常、空检索、模型超时、模型限流、幂等重放、并发提问和客户端断开都有确定行为；无证据不调用 Qwen；历史中的引用能够定位当时的文档与片段快照。

本版明确不是完整 Evidence Guard：只做确定性相关性门控、证据数量/单文档上限和流式引用安全校验，不做分层摘要、规则分类、冲突分组、辅助模型验证或自动改写。完整大上下文治理仍在 v1.4。

### v0.8.0：多轮、配额与可靠性

范围：最近 N 轮上下文、面向检索的查询改写、500 字限制、用户每日 100 次可配置配额、上海时区边界、超时/重试/熔断式降级。

退出条件：跨会话不串上下文；追问能够独立检索；并发请求不能绕过配额；失败请求的计数口径有测试。

### v0.9.0：完整用户端与普通 PDF

范围：聊天、历史、引用、反馈、知识库管理的完整前端体验；文本型 PDF 解析；三篇 2000–5000 字示例知识文档和幂等初始化。

退出条件：用户不依赖 Swagger 即可完成全部核心流程；首次启动可直接测试，重复启动不重复向量化；扫描 PDF 给出可理解的失败提示。

### v1.0.0：核心候选版

范围：核心链路回归、性能基线、错误体验、必要文档和一次全新环境演练。

退出条件：必做需求全部通过，关键路径无已知高优先级问题。此版本作为“主要版本”基线，之后的功能不能破坏它。

### v1.1.0：意图识别与追问建议

范围：产品咨询/售后/闲聊/投诉分类，消息记录标注意图；回答完成后独立生成 2–3 个追问建议。

退出条件：意图失败不阻断问答；建议失败不改变主回答成功状态；分类效果有测试样本。

### v1.2.0：多知识库自动路由

范围：知识库描述和路由元数据、候选知识库判断、库内混合检索、路由置信度与回退策略。

退出条件：跨知识库问题不会静默漏检；路由决策可观察；错误路由和多库相关问题有评测。

### v1.3.0：管理后台（已实现）

范围：管理员权限、全量会话查询、反馈统计、日均问答量折线图和必要的用户信息脱敏。

已实现：`GET /api/v1/admin/sessions`、`GET /api/v1/admin/feedback`、`GET /api/v1/admin/metrics/overview`、`GET /api/v1/admin/metrics/questions/daily` 四个管理接口，外加管理员查看具体会话（脱敏详情）与完整消息记录分支；仅 ACTIVE ADMIN（`get_current_admin` 校验 `role == ADMIN` 且 `status == ACTIVE`），普通/非活跃用户在查询数据前即被 `403 FORBIDDEN` 拒绝（对不同 UUID 不产生差异响应，无法探测资源）；用户信息脱敏（邮箱 `a***@domain`、手机 `138****34`），不暴露密码/Token/Prompt/连接串；统计直接聚合现有 `answer_runs`/`message_feedback` 事实表，未新增统计汇总表；统一使用 Asia/Shanghai（固定 UTC+8）日期口径（默认最近 30 天、最长 366 天、无数据日期补 0）；overview 给出明确计算口径（`accepted/completed/fallback/failed` 按 answer-run 状态、`fallback_rate = fallback / accepted`、`positive/negative_feedback` 按评分计数、`average_first_token_latency_ms` 取非空首 Token 延迟均值）；会话/反馈列表使用稳定分页（`page`/`page_size` + PaginationMeta）与日期/意图/含踩/评分筛选，并使用聚合查询避免明显 N+1；管理员操作写入审计日志（未新增审计表）；新增 4 个前端管理页面（指标概览 + 日均折线、会话列表 + 详情含完整消息、反馈列表），从侧栏管理员入口可达。**严格 RAG 边界不变**，配额/路由/SSE/引用/建议行为未改动。退出条件（普通用户无法访问管理数据；统计口径与时区明确；图表数据接口有测试）均已满足。

### v1.4.0：Evidence Guard Pipeline（已实现）

范围：大候选集分组去重、规则识别、P0–P4 优先级、上下文预算、关键规则原文保留、冲突检测、引用校验和按风险触发的回答验证器。

已实现：确定性纯函数层 `app/ai/rag/evidence_guard.py` 将检索候选转为可追踪 Evidence Card，并按文档/标题/主题分组、相邻高重叠去重、多子问题锚点覆盖检查；赋予 P0–P4 优先级（P1 关键规则：禁止/必须/条件/例外/金额/时间/上限等信号；P2 直接回答事实；P3 背景补充；P4 会话历史；P0 系统安全/回答规则由调用方记录）；动态字符预算按固定顺序 P4 → P3 → 重复 P2 裁剪且绝不动 P1（P1 无法容纳时安全兜底）；跨文档规则冲突归为 Conflict Set 一并呈现并写明各自适用条件（不擅自选择）；Answer Plan 仅含必须覆盖要点与 Source ID（不输出/持久化思维链）注入 prompt（`rag-system-v3`）。SSE 保持真实流式，每个高风险句段先通过引用证据支持校验才进入 `delta`（未被支持的句段绝不出现），`guard` 事件在生成并验证后发出，仅含 `triggered/key_rule_count/conflict_count/budget_trimmed_count/budget_fit/corrections`（**不暴露 Answer Plan**）；对 P1/Conflict Set 覆盖不足做一次定向修正（`corrections` 记录），验证失败时无输出则安全兜底、已有输出则以 `error` 终止并保留"回答未完成"状态（不追加完整兜底冒充替换）；完整 prompt/答案/证据正文不记录不持久化。退出条件已满足：固定长上下文压力集（关键规则埋藏、干扰条款、跨文档冲突、多规则覆盖）离线替身对比 Guard 开/关——基线（无优先级 top-K）会丢失低排名 P1，Guard 开保留全部 P1，关键规则覆盖 Guard 开为 1.0、基线 <1.0；Guard 开的无依据陈述率 0、引用校验通过、保留成本低于基线（详见 `docs/AI架构设计.md` 效果验证）。**严格 RAG 边界不变**，路由/意图/建议/配额/幂等/API 行为未改动。

### v1.5.0：扫描 PDF OCR（已实现）

范围：识别扫描 PDF、OCR 任务、页码映射、低质量识别提示和 OCR 结果缓存。

已实现：仅对无原生文本层的页面执行 OCR（TXT/MD/文本 PDF 走原快速路径，绝不初始化或调用 OCR 引擎）；纯扫描/混合 PDF 按原始页序合并；每页 1-based `page_start`/`page_end` 从 parsing（`Segment`）贯穿 structure-aware 切块（`ChunkSpec`）、稳定 `ParsedChunk` → Qdrant payload → `document_chunks` 落库，引用可追溯原页码。OCR 引擎为内嵌 RapidOCR（`rapidocr` + onnxruntime/CPU，模型随 wheel 离线分发，运行时不联网下载），实例懒加载并进程级复用；仅在异步 INDEX Worker 内以受限线程池（并发/超时/页数/图片尺寸限制）调用，上传仍立即返回 202。OCR 结果缓存键含文档 `content_hash`、页码、引擎、引擎版本、语言与配置签名（`OCR_CACHE_DIR`，git-ignored），重试/重复任务不重复识别未变化页面。稳定安全错误码（`OCR_UNAVAILABLE/OCR_TIMEOUT/OCR_SERVICE_FAILED/OCR_PAGE_CORRUPT/OCR_PAGE_LIMIT/OCR_IMAGE_LIMIT/OCR_LOW_QUALITY`），可重试错误（超时/服务失败）在 worker 内重试、绝不暴露底层命令/路径/服务地址。前端文档失败提示新增失败阶段（`[PARSE]` 等）并保留重试入口；低质量时后端给出安全中文提示。不引入多模态 LLM，严格 RAG/引用校验/路由/SSE/权限行为不变。

退出条件：OCR 不影响文本 PDF 的稳定路径（文本 PDF 不触发 OCR，单元测试断言 0 次调用）；识别失败可诊断（稳定错误码 + 安全消息，不泄露底层）；引用仍能追溯到原 PDF 页码（页码贯穿 + 混合 PDF 页码引用测试通过）。

### v1.6.0：评测、文档与最终交付（已通过 Codex 验收）

范围：完整 RAG 评测、终极挑战设计文档、AI 辅助开发记录、安全扫描、构建测试、Git 历史整理和最终运行演练。

退出条件：必须文档完整；评测结果可复现；仓库和历史没有真实密钥；从全新克隆到完成一次带引用的流式问答有明确步骤。

### v1.7.0：前端视觉与体验升级（已通过 Codex 验收）

范围：登录/注册、系统状态、管理控制台、Workspace 四类界面的统一视觉升级；CSS Variables 设计令牌 + 轻量基础组件（Button/Badge/Banner/Empty/Skeleton/Pager）+ Phosphor 图标；响应式导航（管理端与 Workspace 移动抽屉）与无障碍焦点（skip-link/焦点环/aria 语义）；助手回答 Markdown 安全渲染（单例 `markdown-it`、`html:false`、危险协议拒绝、伪列表规范化）且 Markdown 图片降级为纯 alt 文本（不产生外部图片请求）；引用 PDF 页码展示与会话摘要终态修正。API、数据库与后端业务行为不变（后端仅同步版本字段）。

退出条件：四类页面均通过 Codex 视觉、安全与响应式验收；现有功能与测试契约不回归（前端 130 项测试通过）；Markdown 渲染不执行原始 HTML、不产生外部图片请求（专项测试锁定）；运行时依赖如实记录为 4 项。

## 6. 每个版本的固定工作流

每个版本严格执行以下闭环：

1. Codex 先给出该版本的设计决策、允许修改的文件范围、接口契约和验收测试。
2. 用户将这一份单版本指令转交给当前执行代理（目前为 ZCode + DeepSeek）。
3. 执行代理只实现当前版本，不提前加入下一版本功能，也不自行更换架构；同时负责运行全部检查、自动测试、真实联调和自我代码审查。
4. 执行代理提交实际命令、原始结果、真实联调状态、自审发现与 Git 状态等可核验证据。
5. Codex 不重复执行测试或常规逐行审查，只根据冻结契约和验收证据判断是否通过；不合格时给出行为级修正要求，由执行代理定位、修改、重测和再次自审。
6. 通过后更新变更记录、AI 辅助开发记录，并创建一个可回退的 Git 提交/标签。

执行代理不能独立决定以下事项：数据库主键和关联方式、API 路径、状态机、跨存储一致性、SSE 事件格式、检索融合算法、Prompt 安全规则、阈值、依赖替换及跨版本重构。发现歧义时必须停止并回报。

## 7. 统一验收门槛

每版至少检查：

- 功能：本版验收用例全部通过，旧版本回归无失败。
- 测试：关键服务有单元测试，API 有集成测试，外部 AI 服务可使用测试替身。
- 质量：格式化、静态检查、类型检查通过，无无效占位实现和吞异常。
- 安全：认证授权正确，上传受限，日志和仓库无密钥及敏感数据。
- 数据：迁移可执行，状态可恢复，MySQL 与 Qdrant 关联可追踪。
- 文档：新增配置、命令、API 和工程决策与代码同步。
- 可运行：从干净环境按文档启动，不依赖开发者机器上的隐式状态。

若出现以下任一情况，不进入下一版：测试未通过；核心流程只能手工改数据库才能运行；外部 API Key 写入代码；接口与文档不一致；删除后遗留索引；流式输出为伪流式；无证据仍生成事实性答案。

## 8. 评测驱动的待定决策

以下决策将在对应版本使用固定数据集比较后冻结：

- Chunk 的结构、大小和重叠量。
- Dense/BM25 各自召回数量以及 RRF 参数。
- 相关性门控阈值与空检索判定。
- 发送给生成模型的最终证据条数和 token 预算。
- 最近历史轮数与查询改写触发条件。
- Qwen 主模型与辅助模型；Dense Embedding 已在 v0.5.0 冻结为 `qwen3.7-text-embedding` 1024 维。
- Evidence Guard 验证器的触发条件和最大重试次数。

每项结论必须记录测试集、对比指标、成本/延迟影响和最终选择理由。

## 9. 当前下一步

`v0.5.0`、`v0.6.0`、`v0.7.0`、`v0.8.0`、`v0.9.0`、`v1.0.0`、`v1.1.0`、`v1.2.0`、`v1.3.0`、`v1.4.0` 与 `v1.5.0` 均已通过 Codex 验收（v1.0.0 采用本地完整启动演练与人工页面确认；v1.1.0 采用真实最小联调与人工页面确认；v1.2.0 采用真实双库联调与人工页面确认；v1.3.0 采用真实最小 MySQL/API/页面联调与人工页面确认；v1.4.0 采用离线压力集替换评测 + 真实模型代表性样例与人工页面确认；v1.5.0 采用真实最小链路：扫描 PDF→OCR→切块→Embedding/Qdrant→提问命中并展示 PDF 页码引用；全新克隆演练为**可选增强验证**（非验收或发布前置，截至 v1.7.0 发布未执行））。`v1.6.0` 已由 Reasonix 实现并完成评测（离线生产逻辑契约评测 + 真实样例）、文档同步、完整回归与启动冒烟，并经 Codex 验收通过；`v1.7.0`（前端视觉与体验升级）已通过 Codex 验收。下一阶段：最终交付与维护（v1.8.0+ 功能版本尚未开始）。

1. [x] 数据库实体、索引、ER 关系及状态机。
2. [x] REST API 和 SSE 事件契约。
3. [x] 文档入库、混合检索、生成与引用的详细时序。
4. [x] RAG 评测数据格式、指标和验收阈值。
5. [x] 在上述契约冻结后，生成 `v0.1.0` 的第一份 Reasonix 实施指令。
6. [x] 由 Reasonix 严格按 `docs/instructions/REASONIX_v0.1.0.md` 实现可运行骨架。
7. [x] 由 Reasonix 完成自动测试、真实联调和自我代码审查，Codex 依据证据完成验收决策。
8. [x] 生成 `docs/instructions/REASONIX_v0.2.0.md`，冻结认证实现与验收边界。
9. [x] 由 Reasonix 实现、测试、自审并真实联调 `v0.2.0`。
10. [x] Codex 依据 Reasonix 的完整证据决定是否进入 `v0.2.0` 提交阶段。
11. [x] 生成 `docs/instructions/REASONIX_v0.3.0.md`，冻结会话、消息与反馈实现及验收边界；本版不使用 Superpowers。
12. [x] 由 Reasonix 直接按完整实施指令实现、测试、自审并真实联调 `v0.3.0`。
13. [x] Codex 依据 Reasonix 的完整证据决定是否进入 `v0.3.0` 提交阶段。
14. [x] 生成 `docs/instructions/REASONIX_v0.4.0.md`，冻结知识库、文件存储、持久任务与删除状态机；继续不使用 Superpowers。
15. [x] Reasonix 已直接完成 `v0.4.0` 实现、测试、自审和真实联调。
16. [x] Codex 已依据完整证据完成 `v0.4.0` 验收。
17. [x] 新增仓库级 `AGENTS.md` 与中立的 `docs/instructions/IMPLEMENTATION_v0.4.1.md`，冻结执行代理交接及元数据校正范围。
18. [x] 由 ZCode + DeepSeek 直接实现、测试、自审并报告 `v0.4.1`。
19. [x] Codex 依据完整证据完成 `v0.4.1` 验收。
20. [x] Codex 新增 `docs/instructions/IMPLEMENTATION_v0.5.0.md`，冻结完整 v0.5.0 范围与 DashScope Embedding 决策。
21. [x] ZCode + DeepSeek 直接完成 `v0.5.0` 实现、自动测试、自审与真实 MySQL/Qdrant/DashScope 联调。
22. [x] Codex 依据完整证据完成 `v0.5.0` 验收。
23. [x] Codex 新增 `docs/instructions/IMPLEMENTATION_v0.6.0.md`，冻结 BM25 混合索引、可恢复重建、应用层 RRF 与验收边界。
24. [x] ZCode + DeepSeek 直接完成 `v0.6.0` 实现、自动测试、自审与真实 MySQL/Qdrant/DashScope 联调。
25. [x] Codex 依据完整证据完成 `v0.6.0` 验收。
26. [x] Codex 新增 `docs/instructions/IMPLEMENTATION_v0.7.0.md`，冻结单轮 RAG、Qwen Max、真实 SSE、幂等持久化与引用安全边界。
27. [x] ZCode + DeepSeek 直接完成 `v0.7.0` 实现、分层自动测试、自审与最小真实 MySQL/Qdrant/DashScope/Qwen 联调。
28. [x] Codex 依据完整证据完成 `v0.7.0` 验收。
29. [x] 基于 Superpowers 流程规划 `v0.8.0`：会话多轮、查询改写、每日配额与有限重试；设计经项目所有者确认并写入 `docs/superpowers/specs/` 与 `docs/superpowers/plans/`。
30. [x] 实现 `v0.8.0`（多轮上下文、`rag-system-v2`、混合改写、`daily_usage_counters` 配额、模型/检索有限重试、前端配额展示），完成自动测试、自审与真实 MySQL/Qdrant/DashScope/Qwen 联调。
31. [x] Codex 依据完整证据完成 `v0.8.0` 验收。
32. [x] 基于 Superpowers 流程规划 `v0.9.0`：文本型 PDF、示例知识文档、幂等初始化与前端打磨；设计经项目所有者确认并写入 `docs/superpowers/specs/` 与 `docs/superpowers/plans/`。
33. [x] 实现 `v0.9.0`（pypdf 文本提取、`%PDF-` 文件头校验、`PDF_NO_TEXT` 安全失败、`backend/seed/` 示例文档、`app.cli.init` 幂等初始化、前端上传/失败提示），完成自动测试、自审与真实 MySQL/Qdrant/DashScope/Qwen 联调。
34. [x] Codex 依据完整证据完成 `v0.9.0` 验收。
35. [x] 基于 Superpowers 流程规划 `v1.0.0` 稳定核心候选版：不新增业务功能，聚焦回真实问题修复、性能基线、前端加载/空态/错误统一、交付文档核对与本地完整启动演练；边界（不实现意图识别/自动路由/追问建议/管理统计/完整 Evidence Guard/OCR/多模态）。
36. [x] 实现 `v1.0.0` 真实修复（`retrieval_results` 分数列 `DOUBLE`、前端 `status` 大小写、流式状态生命周期、历史消息引用渲染、流式光标），补齐回归测试（后端迁移 0007 + 前端 2 项），完成性能基线（入库≈7.45s、完整回答≈5.8s、TTFT≈5.79s）与本地完整启动演练（含人工页面确认核心路径）。**注意**：本次为“本地完整启动演练”，非隔离新目录的全新克隆演练（全新克隆演练为可选增强验证，非验收或发布前置）。
37. [x] Codex 依据完整证据完成 `v1.0.0` 最终验收（验收采用本地完整启动演练与人工页面确认；全新克隆演练为可选增强验证、非验收或发布前置）。
38. [x] 基于 Superpowers 流程规划 `v1.1.0`：意图识别（产品咨询/售后问题/闲聊/投诉）与追问建议（2–3 条可点击），复用 `QWEN_AUX_MODEL`、保持严格 RAG、控制新增调用/延迟/成本；边界（不实现意图路由/管理统计/完整 Evidence Guard/OCR/多模态）。
39. [x] 实现 `v1.1.0`：新增 `message_suggestions` 表（Alembic `0008`）与意图一体化预处理（一次 aux 调用产出 `intent`+改写，失败回退 `unknown`/原问题、不阻断），建议仅在正常且命中证据后生成并持久化（失败发 `warning` 不改回答状态；无证据/FAILED/CANCELLED 不生成），SSE 增加 `status:classifying`/`intent`/`warning` 与 `suggestions(ready|skipped)`、历史/重放读回，前端展示意图标签与可点击建议（只填入输入框不自动发送）；补齐后端迁移/意图/建议/重放测试、前端测试、真实最小联调（带证据：intent+建议+引用；无证据：兜底只意图无建议）并与 `docs/数据库设计.md`/`docs/API文档.md` 同步。
40. [x] Codex 依据完整证据完成 `v1.1.0` 最终验收（意图识别与追问建议；验收采用真实最小联调与人工页面确认）。
41. [x] 基于 Superpowers 流程规划 `v1.2.0`：自动知识库路由（多库时后端自动选 1–2 个最相关库，不再返回 `KNOWLEDGE_BASE_SELECTION_REQUIRED`），复用 `QWEN_AUX_MODEL`、保持严格 RAG、控制成本；边界（不实现管理统计/完整 Evidence Guard/OCR/多模态）。
42. [x] 实现 `v1.2.0`：路由评估（`routing_keywords` 命中 + `name/description` 词法重叠 + 一次联合 Dense 探测最高分，query 向量仅生成一次复用）、联合过滤一次完整 Dense+BM25 检索（全局 RRF/去重/Top-K/Evidence Gate，source_no 跨库连续）、首选库无证据一次受限扩展、`answer_runs.routed_knowledge_base_ids` 回写 + SSE `route` 事件（策略+库名）+ 重放/历史一致、前端展示使用知识库；补齐路由评测样本测试、多库集成测试、真实双库联调并与 `docs/API文档.md`/`docs/数据库设计.md` 同步。v1.2 无新增迁移（复用现有 `routed_knowledge_base_ids` 列）。
43. [x] Codex 依据完整证据完成 `v1.2.0` 最终验收（自动知识库路由；验收采用真实双库联调与人工页面确认）。
44. [x] 基于 Superpowers 流程规划并实现 `v1.3.0`：管理后台（4 个管理接口 + 管理员查看会话/消息分支），仅 ACTIVE ADMIN 访问且普通/非活跃用户在查询数据前即被 403 拒绝（无法差异探测），用户信息脱敏（邮箱/手机），统计聚合现有 `answer_runs`/`message_feedback` 事实表（不新增统计表），Asia/Shanghai（固定 UTC+8）日期口径（默认 30 天、最长 366 天、无数据补 0），overview 明确计算口径（`fallback_rate = fallback / accepted`、首 Token 延迟取非空均值），稳定分页/筛选、聚合查询避免 N+1、审计日志；新增前端 4 个管理页面（指标概览 + 日均折线、会话列表 + 详情含完整消息、反馈列表）+ 侧栏管理员入口；补齐单元/组装/权限/前端错误空态测试，真实最小 MySQL/API/页面联调，并同步 `docs/API文档.md` 与版本字段（1.3.0；v1.3 无新增迁移/统计表，`docs/数据库设计.md` 不变）。
45. [x] Codex 依据完整证据完成 `v1.3.0` 最终验收（管理后台；验收采用真实最小 MySQL/API/页面联调与人工页面确认）。
46. [x] 基于 Superpowers 流程规划并实现 `v1.4.0`：Evidence Guard Pipeline（确定性 `evidence_guard.py`：Evidence Card 分组/相邻去重/多子问题覆盖、P0–P4 优先级识别、动态预算按 P4→P3→重复 P2 裁剪且绝不动 P1、P1 无法容纳时兜底、跨文档冲突 Conflict Set 并列呈现、Answer Plan 仅含要点与 Source ID 无思维链）；`guard` SSE 事件最小可观察信息；高风险确定性 `verify_answer` 校验、失败安全兜底不发送未验证内容；prompt 注入 Answer Plan/冲突集/P0-P4 优先级；严格 RAG 与路由/意图/建议/配额/幂等/API 行为不变；补齐分级/预算/冲突/计划/验证单元测试与固定长上下文压力集离线评测（Guard 开/关对比关键规则覆盖、无依据陈述率、引用准确、成本代理），真实模型代表性样例联调，并同步 `docs/API文档.md`/`docs/AI架构设计.md`（设计效果验证）与版本字段（1.4.0；v1.4 无新增迁移）。
47. [x] Codex 依据完整证据完成 `v1.4.0` 最终验收（Evidence Guard Pipeline；验收采用离线压力集替换评测 + 真实模型代表性样例与人工页面确认）。
48. [x] 基于 Superpowers 流程规划并实现 `v1.5.0`：扫描 PDF OCR（原生文本优先、仅无原生文本层页 OCR、RapidOCR 内嵌按页序合并、页码 1-based 贯穿 Chunk/Qdrant/落库、OCR 缓存与删除闭环、页数/图片尺寸/超时/并发限制、稳定可重试错误码 `failure_stage=OCR`、异步 INDEX Worker 执行上传仍 202、前端失败阶段提示），并同步 `backend/README.md`/`运行指南.md`/`docs/API文档.md`/`docs/AI架构设计.md`/`项目说明.md` 与版本/配置/依赖字段（1.5.0；复用 `document_chunks.page_start/page_end`，无新增迁移）。
49. [x] Codex 依据完整证据完成 `v1.5.0` 最终验收（扫描 PDF OCR；验收采用真实最小链路：扫描 PDF→OCR→切块→Embedding/Qdrant→提问命中并展示 PDF 页码引用；补充 OCR 缓存删除闭环、`failure_stage=OCR` 与必要文档同步）。
50. [x] Reasonix 基于 Superpowers 流程实现并验证 `v1.6.0`：评测方法改为**离线生产逻辑契约评测**（复用 `tests/fixtures/retrieval_v060.json` + Fake Embedding/VectorStore/Session 驱动真实 `HybridRetriever`/`router.decide`/`select_evidence`/`build_guard_plan`/`verify_answer`/`SentenceBuffer`，指标由真实生产输出计算，不再按 `expect_document` 空值推导"引用/路由正确"），新增 `tests/evaluation/test_contract_eval.py` 自动锁定固定结果（7 条 query：检索 Top-1 100%、零命中 100%、知识库隔离 100%、RRF 100%、证据 source_no 100%、Guard P1 保留 3、已知/未知引用 100%、路由 single/multi），同步 `docs/RAG评估报告.md`/`docs/DEVELOPMENT_ROADMAP.md`/`AGENTS.md`/`运行指南.md`/`项目说明.md` 与版本字段（1.6.0），并完成后端全量回归 + ruff + mypy + 启动冒烟；评测输出目录 `tests/evaluation/runs/` 加入 `.gitignore`（运行产物不纳管）。
51. [x] Codex 依据完整证据完成 `v1.6.0` 最终验收（离线生产逻辑契约评测 + 真实模型代表性样例 + 人工页面确认；验收采用真实 Qwen/Embedding/Qdrant/MySQL 链路与最小真实场景，不依赖离线替身指标作为最终质量结论）。
52. [x] ZCode + GLM Flash + Taste Skill 完成 `v1.7.0` 前端重设计（只读审计与设计提案 → 设计系统基座与认证页 → 管理控制台统一外壳 → Workspace 重设计 → Markdown 安全渲染与发布加固），并完成全部自动检查（前端 lint/typecheck/vitest 130 项/build、后端定向 pytest、`git diff --check`）。
53. [x] Codex 完成认证页、管理端、Workspace 的视觉、安全与响应式验收，并冻结发布边界（不改 API/store 契约与路由、不做真实模型调用验收、Markdown XSS 与外部图片防护以专项测试锁定）。
