# Reasonix Implementation Instruction — v0.3.0

> 版本：`v0.3.0`  
> 主题：会话、消息与反馈闭环  
> 项目根目录：`D:\wendang\ChatGPT\ai-customer-service`  
> 基线：`main` 的 `v0.2.0` annotated tag，commit `435c5e998b75321ff9404908512861bb9bd99b96`  
> 本指令已经过 Codex 架构决策，可直接实施。

## 0. 执行模式：本版禁止使用 Superpowers

本版是对“完整实施规格直接驱动开发”的验证，**不要启动、调用或套用 Superpowers 的 brainstorming、planning、executing-plans、subagent、verification 等工作流**，也不要创建 `docs/superpowers/` 下的计划或设计文件。

请自行维护简短的内部任务清单，直接完成代码、数据库迁移、自动测试、真实联调、自我代码审查、修复与最终报告。不要重新进行需求分析、分段设计确认或要求用户逐段批准。

不使用 Superpowers 不代表降低工程要求：仍须执行测试先行或同步测试、静态检查、真实 MySQL 联调、前端 DOM 验证、安全扫描和完整回归。只有第 13 节定义的真正阻塞事项才暂停提问。

开始前先只读确认：

```text
git status --short
git log -2 --oneline --decorate
git tag --list v0.3.0
```

预期：`HEAD` 为 `435c5e9`、工作区只包含 Codex 生成本指令和路线图状态所产生的变更、`v0.3.0` 标签不存在。若出现其他用户修改，保留并报告，不得覆盖或清理。

## 1. 本版目标与成功定义

在 v0.2.0 认证闭环之上，完成普通用户可用、可测试的会话历史与回答反馈闭环：

1. 登录用户可以创建独立会话。
2. 可以分页查看自己的会话列表和会话详情。
3. 可以按稳定游标读取完整消息历史。
4. 可以对自己会话中已完成的 AI 消息点赞或点踩，并填写可选文字反馈。
5. 同一反馈可以更新；取消反馈幂等且不会产生重复记录。
6. 其他用户的数据始终不可见，资源不存在与不属于当前用户使用相同的 `404` 语义。
7. 前端提供会话列表、历史消息和反馈交互，同时保持 v0.2 认证与 v0.1 状态页无回退。

本版退出条件：所有权隔离、分页、游标顺序、反馈创建/更新/取消、数据库约束与真实联调证据齐全，全部旧测试与本版测试通过。

## 2. 严格版本边界

### 2.1 本版必须实现

- `chat_sessions`、`messages`、`message_feedback` 三张业务表及 Alembic 增量迁移。
- 对应 SQLAlchemy typed models、Repository、Service、Pydantic schemas 和 REST routes。
- 创建会话、分页列表、详情、消息游标查询、反馈 PUT/DELETE。
- 内部消息持久化能力，用于自动测试、真实联调以及后续 RAG 版本复用；不得暴露临时消息写入 API。
- Vue 会话工作区、历史消息展示、反馈新增/更新/取消、分页和错误/空状态。
- 版本号、API 文档、README、运行指南和项目状态同步到 `0.3.0`。
- 自动测试、真实 MySQL 迁移与 API 联调、Qdrant 健康回归、Chrome DOM 检查、自审和安全扫描。

### 2.2 明确不做

- 不实现聊天输入、用户提问接口或任何假 AI 回答接口。
- 不实现 `answer_runs`、配额、幂等键、会话忙锁、RAG、Embedding、Qwen 或 SSE。
- 不实现引用、追问建议或意图识别的数据表；本版历史响应中的 `citations`、`suggestions` 为空，`intent` 为 `null`。
- 不实现会话改名、归档、删除、搜索或批量操作；API 仍可读取数据库中合法的 `ARCHIVED` 状态。
- 不实现管理员全量会话/反馈接口。
- 不提供开发环境专用的 seed/debug/test REST API，不提交真实联调数据或临时脚本。
- 不引入 Pinia、Axios、UI 框架、状态管理框架、分页库或新的浏览器自动化依赖。
- 不操作 Qdrant Collection、容器、数据卷或 VM 配置。
- 不开始 v0.4.0 及后续功能。

说明：没有公开消息写接口是有意边界。正式用户消息将在 v0.7.0 的问答接收事务中创建；v0.3.0 通过生产代码中的内部消息持久化服务、自动测试夹具和系统临时目录中的真实联调夹具验证消息历史与反馈，禁止为演示方便污染正式 API。

## 3. 共同协议与安全规则

1. 所有业务接口挂在 `/api/v1`，必须使用 v0.2 的 Bearer JWT、当前用户数据库复核、统一成功/错误 envelope 和请求 ID 中间件。
2. 未登录、Token 无效或用户失效继续返回 `401 UNAUTHORIZED`；JWT 未配置继续返回 `503 AUTH_NOT_CONFIGURED`。
3. UUID 路径参数必须严格校验；未知 JSON 字段拒绝；FastAPI 校验错误继续转换为安全的 `422 VALIDATION_ERROR`。
4. 所有时间由应用以 UTC 写入，API 输出 RFC 3339 UTC；数据库使用 `DATETIME(6)`。
5. 数据库枚举保存规范大写，API 输出小写；MySQL 的枚举约束必须使用大小写敏感比较。
6. 所有权判断只能使用服务端认证用户，不能接受客户端提供的 `user_id`。
7. 不存在和不属于当前用户的会话统一为 `404 SESSION_NOT_FOUND`；不存在和不属于当前用户的消息统一为 `404 MESSAGE_NOT_FOUND`，不得泄露资源是否属于他人。
8. Route 只负责认证、校验和协议转换；Service 负责用例、事务和所有权；Repository 负责 SQLAlchemy 查询，不在 Route 拼 SQL。
9. 数据库异常必须回滚；响应和日志不得包含 SQL、连接串、密码、Token、反馈正文、完整消息正文或内部堆栈。
10. 前端渲染消息和反馈只使用 Vue 文本插值，不使用 `v-html`。
11. 现有 CORS 白名单来源与凭据策略不变，但允许的方法必须覆盖本版实际使用的 `GET/POST/PUT/DELETE/OPTIONS`，请求头继续覆盖 `Authorization/Content-Type/X-Request-ID`；不得改成任意来源 `*`。

## 4. 冻结 REST API

### 4.1 创建会话

```http
POST /api/v1/sessions
Authorization: Bearer <access_token>
Content-Type: application/json
```

请求：

```json
{
  "title": null
}
```

- `title` 可省略或为 `null`，此时保存并返回 `新对话`。
- 非空字符串去除首尾空白后长度必须为 1–200 个 Unicode 字符；只有空白的字符串返回 `422 VALIDATION_ERROR`。
- 未知字段返回 `422 VALIDATION_ERROR`。
- 本版没有提问入口，因此默认标题不会自动改写；第一条问题自动生成标题留到正式问答版本实现。

成功返回 `201`：

```json
{
  "data": {
    "id": "015f74bf-3ad5-46d7-9f51-f928029230bd",
    "title": "新对话",
    "status": "active",
    "message_count": 0,
    "last_message_at": null,
    "created_at": "2026-08-29T02:35:00.000Z",
    "updated_at": "2026-08-29T02:35:00.000Z"
  },
  "request_id": "5ca1ed67-b6f9-45db-84e3-1f32b4125170"
}
```

### 4.2 历史会话列表

```http
GET /api/v1/sessions?page=1&page_size=20&status=active
```

- `page` 默认 1，最小 1。
- `page_size` 默认 20，范围 1–100。
- `status` 可省略；省略时返回当前用户全部状态，允许值为 `active`、`archived`。
- 只返回当前用户数据。
- 排序固定为 `last_message_at DESC, id DESC`；`last_message_at IS NULL` 的空会话排在有消息会话之后，空会话之间按 `id DESC`。
- 页码超出范围返回空 `items` 和真实 `total/total_pages`，不是错误。
- `total_pages = ceil(total / page_size)`，当 `total=0` 时为 0。
- `message_count` 是该会话全部可见消息数。
- `last_message_preview` 取会话内最高 `sequence_no` 的消息正文：把换行/连续空白折叠成一个空格，最多 120 个 Unicode 字符；超过时保留前 119 个字符并追加 `…`。空会话为 `null`。
- 必须避免按会话逐条查询消息数量或最后消息的 N+1 查询。

成功返回 D0 分页 envelope：

```json
{
  "data": {
    "items": [
      {
        "id": "015f74bf-3ad5-46d7-9f51-f928029230bd",
        "title": "退换货时间咨询",
        "status": "active",
        "message_count": 2,
        "last_message_preview": "符合条件的商品可在签收后 7 天内申请退货。",
        "last_message_at": "2026-08-29T02:40:01.000Z",
        "created_at": "2026-08-29T02:35:00.000Z"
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

### 4.3 会话详情

```http
GET /api/v1/sessions/{session_id}
```

成功返回 `200`，`data` 包含 `id/title/status/message_count/last_message_at/created_at/updated_at`，不内嵌消息列表。会话不存在或不属于当前用户统一返回：

```text
404 SESSION_NOT_FOUND
```

### 4.4 会话消息游标查询

```http
GET /api/v1/sessions/{session_id}/messages?after_sequence_no=0&limit=50
```

- `after_sequence_no` 默认 0，必须为非负整数；只返回 `sequence_no > after_sequence_no`。
- `limit` 默认 50，范围 1–100。
- 固定按 `sequence_no ASC`，查询 `limit + 1` 判断 `has_more`，不使用 offset。
- `next_after_sequence_no` 为本页最后一条消息序号；本页为空时等于请求的 `after_sequence_no`。
- 必须先验证会话所有权；空会话返回空列表，非本人会话返回 `404 SESSION_NOT_FOUND`。

用户消息对象：

```json
{
  "id": "a3d8da36-bbd4-44df-99c9-28b48a6ab3ef",
  "sequence_no": 1,
  "role": "user",
  "content": "商品签收后多久可以退货？",
  "status": "completed",
  "intent": null,
  "created_at": "2026-08-29T02:39:55.000Z"
}
```

AI 消息对象：

```json
{
  "id": "5850216a-f391-4887-86f2-9c00e723bf24",
  "sequence_no": 2,
  "role": "assistant",
  "content": "这是一条用于历史与反馈闭环的测试回答。",
  "status": "completed",
  "finish_reason": "normal",
  "citations": [],
  "suggestions": [],
  "feedback": null,
  "created_at": "2026-08-29T02:40:01.000Z"
}
```

分页外层：

```json
{
  "data": {
    "items": [],
    "has_more": false,
    "next_after_sequence_no": 0
  },
  "request_id": "5ca1ed67-b6f9-45db-84e3-1f32b4125170"
}
```

本版不创建引用、建议和意图表，因此 `citations=[]`、`suggestions=[]`、`intent=null` 是真实边界，不得伪造内容。

### 4.5 新增或更新反馈

```http
PUT /api/v1/messages/{assistant_message_id}/feedback
Content-Type: application/json
```

```json
{
  "rating": "dislike",
  "comment": "没有说明运费由谁承担"
}
```

- `rating` 必填，只允许 `like` 或 `dislike`。
- `comment` 可省略、为 `null` 或 0–1000 个 Unicode 字符；服务端原样保存字符串，不自动 trim。前端在输入框为空时发送 `null`。
- PUT 是完整替换：更新时省略/传入 `null` 会清除原 comment。
- 只能反馈当前用户会话中的 `ASSISTANT + COMPLETED` 消息。`finish_reason=NORMAL` 或 `FALLBACK` 都可反馈。
- 消息不存在或属于他人返回 `404 MESSAGE_NOT_FOUND`。
- 本人会话中的 USER 消息，或状态为 PENDING/STREAMING/FAILED/CANCELLED 的 AI 消息，返回 `409 MESSAGE_NOT_FEEDBACKABLE`。
- 首次创建返回 `201`，已存在时更新并返回 `200`；并发 PUT 最终只能有一条 `(user_id, assistant_message_id)` 记录。

成功 envelope：

```json
{
  "data": {
    "id": "ce25b76a-b4b4-46d1-9166-c09522747cf6",
    "message_id": "5850216a-f391-4887-86f2-9c00e723bf24",
    "rating": "dislike",
    "comment": "没有说明运费由谁承担",
    "created_at": "2026-08-29T02:42:00.000Z",
    "updated_at": "2026-08-29T02:42:00.000Z"
  },
  "request_id": "5ca1ed67-b6f9-45db-84e3-1f32b4125170"
}
```

### 4.6 取消反馈

```http
DELETE /api/v1/messages/{assistant_message_id}/feedback
```

- 目标是当前用户自己的可反馈 AI 消息且反馈存在：删除后返回 `204 No Content`。
- 目标消息合法但反馈原本不存在：同样返回 `204`，保证幂等。
- `204` 响应不得包含 JSON body。
- `204` 仍必须带合法的 `X-Request-ID` 响应头。
- 目标消息不存在/不可见仍为 `404 MESSAGE_NOT_FOUND`；角色或状态不可反馈仍为 `409 MESSAGE_NOT_FEEDBACKABLE`。

### 4.7 本版稳定错误码

| HTTP | code | retryable | 说明 |
| --- | --- | --- | --- |
| 401 | `UNAUTHORIZED` | false | 认证失败 |
| 404 | `SESSION_NOT_FOUND` | false | 会话不存在或不可见 |
| 404 | `MESSAGE_NOT_FOUND` | false | 消息不存在或不可见 |
| 409 | `MESSAGE_NOT_FEEDBACKABLE` | false | 角色或状态不允许反馈 |
| 422 | `VALIDATION_ERROR` | false | 路径、查询或 body 校验失败 |
| 503 | `DEPENDENCY_UNAVAILABLE` | true | MySQL 等依赖不可用 |

错误必须复用统一 envelope 和 `X-Request-ID`，不得返回 FastAPI 默认 detail 或原始数据库错误。

## 5. 数据库迁移与模型

在现有 `users` 和 `alembic_version` 之上新增且只新增以下三张表。使用 SQLAlchemy 2.x typed declarative、MySQL `DATETIME(fsp=6)`、明确命名的外键/唯一约束/CHECK/索引。

### 5.1 `chat_sessions`

| 字段 | MySQL 类型 | 约束 |
| --- | --- | --- |
| `id` | `CHAR(36)` | PK，UUID |
| `user_id` | `CHAR(36)` | not null，FK users.id，RESTRICT |
| `title` | `VARCHAR(200)` | not null |
| `status` | `VARCHAR(20)` | not null，`ACTIVE/ARCHIVED`，大小写敏感 CHECK |
| `last_message_at` | `DATETIME(6)` | nullable，UTC |
| `created_at` | `DATETIME(6)` | not null，UTC |
| `updated_at` | `DATETIME(6)` | not null，UTC |

必须包含：

- `ix_chat_sessions_user_last_message`：`(user_id, last_message_at DESC)`。
- `ix_chat_sessions_user_status_updated`：`(user_id, status, updated_at DESC)`。
- 命名 FK 和 `ck_chat_sessions_status_valid`。

### 5.2 `messages`

| 字段 | MySQL 类型 | 约束 |
| --- | --- | --- |
| `id` | `CHAR(36)` | PK，UUID |
| `session_id` | `CHAR(36)` | not null，FK chat_sessions.id，RESTRICT |
| `sequence_no` | `INT UNSIGNED` | not null，必须大于 0 |
| `role` | `VARCHAR(20)` | not null，`USER/ASSISTANT`，大小写敏感 CHECK |
| `content` | `MEDIUMTEXT` | not null，允许未来 PENDING AI 消息使用空字符串 |
| `status` | `VARCHAR(20)` | not null，`PENDING/STREAMING/COMPLETED/FAILED/CANCELLED`，大小写敏感 CHECK |
| `intent_code` | `VARCHAR(40)` | nullable，本版只保存 null |
| `finish_reason` | `VARCHAR(40)` | nullable，本版联调允许 `NORMAL/FALLBACK/ERROR/CLIENT_DISCONNECTED` |
| `created_at` | `DATETIME(6)` | not null，UTC |
| `updated_at` | `DATETIME(6)` | not null，UTC |

必须包含：

- `uk_messages_session_sequence`：`(session_id, sequence_no)` 唯一。
- 命名 FK、`ck_messages_sequence_positive`、`ck_messages_role_valid`、`ck_messages_status_valid`。
- 不对 `finish_reason` 增加封闭数据库 CHECK，避免阻塞后续协议扩展；应用层使用可扩展枚举/稳定字符串。

### 5.3 `message_feedback`

| 字段 | MySQL 类型 | 约束 |
| --- | --- | --- |
| `id` | `CHAR(36)` | PK，UUID |
| `user_id` | `CHAR(36)` | not null，FK users.id，RESTRICT |
| `assistant_message_id` | `CHAR(36)` | not null，FK messages.id，CASCADE |
| `rating` | `TINYINT` | not null，`1/-1` CHECK |
| `comment` | `VARCHAR(1000)` | nullable |
| `created_at` | `DATETIME(6)` | not null，UTC |
| `updated_at` | `DATETIME(6)` | not null，UTC |

必须包含：

- `uk_message_feedback_user_message`：`(user_id, assistant_message_id)` 唯一。
- `ix_message_feedback_assistant_message`：`assistant_message_id`。
- 两个命名 FK 和 `ck_message_feedback_rating_valid`。
- 数据库无法单靠该 FK 证明 `user_id` 与会话 owner 相同，也无法证明消息角色；两项必须由锁内服务查询验证。

### 5.4 Alembic 与 `schema.sql`

1. 新增第二个 migration revision，`down_revision` 必须精确指向当前 `86c11c058c26`。
2. `upgrade()` 只创建上述三表，顺序为 session → message → feedback；`downgrade()` 反序删除。
3. 真实开发库只执行 `upgrade head`，禁止真实 downgrade、DROP 或重建已有 users 表。
4. 更新 `backend/database/schema.sql`，使从空库初始化时依次创建 users、chat_sessions、messages、message_feedback；所有类型、约束、索引与 migrations 一致。
5. 不创建 `answer_runs`、citation、suggestion、usage、knowledge-base 表，不创建种子用户或示例消息。

## 6. 后端职责与事务要求

建议职责（允许调整文件名，不允许混淆边界）：

```text
backend/app/
  api/routers/sessions.py
  api/routers/feedback.py
  db/models/chat_session.py
  db/models/message.py
  db/models/message_feedback.py
  repositories/conversation_repository.py
  repositories/feedback_repository.py
  services/conversation_service.py
  services/feedback_service.py
  schemas/session.py
  schemas/message.py
  schemas/feedback.py
```

### 6.1 会话读取

- 所有查询显式带 `user_id` 所有权条件，不能先按 ID 查出他人资源再在 Python 中暴露差异。
- 会话列表的 total、message_count 和最后消息必须由有限、可解释的集合查询完成，不允许每条会话额外查询一次。
- 详情只做元数据和 count，不加载无限量消息。
- 消息查询使用 `(session_id, sequence_no)` 唯一索引与 `limit + 1` 游标策略。
- 历史消息反馈只连接当前认证用户的反馈；不得返回其他用户反馈。

### 6.2 内部消息持久化

实现不暴露为 Route 的内部方法，用于测试/联调并为未来问答事务提供基础：

1. 在事务中按 `session_id + user_id` 锁定会话行。
2. 读取当前最大 `sequence_no`，分配 `max + 1`。
3. 创建一条规范的 USER 或 ASSISTANT 消息。
4. 更新 `chat_sessions.last_message_at/updated_at` 为消息时间。
5. 提交后返回消息；并发追加到同一会话必须得到唯一、严格递增的序号。

该方法必须验证调用参数，但不要实现问答配额、busy 状态或 answer run。USER 消息在本版内部写入时必须为 COMPLETED、`finish_reason=null`；ASSISTANT 消息可使用本表定义的状态，COMPLETED 时 content 不得为空且 `finish_reason` 至少支持 NORMAL/FALLBACK。不得添加 `/messages` POST endpoint。

### 6.3 反馈事务与并发

- PUT/DELETE 在一个事务内先通过 `message → chat_session.user_id` 查询并 `SELECT ... FOR UPDATE` 锁定目标消息。
- 锁内验证消息属于当前用户、角色为 ASSISTANT、状态为 COMPLETED，再读取当前用户反馈。
- PUT：不存在则 insert，存在则 update；由是否存在决定 201/200。依靠消息行锁串行化同一消息的并发反馈，并保留唯一约束作为最后防线。
- DELETE：存在则 delete，不存在不操作，均 204。
- 捕获 `IntegrityError` 时必须 rollback；只处理已知唯一约束竞争，其他错误进入统一依赖/内部错误，不得把原始异常透传给客户端。
- 更新保留原 `id/created_at`，只改变 rating/comment/updated_at。

## 7. 前端会话与反馈体验

保留 `/login`、`/register`、`/status` 和认证恢复行为。扩展受保护路由：

| 路径 | 权限 | 页面 |
| --- | --- | --- |
| `/` | 登录用户 | 会话工作区，无选中会话状态 |
| `/sessions/:session_id` | 登录用户 | 同一工作区并加载指定会话 |

其他未知路径仍重定向 `/`；登录前访问会话深链时，原有安全内部 redirect 必须在登录后恢复。

最低可用交互：

1. 桌面端左侧会话列表、右侧历史；窄屏保持可用，不要求本版视觉重构或引入 UI 框架。
2. “新建会话”支持可选标题；创建成功后进入 `/sessions/{id}` 并刷新列表。
3. 会话列表显示标题、最后消息时间/预览和消息数；支持上一页/下一页，避免重复点击并显示 loading/error/empty。
4. 选择会话后加载详情与首批消息；`has_more=true` 时可继续加载，追加后按 sequence_no 去重和排序。
5. 用户与 AI 消息清楚区分；非 COMPLETED AI 消息显示状态，不伪装成正常回答。
6. COMPLETED AI 消息显示点赞/点踩、可选反馈文本和保存按钮；已有反馈回填。
7. PUT 后使用服务端返回值更新本地状态；DELETE 后恢复为未反馈。保存/删除期间防重复提交，错误可重试且不乐观伪造成功。
8. 退出登录清除会话页面的用户数据；用户切换、路由切换或组件卸载时取消旧请求，避免串用户/串会话。
9. 会话不存在/不可见时显示统一“会话不存在或无法访问”，不展示后端内部信息。
10. 本版不显示聊天输入框、发送按钮、引用或追问占位，不伪造 AI 消息。
11. 所有用户内容通过文本节点渲染；反馈 textarea `maxlength=1000` 并有可访问 label。

继续复用现有 typed native Fetch 客户端。D0 API 文档中的“REST 必须由 Axios”与 v0.1/v0.2 已验收实现不一致，本版将其纠正为“统一 typed REST 客户端”；这是文档与既有架构同步，不授权引入 Axios。

## 8. 依赖、版本与配置

- 本版预计不需要新增后端或前端依赖。若认为必须新增包，先按第 13 节提问，不得自行安装。
- 后端 `APP_VERSION` 默认值、FastAPI 版本、`.env.example`、前端 package 版本、页面显示和文档同步到 `0.3.0`。
- 不新增真实 Secret，不修改 `.env` 中用户已有 MySQL/JWT/Qdrant 配置；若本地 `.env` 的 `APP_VERSION` 会覆盖代码默认值，只允许把这一项更新为 `0.3.0`，且不得输出 `.env` 全文。
- 不改变 Argon2/JWT、MySQL、Qdrant 或 CORS 的既有配置语义；CORS 只做本版方法/请求头覆盖的回归确认，现有配置已经满足时不要机械重写。

## 9. 允许修改的范围

可以创建/修改：

- `backend/app/**`
- `backend/tests/**`
- `backend/alembic/versions/**`
- `backend/database/schema.sql`
- `backend/README.md`
- `backend/requirements*.txt`、`backend/pyproject.toml`（仅验证/同步，无新依赖时不要机械改动）
- `frontend/src/**`
- `frontend/package.json`、`frontend/package-lock.json`（只更新项目版本，无新依赖）
- `frontend/README.md`
- 根 `.env.example`、`运行指南.md`、`项目说明.md`
- `docs/API文档.md`：同步本版实际错误、字段语义，并把 Axios 专名纠正为现有 typed REST client；不得改路径和主要字段
- `docs/DEVELOPMENT_ROADMAP.md`：最终报告前更新进度
- 被 Git 忽略的本地 `.env`：只用于现有真实配置，并允许把 `APP_VERSION` 更新为 `0.3.0`；不输出内容

`项目说明.md` 的 AI 工具记录必须如实更新：v0.1.0/v0.2.0 使用了 Superpowers 辅助执行，v0.3.0 改为由 Reasonix 直接执行 Codex 冻结的完整规格。只陈述事实和本版观察，不提前宣称哪种方式永久更优。

禁止修改：

- `docs/数据库设计.md`、`docs/AI架构设计.md`、`docs/RAG评估报告.md`。
- v0.1.0/v0.2.0 提交或标签。
- Qdrant 容器、Collection、数据卷、VM 或 MySQL 账号/权限/服务配置。
- `.reasonix`、任何 Superpowers 计划目录或无关文件。

禁止执行 `git add/commit/push/reset/clean`、rebase、amend、标签移动/删除和用户文件清理。实现完成后等待 Codex 验收授权。

## 10. 自动测试要求

全部 v0.1/v0.2 测试必须继续通过。新增测试至少覆盖：

### 10.1 后端

- 三个模型的字段、MySQL 类型、FK、索引、唯一约束、CHECK、枚举大小写映射和时间精度。
- 第二个 migration 的 down_revision、建表/删表顺序，以及 `schema.sql` 与 model/migration 的关键一致性。
- 创建会话：默认标题、自定义标题 trim、1/200 边界、空白/201 字/未知字段失败、用户归属和 UTC 输出。
- 列表：只看本人、status 过滤、空列表、分页边界、超页、NULL 最后消息排序、同时间按 id 稳定排序、message_count、120 字预览和无 N+1 行为。
- 详情：本人成功、他人/不存在均 `404 SESSION_NOT_FOUND`，不内嵌消息。
- 内部消息追加：严格递增、USER/ASSISTANT 字段、last_message_at 更新、同会话并发不重复 sequence_no、跨用户拒绝。
- 消息游标：after/limit 边界、升序、limit+1/has_more/next cursor、空页、他人会话 404。
- 历史序列化：用户 intent=null；AI citations/suggestions 空；当前用户反馈正确嵌入；不返回其他用户数据。
- 反馈 PUT：首次 201、更新 200、id/created_at 保持、rating 映射、comment null/空/1000/1001、未知字段拒绝。
- 反馈并发：同一用户/消息最终仅一行，不出现 500 或重复记录。
- DELETE：存在和不存在均 204 且无 body；所有权/角色/状态错误语义正确。
- 不存在/他人消息统一 404；USER、PENDING、STREAMING、FAILED、CANCELLED 统一 409；COMPLETED NORMAL/FALLBACK 可反馈。
- 所有新接口的认证、请求 ID、统一 envelope、422 安全过滤和数据库异常零泄漏。
- CORS 预检覆盖本地前端来源对 POST/PUT/DELETE 及 Authorization/Content-Type/X-Request-ID 的请求，且不允许任意来源。
- v0.2 注册、登录、`/auth/me` 与 v0.1 health/resource-close 全回归。

测试可使用 Repository/Clock/Session 替身或隔离 fixture；并发和 SQL 行为不得只用无法表达锁/唯一约束的脆弱假对象宣称成立。真实数据库并发证据见第 11 节。

### 10.2 前端

- 新建会话默认/自定义标题、loading 防重复、422/401/503/网络错误。
- 会话列表 loading/error/empty/items、分页、选择与路由同步、消息数/预览/时间显示。
- 深链 `/sessions/:id` 的认证 guard、登录后安全恢复、404 页面。
- 消息游标追加、has_more、去重/顺序、切换会话和卸载取消旧请求。
- 用户/AI/未完成状态展示；内容不使用 `v-html`。
- feedback：like/dislike、comment、201/200 更新、204 取消、最大长度、防重复、失败不伪造成功。
- 用户切换/退出清空会话状态，不能显示前一用户缓存。
- API client 正确处理分页 envelope、动态 201/200 和无 body 204；Bearer/Request ID/401 行为不回退。
- v0.2 登录注册/auth store/router 与 v0.1 status 页全部回归。

## 11. 真实 MySQL 与 API 联调

自动测试和静态检查通过后，由你完成真实环境验证：

1. 使用根 `.env` 现有本机 MySQL 配置，不创建/修改账号权限，不显示凭据。
2. 执行 `alembic upgrade head` 两次并检查 `alembic current`；只能新增三张本版表，不执行 downgrade/DROP。
3. 使用 `SHOW CREATE TABLE`、`SHOW INDEX` 和 `information_schema` 核对三表字段、fsp、FK、CHECK、唯一约束和索引；不输出用户数据。
4. 启动 FastAPI，回归 `/health/live`、`/health/ready`、注册/登录/`auth/me`；`live` 应返回版本 `0.3.0`。在当前模型配置仍为占位值时，`ready` 总体 `503` 是预期结果，但其中 MySQL/Qdrant 必须为 up、模型配置为 not_configured；Qdrant 只读健康检查不做任何写入。
5. 通过 API 注册两个带随机标识的测试用户 A/B，并记录进程内精确 UUID。
6. A 通过 API 创建至少三个会话（含空会话和自定义标题）；B 创建一个会话，验证列表/详情隔离。
7. 使用生产代码中的内部消息持久化方法，从系统临时目录中的一次性联调脚本为 A 的一个会话依次写入 USER、COMPLETED ASSISTANT、FAILED ASSISTANT 等受控消息；不得增加调试 API或把临时脚本放入仓库。
8. 在 A 的另一个会话上，用两个独立 AsyncSession/事务并发调用内部消息追加方法，确认返回序号集合恰好为原最大值之后的两个连续整数；不得通过共享同一个 Session 制造伪并发。
9. 通过真实 API 验证列表排序/count/preview、详情、消息两页游标、A 不能读取 B、B 不能读取 A。
10. 对 A 的 COMPLETED ASSISTANT 执行反馈创建 201 → 更新 200 → 历史回读 → 删除 204 → 再删 204；对 USER/FAILED/他人消息验证 409/404。
11. 对同一可反馈消息发起两个受控并发 PUT，确认 HTTP 状态集合为一个 201 和一个 200、没有 500，数据库最终只有一行唯一记录；不要求脆弱地断言哪一个请求先完成或最终保留哪一个合法 rating。
12. 对本地前端来源实际发送 CORS OPTIONS 预检，确认 POST/PUT/DELETE 与 Authorization/Content-Type/X-Request-ID 被允许，同时响应不是任意来源 `*`。
13. 用受控查询只核对 owner、sequence_no、rating、行数和时间字段，不输出密码 Hash、Token、完整账号或真实用户数据。
14. 按精确 UUID 和本次记录的关联 ID，依次删除本次反馈、消息、会话、测试用户；删除前确认均属于随机测试数据，复核残留为 0。禁止模糊 DELETE。
15. 真实前端 dev server 与 production build 均检查；Chrome headless DOM 验证 `/login`、`/status`、未登录深链重定向非白屏。认证后的会话/反馈 UI 由真实 API 联调和 Vitest Vue 渲染测试共同证明；不得为鼠标自动化新增 Playwright。
16. 关闭本任务启动的后端、前端和临时进程，删除系统临时目录中的联调数据文件，确认没有仓库残留。

真实测试 Token、密码、随机身份、临时脚本和 DOM 输出只能留在进程或系统临时目录，不得进入 Git 或最终报告。

## 12. 必须执行并报告的检查

```text
Backend:
- dependency consistency/install only if needed
- alembic upgrade head twice + current/head
- ruff check
- mypy app
- pytest（旧测试 + 新测试）

Frontend:
- npm lockfile consistency
- eslint
- vue-tsc/typecheck
- vitest run（一次性，不使用 watch）
- production build

Integration:
- real MySQL schema/index/constraint inspection
- real two-user ownership and feedback API matrix
- real concurrent message sequence allocation check
- real concurrent feedback uniqueness check
- real CORS preflight for PUT/DELETE
- v0.1 health/Qdrant and v0.2 auth regression
- Chrome real DOM checks
```

安全与仓库检查：

- `.env` 仍被 Git ignore 且未跟踪，不读取或输出其全文。
- 扫描时排除 `.env/.venv/node_modules/dist/.git/.reasonix` 和系统临时目录。
- 确认无真实密码、JWT Secret、Token、API Key、私有 IP、完整 Hash、测试账号、测试消息/反馈或临时脚本进入仓库。
- 执行 `git diff --check`，完整报告 `git status --short`。
- 自审所有变更，重点检查跨用户访问、游标、N+1、锁/事务、并发 upsert、204 body、前端陈旧请求和 XSS；修复后重跑受影响检查及完整回归。

## 13. 阻塞提问格式

普通实现、测试失败、类型错误和代码组织问题由你自行解决，不要暂停要求设计确认。只有以下事项才提问：

- 需要改变本指令或 D0 的 API/数据库/版本边界。
- 需要新增本版未授权依赖。
- 需要破坏性数据库、Git、Docker/VM 操作。
- 缺少只能由用户提供且无法安全绕过的本地配置。
- 发现当前工作区包含无法安全区分的用户并行修改。

格式：

```text
Context: 当前阶段、相关文件和已经完成的非阻塞工作
Question: 一个明确问题
Options: 2–3 个选项及影响
Recommendation: 建议与理由
Evidence: 契约位置、错误摘要或命令结果；不得包含凭据/Token/正文
```

## 14. 最终报告格式

完成后一次性报告：

1. 新增/修改文件和职责。
2. migration revision/down_revision、真实 upgrade/head、三表 schema/index/constraint 证据。
3. 会话创建/列表/详情、消息游标、反馈 201/200/204 和前端体验的实际行为。
4. 全部命令及通过/失败/跳过数量，区分替身测试和真实联调。
5. 两用户真实 API 状态矩阵与并发反馈结果，不显示 Token、密码、Hash、私有地址、完整账号或消息正文。
6. Chrome DOM 与前端组件/路由验证证据。
7. 自审发现、修正和重跑结果。
8. 安全扫描、临时数据清理、未完成项、warning 和风险。
9. `git status --short` 完整结果。
10. 明确确认本版未使用 Superpowers、未创建其计划文件、未提前实现 v0.4+。

不得隐藏失败/跳过项，不得声称未运行的检查通过，不得创建 Git commit/tag，也不得开始 v0.4.0。完成后等待 Codex 依据证据验收。
