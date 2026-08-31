# AI 智能客服系统

> **AI 开发工程师笔试交付导览** · `v1.7.0`<br>
> Vue 3 + TypeScript + FastAPI + MySQL + Qdrant + DashScope Embedding + 通义千问

这不是一个只有对话框的 Demo。项目已完成原题的用户/会话、知识库、RAG 问答、真实 SSE、引用、反馈、数据库与交付文档等基础项，并实现了意图识别、追问建议、管理统计、多知识库自动路由、Evidence Guard 与扫描 PDF OCR 等加分能力。

**当前验证基线：** 后端 `744 passed` + Ruff + mypy 128 files；前端 `130 passed` + ESLint + vue-tsc + production build。

## 阅卷人 60 秒导航

| 需要快速确认 | 直接查看 |
| --- | --- |
| 基础分项是否全部落地 | [基础分项对照](#基础分项对照) |
| 完成了哪些加分项 | [已完成的加分项](#已完成的加分项) |
| 页面和真实回答效果 | [验收截图](#验收截图) |
| RAG 如何检索、兜底与防幻觉 | [RAG 主链路](#rag-主链路) / [AI 架构设计](./docs/AI架构设计.md) |
| 接口、SSE 事件和请求示例 | [API 文档](./docs/API文档.md) |
| ER 图、14 张表和迁移 | [数据库设计](./docs/数据库设计.md) |
| 如何启动和最快验收 | [最短验收路径](#最短验收路径) / [运行指南](./运行指南.md) |
| AI 工具使用和真实修正案例 | [项目说明](./项目说明.md) |
| 评测指标与诚实边界 | [RAG 评估报告](./docs/RAG评估报告.md) |

## 基础分项对照

| 原题基础要求 | 状态 | 实现与可核验证据 |
| --- | :---: | --- |
| 邮箱或手机号注册/登录 | ✅ | [`auth.py`](./backend/app/api/routers/auth.py)、[`LoginView.vue`](./frontend/src/views/LoginView.vue)、[`RegisterView.vue`](./frontend/src/views/RegisterView.vue)；[`test_auth_api.py`](./backend/tests/test_auth_api.py) |
| 用户独立会话、历史列表/详情/完整消息 | ✅ | [`sessions.py`](./backend/app/api/routers/sessions.py)、[`conversation_service.py`](./backend/app/services/conversation_service.py)、[`WorkspaceView.vue`](./frontend/src/views/WorkspaceView.vue)；[`test_conversation_api.py`](./backend/tests/test_conversation_api.py) |
| 助手回答点赞/点踩 + 可选评论 | ✅ | [`feedback.py`](./backend/app/api/routers/feedback.py)、[`feedback_service.py`](./backend/app/services/feedback_service.py)；[`test_feedback_service.py`](./backend/tests/test_feedback_service.py) |
| 上传 `.txt` / `.md` / `.pdf`，自动解析、切块、Embedding 和向量入库 | ✅ | [`documents.py`](./backend/app/api/routers/documents.py)、[`pipeline.py`](./backend/app/ai/indexing/pipeline.py)、[`app.workers.main`](./backend/app/workers/main.py)；[`test_index_handler.py`](./backend/tests/test_index_handler.py) |
| 文档列表展示名称/上传时间/状态，删除同步清理向量 | ✅ | [`AdminKnowledgeBaseDetailView.vue`](./frontend/src/views/AdminKnowledgeBaseDetailView.vue)、[`document_worker.py`](./backend/app/workers/document_worker.py)；[`test_worker.py`](./backend/tests/test_worker.py) |
| 问题 → 检索 → Prompt → LLM → 流式回答 | ✅ | [`answer_service.py`](./backend/app/services/answer_service.py)、[`hybrid_retriever.py`](./backend/app/ai/retrieval/hybrid_retriever.py)、[`prompt.py`](./backend/app/ai/rag/prompt.py)；[`test_answer_stream.py`](./backend/tests/test_answer_stream.py) |
| 真实 SSE，非前端伪造打字效果 | ✅ | `POST /api/v1/sessions/{id}/answers/stream`；[`answers.py`](./backend/app/api/routers/answers.py)、[`answer-stream.ts`](./frontend/src/api/answer-stream.ts) |
| 回答显示来源文档与命中片段 | ✅ | [`citations.py`](./backend/app/ai/rag/citations.py)、[`CitationList.vue`](./frontend/src/components/chat/CitationList.vue)；[`test_citations.py`](./backend/tests/test_citations.py) |
| 携带最近 N 轮对话上下文 | ✅ | 默认最近 4 轮，严格会话隔离；[`test_recent_turns.py`](./backend/tests/test_recent_turns.py) |
| 问题最长 500 字 | ✅ | 后端 `MAX_QUESTION_LENGTH=500` + 前端 `maxlength=500`；[`config.py`](./backend/app/core/config.py) |
| 无知识时固定兜底，不编造 | ✅ | Evidence Gate 无证据时跳过主模型，返回固定 `FALLBACK_TEXT`；[`test_evidence.py`](./backend/tests/test_evidence.py) |
| 每用户每日 100 次，可配置 | ✅ | `DAILY_QUESTION_LIMIT=100`，Asia/Shanghai 日界、原子扣减；[`quota_service.py`](./backend/app/services/quota_service.py)、[`test_quota_service.py`](./backend/tests/test_quota_service.py) |
| 前端不直接调用模型 | ✅ | Qwen、Embedding、Qdrant 和 MySQL 全部由 FastAPI 后端封装，前端仅请求本项目 API |
| 完整错误处理 | ✅ | 稳定错误码、重试分流、日志脱敏、幂等、取消/失败终态；[`test_security.py`](./backend/tests/test_security.py)、[`test_errors.py`](./backend/tests/test_errors.py) |
| 规定的目录、初始化脚本和交付文档 | ✅ | `backend/`、`frontend/`、[`schema.sql`](./backend/database/schema.sql)、[`backend/seed/`](./backend/seed/)、[`.env.example`](./.env.example) 及本页“必读文档” |

## 已完成的加分项

| 加分项 | 状态 | 实现与证据 |
| --- | :---: | --- |
| 意图识别 + 多轮指代改写 | ✅ | 一次辅助模型预处理，失败回退 `unknown` + 原问题；[`intent.py`](./backend/app/ai/rag/intent.py)、[`test_intent.py`](./backend/tests/test_intent.py) |
| 回答后 2–3 条追问建议 | ✅ | 仅正常有证据回答生成并持久化；[`suggestion.py`](./backend/app/ai/rag/suggestion.py)、[`SuggestionChips.vue`](./frontend/src/components/chat/SuggestionChips.vue) |
| 管理统计 | ✅ | 概览指标、日均问答、全量会话/详情、反馈筛选、用户脱敏；[`admin.py`](./backend/app/api/routers/admin.py)、[`AdminMetricsView.vue`](./frontend/src/views/AdminMetricsView.vue) |
| 多知识库自动路由 | ✅ | 关键词优先 + 词法/Dense 探测，自动选择 1–2 库；[`router.py`](./backend/app/ai/rag/router.py)、[`test_router.py`](./backend/tests/test_router.py) |
| 增量文档与可恢复索引 | ✅ | 异步 INDEX/DELETE、租约/重试、版本化混合索引重建与原子激活；[`test_hybrid_rebuild.py`](./backend/tests/test_hybrid_rebuild.py) |
| Evidence Guard / 长上下文规则 | ✅ | Evidence Card、P0–P4、P1 保留、预算裁剪、冲突集、引用验证与一次定向修正；[`evidence_guard.py`](./backend/app/ai/rag/evidence_guard.py)、[`test_evidence_guard_stress.py`](./backend/tests/test_evidence_guard_stress.py) |
| PDF 与扫描 PDF OCR | ✅ | 文本层快速路径；缺失页用 RapidOCR/CPU，页码贯穿引用、缓存和资源限制；[`pdf_parser.py`](./backend/app/ai/parsing/pdf_parser.py)、[`test_pdf_ocr.py`](./backend/tests/test_pdf_ocr.py) |
| 终极挑战：Agent 识别微服务改动与依赖 | ✅ 设计 | 按题意只做设计：4 条判定规则、并行/串行分层、Mermaid 图和“下单后自动发送短信”完整拆解；[AI 架构设计](./docs/AI架构设计.md) |
| 高完成度前端 | ✅ | 响应式工作台和管理台、移动抽屉、键盘可达、状态完备、安全 Markdown 渲染与外部图片请求阻断 |

## 验收截图

截图均来自实际页面验收，未为 README 伪造数据。管理数据与用户标识均为本地测试数据或脱敏内容。

### 登录与管理指标

<p align="center">
  <img src="./docs/assets/screenshots/login-desktop.png" width="48%" alt="桌面端登录页" />
  <img src="./docs/assets/screenshots/admin-metrics-desktop.png" width="48%" alt="管理后台指标概览" />
</p>

### 带引用的 RAG 回答（桌面端 / 390px 移动端）

<p align="center">
  <img src="./docs/assets/screenshots/workspace-desktop.png" width="72%" alt="桌面端工作台、结构化回答与引用" />
  <img src="./docs/assets/screenshots/workspace-mobile.png" width="23%" alt="390px 移动端工作台" />
</p>

## RAG 主链路

```mermaid
flowchart LR
    A[用户问题] --> B[权限/配额/最近多轮历史]
    B --> C[意图识别 + 查询改写]
    C --> D[自动路由 1-2 个知识库]
    D --> E[Dense 召回]
    D --> F[BM25 召回]
    E --> G[RRF 融合 + 精确去重]
    F --> G
    G --> H{Evidence Gate}
    H -->|无证据| I[固定兜底<br/>不调主回答模型]
    H -->|有证据| J[Evidence Guard<br/>P0-P4/冲突/预算]
    J --> K[rag-system-v3 Prompt]
    K --> L[Qwen 真实流式生成]
    L --> M[句段级引用校验]
    M --> N[SSE delta/guard/sources/suggestions]
    N --> O[(MySQL 回答/引用持久化)]
    I --> N
```

### 关键 AI 工程决策

- **无证据**：只有 Evidence Gate 判定无可靠证据才兜底；Qdrant/Embedding 故障返回依赖错误，不伪装成空检索。
- **上下文过长**：历史默认只取最近 4 轮；Guard 固定按 P4 → P3 → 重复 P2 裁剪，不删除 P1 关键规则。
- **幻觉与文档注入**：文档始终是低权限证据；事实句必须引用本轮合法 `[S#]`，未知引用不会进入前端 `delta`。
- **真流式**：后端直接消费 Qwen 增量内容，在句段边界校验后立即发送 SSE，不用定时器伪造逐字输出。
- **幂等与中断**：相同 Idempotency-Key 重放不重复扣配额或调用模型；失败/取消终态不伪装正常完成。

## 核心接口快览

| 功能 | 接口 |
| --- | --- |
| 注册 / 登录 / 当前用户 | `POST /api/v1/auth/register` · `POST /api/v1/auth/login` · `GET /api/v1/auth/me` |
| 会话与历史 | `POST/GET /api/v1/sessions` · `GET /api/v1/sessions/{id}` · `GET /api/v1/sessions/{id}/messages` |
| RAG 流式回答 | `POST /api/v1/sessions/{id}/answers/stream` + `Idempotency-Key` |
| 反馈 | `PUT/DELETE /api/v1/messages/{assistant_message_id}/feedback` |
| 知识库/文档 | `POST/GET/PATCH /api/v1/knowledge-bases...` · `POST/GET/DELETE /api/v1/.../documents...` |
| 管理统计 | `GET /api/v1/admin/metrics/overview` · `/questions/daily` · `/sessions` · `/feedback` |

完整权限、请求/响应、错误码和 `meta/status/intent/route/delta/guard/sources/suggestions/usage/done/error` SSE 协议见 [API 文档](./docs/API文档.md)。

## 最短验收路径

### 不启动外部服务的自动检查

```powershell
# 后端
cd backend
.\.venv\Scripts\python -m ruff check .
.\.venv\Scripts\python -m mypy app
.\.venv\Scripts\python -m pytest -p no:warnings

# 前端
cd ..\frontend
npm run lint
npm run typecheck
npm run test
npm run build
```

| 检查 | 当前结果 |
| --- | --- |
| 后端 Ruff / mypy | All checks passed / 128 files, no issues |
| 后端 pytest | **744 passed** |
| 前端 ESLint / vue-tsc | 0 告警 / 0 错误 |
| 前端 Vitest | **17 files / 130 passed** |
| 前端 production build | 成功 |

### 本地启动

1. 将 `.env.example` 复制为 `.env`，填写 MySQL、Qdrant、JWT、DashScope Embedding 和 Qwen 配置。
2. 安装后端并迁移数据库：

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m alembic upgrade head
```

3. 分别启动 API 和独立 Worker：

```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
.\.venv\Scripts\python -m app.workers.main
```

4. 启动前端（Node.js `^20.19.0` 或 `>=22.12.0`）：

```powershell
cd frontend
npm install
npm run dev
```

完整 MySQL/Qdrant 准备、管理员提权、内置示例知识库幂等初始化与故障排查见 [运行指南](./运行指南.md)。

## RAG 质量验证

| 层级 | 已完成 | 诚实边界 |
| --- | --- | --- |
| 确定性单测 | 检索、RRF、Evidence Gate、兜底、引用、路由、Guard、OCR、SSE/幂等 | 验证契约和边界，不等价于真实模型质量 |
| 离线生产逻辑契约评测 | 7 条固定输入驱动真实生产编排；Top-1 6/6，零命中 1/1 | 检索分数是固定替身输入，不代表真实 Dense/BM25 绝对质量 |
| 真实链路样例 | Qwen 引用流式、多轮/意图、双库路由、Guard 拦截、OCR 页码命中 | 代表性样例，不冒充大规模统计 |
| 60 条真实模型主评测 | **未执行** | 协议已冻结，需人工标注 + 全量真实 Qwen；不填写模拟准确率 |

详细分母、运行方式与真实样例见 [RAG 评估报告](./docs/RAG评估报告.md)。

## 必读交付文档

| 文档 | 主要内容 |
| --- | --- |
| [项目说明](./项目说明.md) | 技术选型与理由、整体 RAG 图、空检索/长上下文/幻觉处理、AI 工具使用和真实修正案例 |
| [运行指南](./运行指南.md) | 环境准备、迁移、API/Worker/前端启动、管理员和示例知识库初始化 |
| [API 文档](./docs/API文档.md) | 完整接口、权限、请求/响应、错误码和 SSE 协议 |
| [数据库设计](./docs/数据库设计.md) | ER 图、14 张表、状态机、MySQL/Qdrant 一致性和迁移/初始化 |
| [AI 架构设计](./docs/AI架构设计.md) | 完整 RAG、Prompt、上下文拼接、阈值/Top-K 理由和 Agent 终极挑战设计 |
| [业务流程说明](./docs/业务流程说明.md) | 文档入库、OCR、删除和问答端到端流程 |
| [RAG 评估报告](./docs/RAG评估报告.md) | 评测集、契约指标、真实链路样例与未执行项 |

## 安全与已知边界

- `.env`、API Key、Token、数据库密码、私有地址、`frontend/dist`、`node_modules`、本地 `storage` 和评测产物均不纳入 Git。
- 助手 Markdown 使用 `html:false`、危险协议拒绝；图片降级为 alt 文本，不触发外部图片请求。
- 多模态/图像对话尚未实现；扫描 PDF 是 OCR 提取文本后进入现有 RAG，不冒充多模态理解。
- 全新克隆演练不是原笔试题的明确验收项，本次未执行，不影响已通过的代码、契约和构建验证。
