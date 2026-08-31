# AI 智能客服系统

一个基于 **Vue 3 + TypeScript + FastAPI + MySQL + Qdrant + 通义千问** 的企业知识库客服项目。当前版本为 `v1.7.0`，已完成笔试要求中的用户会话、文档入库、RAG 问答、真实 SSE 流式输出、来源引用、用户反馈与管理统计，并额外实现自动知识库路由、Evidence Guard 和扫描 PDF OCR。

> 本项目坚持严格 RAG 边界：没有足够可靠的知识库证据时，后端返回固定兜底话术，不调用主回答模型自由编造。

## 核心能力

- 邮箱/手机号注册登录，独立多会话、完整历史消息与点赞/点踩反馈。
- TXT、Markdown、文本 PDF 与扫描/混合 PDF OCR；异步 Worker 解析、切块、Embedding 和向量入库。
- Dense + BM25 并行召回、RRF 融合、精确去重、Evidence Gate 与 1–2 个知识库自动路由。
- Qwen Max 真实流式生成，句段级 `[S#]` 引用校验、结构化来源快照与 PDF 页码溯源。
- Evidence Guard 关键规则优先级、上下文预算、跨文档冲突与一次定向修正。
- 每日可配置配额、幂等重放、取消/失败终态，以及管理员指标、会话、反馈和知识库控制台。
- 响应式前端、键盘可达、安全 Markdown 渲染与外部图片请求阻断。

## RAG 主链路

```mermaid
flowchart LR
    A[用户问题] --> B[权限/配额/多轮理解]
    B --> C[意图识别与查询改写]
    C --> D[自动路由知识库]
    D --> E[Dense + BM25]
    E --> F[RRF/去重/Evidence Gate]
    F -->|No evidence| G[固定兜底]
    F -->|Evidence| H[Evidence Guard]
    H --> I[rag-system-v3 Prompt]
    I --> J[Qwen 流式生成]
    J --> K[引用校验 + SSE]
    K --> L[(MySQL 回答/引用持久化)]
```

## 快速开始

1. 将 `.env.example` 复制为 `.env`，填写 MySQL、Qdrant、JWT、DashScope Embedding 和 Qwen 配置。不要提交真实 `.env`。
2. 初始化并启动后端：

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

3. 文档索引/删除由独立 Worker 处理：

```powershell
cd backend
.\.venv\Scripts\python -m app.workers.main
```

4. 启动前端（Node.js `^20.19.0` 或 `>=22.12.0`）：

```powershell
cd frontend
npm install
npm run dev
```

完整的 MySQL/Qdrant 准备、管理员提权、内置示例知识库初始化与故障排查见 [运行指南](./运行指南.md)。

## 文档导航

- [项目说明](./项目说明.md)：技术选型、整体架构、AI 问题处理与工具使用记录。
- [API 文档](./docs/API文档.md)：REST 路由、权限、请求/响应与 SSE 事件协议。
- [数据库设计](./docs/数据库设计.md)：ER 关系、14 张业务表、状态机和迁移/初始化。
- [AI 架构设计](./docs/AI架构设计.md)：完整 RAG、Prompt、召回阈值、Top-K 和 Evidence Guard。
- [业务流程说明](./docs/业务流程说明.md)：文档入库、删除与问答端到端流程。
- [RAG 评估报告](./docs/RAG评估报告.md)：离线生产逻辑契约评测、真实链路样例与诚实边界。

## 验证基线

- 后端：`ruff check .`、`mypy app`、`pytest -p no:warnings`（744 项通过）。
- 前端：`npm run lint`、`npm run typecheck`、`npm run test`（130 项通过）、`npm run build`。
- 安全边界：前端不直连模型或数据库；`.env`、构建产物、临时评测产物和本地存储目录均不纳入 Git。

## 已知边界

- 多模态/图像对话尚未实现；扫描 PDF 仅用 OCR 提取文本后进入现有 RAG 链路。
- 完整 60 条真实模型主评测集尚未执行；现有结果严格区分离线契约评测与已执行的真实链路样例，不使用模拟数据冒充真实准确率。
