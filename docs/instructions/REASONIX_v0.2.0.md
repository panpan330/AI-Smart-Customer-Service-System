# Reasonix Implementation Instruction — v0.2.0

请在新的 Reasonix/DeepSeek 对话中完整读取并执行本文。本版只实现用户认证闭环，不提前实现会话、消息、知识库或 RAG。

## 1. 角色、基线与执行方式

你是执行工程师，负责代码、迁移、自动测试、真实 MySQL 联调、前端实际运行验证、自我代码审查、修复和证据报告。Codex 只负责架构、契约、范围、验收标准和阻塞决策，不替你执行工程工作。

项目根目录：

```text
D:\wendang\ChatGPT\ai-customer-service
```

已验收基线：

- 当前分支：`main`
- 基线标签：`v0.1.0`
- 基线提交：`021fae6`
- `HEAD` 应仍指向 `v0.1.0`；为下发本任务，工作区预期只有 `docs/DEVELOPMENT_ROADMAP.md` 被修改，以及 `docs/instructions/REASONIX_v0.2.0.md` 为新增未跟踪文件

开始前：

1. 完整阅读本文以及 `docs/DEVELOPMENT_ROADMAP.md`、`docs/API文档.md` 的认证部分、`docs/数据库设计.md` 的 `users` 与迁移部分。
2. 只读确认 `git status --short`、`git log -1` 和 `git tag --list v0.1.0`。如果除上述两项预期文档变更外还有未知改动，或 HEAD/tag 不一致，停止并报告；不得清理或覆盖。
3. 本文和 D0 文档已经完成需求澄清与设计评审。不要重新运行 brainstorming，不要分段请求设计确认，也不要创建重复的 `docs/superpowers/` 计划文件。
4. 直接使用 Superpowers 的执行、TDD、系统化调试、自审和完成前验证能力。
5. 不使用 Git worktree，不创建分支，不自动暂存、提交、打标签或清理；验收通过后会另行授权提交。

范围内创建代码、安装已授权依赖、执行迁移、启动/关闭本任务进程、运行测试和只读/限定写入联调均已授权，无需重复询问。

## 2. 本版本目标与非目标

必须完成：

1. `users` 表、Alembic 首个业务迁移和同步的 `database/schema.sql`。
2. 邮箱或手机号注册，Argon2id 密码哈希，注册成功直接签发 JWT。
3. 邮箱或手机号登录，统一错误提示，成功更新 `last_login_at`。
4. Bearer JWT 认证依赖和 `GET /api/v1/auth/me`。
5. 统一请求 ID、成功响应和错误响应在认证接口中的落地。
6. Vue 注册页、登录页、受保护首页、公开系统状态页、路由保护和退出登录。
7. 自动测试、真实 MySQL 迁移/API 联调、Chrome DOM 验证、自审和文档同步。
8. 将后端、前端、`.env.example`、README 和页面显示版本统一更新为 `0.2.0`；本地被忽略的 `.env` 同步 `APP_VERSION=0.2.0`。健康接口因此返回当前版本 `0.2.0`，不得继续显示旧版本。

明确不包含：

- Refresh Token、Cookie 登录、Token 黑名单或服务端登出。
- 短信/邮件验证码、账号验证、密码找回、修改密码、绑定第二种标识。
- 登录限流、验证码或 Redis；可以在文档中标注生产建议，但不能伪造实现。
- 会话、消息、反馈、知识库、文档、RAG、SSE、管理员后台和默认管理员创建命令。
- Qdrant 结构或数据变更；只保留 v0.1.0 健康检查回归。

## 3. 已冻结的 API 契约

基础路径：`/api/v1`。

### 3.1 注册

`POST /api/v1/auth/register`

请求必须且只能提供一种登录标识：

```json
{"email":"alice@example.com","password":"ExamplePass123!"}
```

或：

```json
{"phone":"+8613812345678","password":"ExamplePass123!"}
```

规则：

- `email` 与 `phone` 必须且只能提供一个，未知字段拒绝。
- 密码长度为 8–72 个 Unicode 字符；不得 trim、大小写转换或隐式修改密码。
- 不额外添加 D0 未规定的复杂度规则。
- 邮箱去首尾空白并使用可靠验证器规范化，最终以小写形式保存和比较。
- 手机号使用 `phonenumbers`，默认地区 `CN`；支持常见中国大陆 11 位输入和带国家码输入，验证后统一保存 E.164。拒绝无效号码和分机。
- 默认 `role=USER`、`status=ACTIVE`。
- 成功返回 `201`；重复规范化邮箱或手机号返回 `409 ACCOUNT_ALREADY_EXISTS`。
- 重复判断必须以数据库唯一约束为最终保障，正确处理并发注册竞争。

成功响应严格使用 D0 envelope：

```json
{
  "data": {
    "access_token": "<jwt>",
    "token_type": "bearer",
    "expires_in": 86400,
    "user": {
      "id": "<uuid>",
      "email": "alice@example.com",
      "phone": null,
      "role": "user",
      "status": "active",
      "created_at": "<RFC3339 UTC>"
    }
  },
  "request_id": "<uuid>"
}
```

### 3.2 登录

`POST /api/v1/auth/login`

```json
{"account":"alice@example.com","password":"ExamplePass123!"}
```

- `account` 可以是邮箱或手机号，使用和注册完全相同的规范化逻辑。
- 不存在账号、无效账号格式、错误密码和 `DISABLED` 账号统一返回 `401 INVALID_CREDENTIALS`，不得泄露账号是否存在。
- 不存在账号或账号格式无效时仍对该进程复用的虚拟 Argon2id 哈希执行一次密码校验，再返回统一错误；不能在解析失败后提前返回而绕过虚拟校验。此措施减少可利用的时序差异，但测试不得声称完全消除侧信道。
- 成功登录更新 `last_login_at` 为 UTC，返回与注册相同的 Token/User envelope。
- Argon2 参数升级后，成功登录若 `check_needs_rehash` 为真，在同一受控流程中更新密码哈希。

### 3.3 当前用户

`GET /api/v1/auth/me`

- 使用 `Authorization: Bearer <access_token>`。
- Token 验证成功后必须按 `sub` 查询 MySQL，不能只相信 Token 中的角色或账号状态。
- 用户不存在或已禁用统一返回 `401 UNAUTHORIZED`。
- 成功返回 `200`，`data` 为上面的 `user` 对象，并包含 `request_id`。
- 缺失、格式错误、签名错误、issuer/audience 错误、过期或尚未生效 Token 均返回 `401 UNAUTHORIZED` 并设置 `WWW-Authenticate: Bearer`。

### 3.4 统一错误与请求 ID

认证接口的已知错误必须采用：

```json
{
  "error": {
    "code": "INVALID_CREDENTIALS",
    "message": "账号或密码错误",
    "details": {},
    "retryable": false
  },
  "request_id": "<uuid>"
}
```

- 实现应用级错误类型与异常处理器；禁止在每个路由中复制 envelope 拼装。
- FastAPI/Pydantic `RequestValidationError` 转换为稳定 `422 VALIDATION_ERROR` 和 `details.fields`。只保留字段路径、稳定原因码和安全限制信息；禁止把 Pydantic error 中的 `input`、密码原值、SecretStr、请求 body 或未经筛选的 `ctx` 放入响应/日志。
- 客户端提供合法 UUID `X-Request-ID` 时沿用；缺失或非法时生成新 UUID。
- 所有响应设置 `X-Request-ID` 头。健康接口 body 保持 v0.1 精确契约，不额外加入字段。
- Token 响应设置 `Cache-Control: no-store` 和 `Pragma: no-cache`。
- 响应和日志不包含密码、Hash、Token、数据库 URL、私有地址、请求 body 或内部堆栈。
- 如果 JWT 配置缺失或仍为占位值，应用和 `/health/live` 仍可启动；认证端点返回 `503 AUTH_NOT_CONFIGURED`，不得用假 Secret 继续。

## 4. 数据库模型与迁移

只新增 `users` 业务表：

| 字段 | MySQL 类型 | 规则 |
| --- | --- | --- |
| `id` | `CHAR(36)` | UUID 主键 |
| `email` | `VARCHAR(255)` | nullable，唯一 |
| `phone` | `VARCHAR(32)` | nullable，唯一 |
| `password_hash` | `VARCHAR(255)` | not null，Argon2id |
| `role` | `VARCHAR(20)` | `USER` / `ADMIN` |
| `status` | `VARCHAR(20)` | `ACTIVE` / `DISABLED` |
| `last_login_at` | `DATETIME(6)` | nullable，UTC |
| `created_at` | `DATETIME(6)` | not null，UTC |
| `updated_at` | `DATETIME(6)` | not null，UTC |

要求：

1. 使用 SQLAlchemy 2.x typed declarative model；数据库常量使用应用 Enum，API 输出转换成小写。
2. MySQL 使用命名唯一索引和命名 `CHECK`：email/phone 至少一个非空、role/status 值合法。由于项目数据库默认 collation 不区分大小写，role/status 列或 CHECK 必须使用 binary/case-sensitive 比较，确保数据库只接受 `USER/ADMIN` 与 `ACTIVE/DISABLED` 的规范大写值。
3. 两个 nullable 唯一字段必须允许其他用户在另一标识列为 `NULL`。
4. 所有应用写入时间使用 UTC；数据库读取后 API 输出 RFC 3339 UTC。
5. 使用 Repository 封装查询/写入；Route 不写 SQL，Service 负责事务、冲突和认证编排。
6. 初始化 Alembic，连接信息从现有 Settings/SQLAlchemy URL 构造，不把密码写进 `alembic.ini`。
7. 创建明确命名的首个 revision，例如 `0001_create_users`，包含 `upgrade()` 和 `downgrade()`；本地真实库只执行 upgrade，不对含数据的开发库执行 downgrade。
8. 创建 `backend/database/schema.sql`，其 users 定义、索引和约束必须与迁移一致；不包含账号、密码或测试用户。
9. 本版不创建 `seed.sql`、管理员账号或其他业务表。
10. Alembic `upgrade head` 可重复检查；已在 head 时不重复建表。
11. 只把命名的邮箱/手机号唯一约束冲突映射为 `ACCOUNT_ALREADY_EXISTS`；其他 `IntegrityError` 和数据库异常必须回滚并按依赖/内部错误处理，禁止把所有数据库错误伪装成重复账号。
12. 注册开始数据库写入前先确认 JWT 配置有效；用户创建、Hash 持久化和唯一约束提交成功后才返回 Token。登录中的 `last_login_at` 与可选 rehash 更新在同一事务中完成，任何失败都必须回滚。

## 5. 密码与 JWT 安全设计

允许新增并精确锁定以下后端依赖的当前稳定兼容版本：

- `alembic`
- `argon2-cffi`
- `PyJWT`
- `email-validator`
- `phonenumbers`

如果 `phonenumbers` 当前发行包缺少 mypy 可用类型信息，允许仅在开发依赖中加入并锁定 `types-phonenumbers`；不得用全局 `ignore_missing_imports` 掩盖应用错误。

禁止引入 Passlib、bcrypt、python-jose、Authlib 或重复功能的认证框架。

Argon2id 参数通过 Settings 配置，默认：

```dotenv
ARGON2_TIME_COST=3
ARGON2_MEMORY_COST_KIB=65536
ARGON2_PARALLELISM=4
ARGON2_HASH_LENGTH=32
ARGON2_SALT_LENGTH=16
```

- 显式使用 Argon2 Type.ID。
- 测试可以依赖注入更低成本参数，但不能改变生产默认值。
- 任何日志、异常或响应都不得包含明文密码或完整 Hash。
- Argon2 hash/verify/rehash 属于 CPU/内存密集操作，异步 API 路径必须使用 AnyIO/Starlette 的线程卸载能力执行，不能直接阻塞事件循环。
- 虚拟哈希由进程级缓存的密码服务在内存中生成一次并复用，不能每请求重新生成，也不要把看似真实的完整 Argon2 Hash 常量提交到仓库。虚拟密码使用进程内随机值，不记录、不输出。

JWT 使用：

```dotenv
JWT_SECRET_KEY=replace_with_at_least_32_random_bytes
JWT_ALGORITHM=HS256
JWT_ACCESS_TOKEN_EXPIRE_SECONDS=86400
JWT_ISSUER=ai-customer-service
JWT_AUDIENCE=ai-customer-service-web
JWT_CLOCK_SKEW_SECONDS=30
```

- `JWT_SECRET_KEY` 使用 SecretStr，去除首尾空白后至少 32 bytes，并拒绝明确占位值。
- `JWT_ALGORITHM` 配置只能为 `HS256`，其他值视为认证配置无效。decode 时显式传 `algorithms=["HS256"]`，不接受 Token header 决定算法。
- Claims 至少包含 `sub`、`jti`、`iat`、`nbf`、`exp`、`iss`、`aud`；`sub/jti` 为 UUID 字符串。
- 可以包含 role，但后续授权仍以数据库当前用户为准。
- 不记录或持久化 Access Token；本版不实现吊销和刷新。
- 本地真实联调允许生成随机 JWT Secret 并只写入被 Git 忽略的 `.env`，生成过程不得打印 Secret。

## 6. 推荐后端职责结构

允许在保持职责不变时调整文件名：

```text
backend/
  alembic.ini
  alembic/
    env.py
    script.py.mako
    versions/0001_create_users.py
  database/schema.sql
  app/
    api/dependencies/auth.py
    api/routers/auth.py
    core/errors.py
    core/request_id.py
    core/security.py
    db/base.py
    db/models/user.py
    repositories/user_repository.py
    services/auth_service.py
    schemas/auth.py
    schemas/common.py
    schemas/user.py
```

现有 v0.1 健康模块必须保持兼容。不要为了认证重写 Qdrant、健康探测或现有配置架构。

## 7. 前端认证闭环

允许新增并锁定 `vue-router` 当前稳定兼容版本。禁止引入 Pinia、Axios、大型 UI 框架或本版未使用的依赖。

路由冻结为：

| 路径 | 权限 | 页面 |
| --- | --- | --- |
| `/login` | 公开，已登录时跳 `/` | 登录 |
| `/register` | 公开，已登录时跳 `/` | 注册 |
| `/status` | 公开 | v0.1 系统状态页 |
| `/` | 需要登录 | 最小用户首页 |
| 其他 | - | 重定向 `/`，再由 guard 判断 |

要求：

1. 将现有状态 UI 移到独立 `SystemStatusView`，行为和测试不回退。
2. 注册页允许选择邮箱或手机号，只提交选择的标识；密码不自动 trim。
3. 登录页使用统一 `account + password`。
4. 使用小型 typed auth store/composable，不引入 Pinia。
5. Access Token 仅保存到 `sessionStorage`，不使用 `localStorage`、Cookie 或 URL；文档说明该方案仍受 XSS 风险影响。
6. 页面刷新时如有 Token，先调用 `/auth/me` 恢复用户；失败则清除 Token。
7. Router guard 必须等待初始化完成，避免登录页/受保护页闪烁和循环跳转。
8. API 客户端自动添加 Bearer Token 和 `X-Request-ID=crypto.randomUUID()`；收到认证接口以外的 `401` 时清除登录态并跳转登录。
9. 登录成功按安全的内部 `redirect` query 返回原页面；禁止开放重定向到外部 URL。
10. 退出登录只清理客户端 Token/用户状态并跳转 `/login`，不伪造后端登出接口。
11. 受保护首页只显示欢迎信息、当前用户安全字段、退出按钮和状态页入口，不实现聊天或会话占位功能。
12. 表单使用正确 label、autocomplete、loading/disabled、字段错误和服务端错误；不得把密码或 Token输出到控制台。
13. `/health/ready` 的预期 `503` 仍按合法状态响应处理。

## 8. 允许修改的范围

可以创建/修改：

- `backend/app/**`
- `backend/tests/**`
- `backend/alembic.ini`
- `backend/alembic/**`
- `backend/database/**`
- `backend/requirements.txt`
- `backend/requirements-dev.txt`
- `backend/pyproject.toml`
- `backend/README.md`
- `frontend/src/**`
- `frontend/package.json`
- `frontend/package-lock.json`
- `frontend/vite.config.ts`、测试/类型/ESLint 配置（确有需要时）
- `frontend/README.md`
- 根 `.env.example`、`运行指南.md`、`项目说明.md`
- `docs/API文档.md`：只同步本版实际认证/错误细节，不改变冻结路径和主要字段
- `docs/DEVELOPMENT_ROADMAP.md`：只在最终报告前更新当前进度
- 被 Git 忽略的本地 `.env`：只补 JWT 与本地运行配置，不输出内容

禁止修改：

- `docs/数据库设计.md` 的已冻结实体关系。
- `docs/AI架构设计.md`、`docs/RAG评估报告.md`。
- v0.1.0 Git 提交或标签。
- Qdrant 容器、Collection、数据卷和 VM 配置。

禁止执行 `git add/commit/push/reset/clean`、rebase、amend、标签移动或删除用户文件。

## 9. 自动测试要求

全部旧测试必须继续通过。新增测试至少覆盖：

### 9.1 后端确定性测试

- users model 的列、索引、约束和枚举映射。
- email：空白/大小写规范化、无效格式、重复规范化值。
- phone：中国大陆本地格式、`+86` 格式、E.164 结果、无效号码/分机。
- register：email 成功、phone 成功、两者都有、两者都无、8/72 字边界、7/73 失败、密码空白不被 trim、未知字段拒绝。
- 并发/竞争导致的唯一约束 `IntegrityError` 转换为 `409 ACCOUNT_ALREADY_EXISTS`。
- Argon2id hash/verify、错误密码、needs_rehash 更新路径；响应和日志不含明文/Hash。
- login：email/phone 成功、大小写/格式规范化、账号不存在、错误密码、无效账号、禁用账号统一 `401 INVALID_CREDENTIALS`。
- 账号不存在仍调用虚拟哈希校验，不通过精确耗时断言制造脆弱测试。
- JWT claims、签名、固定算法、过期、nbf、issuer、audience、非法 sub、缺失 Bearer。
- `/auth/me` 每次查库，用户删除/禁用后旧 Token 不能继续使用。
- request ID 合法沿用、非法重新生成，成功/错误 envelope 和响应头一致。
- 422 校验错误不包含 password、Pydantic `input` 或未经筛选的 ctx；日志不记录注册/登录请求 body。
- JWT 配置缺失时健康接口仍可用，认证接口为 `503 AUTH_NOT_CONFIGURED`。
- Token 响应含 no-store/no-cache；日志与错误无 Token、密码、Hash、数据库连接。
- 关闭资源和 v0.1 健康检查回归。

测试使用 Repository/Hasher/Clock/JWT 依赖替身或隔离 fixture，不依赖付费 API、Qdrant 或真实用户数据。

### 9.2 前端测试

- 登录/注册表单成功、验证失败、服务端 401/409/422/503 和网络失败。
- 注册切换 email/phone 时不会同时提交两种标识，密码不 trim。
- sessionStorage 保存/恢复/清除 Token，初始化 `/auth/me` 成功与失败。
- 路由 guard：未登录保护、已登录禁止回登录页、安全内部 redirect、拒绝外部 redirect。
- API 请求 Bearer 与 Request ID，401 清理；Token/密码不写控制台。
- 退出登录、loading 防重复提交、可访问 label/autocomplete。
- `/status` 既有 503 展示、重试和取消测试继续通过。

## 10. 真实 MySQL 与端到端冒烟验收

自动测试、lint、typecheck 和 build 通过后，由你完成真实环境验证：

1. 复用根 `.env` 中用户已有的本机 MySQL 管理员账号，不创建新账号、不输出凭据。
2. 如果 `ai_customer_service` 已存在则直接使用；只允许本版 Alembic 在该库创建 `alembic_version` 和 `users` 表及其索引/约束，不创建其他业务表。
3. 运行 `alembic upgrade head`，再次运行确认已在 head；检查实际 schema 与 migration/schema.sql 一致。
4. 在本地 `.env` 生成并写入随机 JWT Secret，不打印 Secret；不要修改 `.env.example` 的占位性质。
5. 启动 FastAPI，回归 `/health/live` 和 `/health/ready`；Qdrant 只读健康检查仍应正常，不做任何写入。
6. 使用随机、明显属于测试的数据完成真实 API 流程：
   - email 注册 `201` → `/auth/me 200` → 重复注册 `409` → 错误密码登录 `401` → 正确登录 `200`。
   - phone 注册 `201` → 规范化后登录 `200` → `/auth/me 200`。
   - 无 Token/无效 Token `/auth/me 401`。
7. 只通过受控查询确认 password_hash 为 Argon2id 且不等于测试明文，email/phone 已规范化，成功登录更新 `last_login_at`；不得输出完整 Hash、Token 或密码。
8. 按已记录的精确测试用户 UUID 删除本次冒烟测试创建的用户；删除前验证 UUID 和标识属于本次随机测试数据，禁止使用模糊条件或影响其他用户。
9. 启动前端，使用 Chrome headless `--dump-dom` 验证 `/login`、`/register` 页面由真实 Vue 渲染，并验证未登录访问 `/` 会进入登录页。当前模型无多模态能力，不以截图作判断，不新增 Playwright。
10. 表单交互、认证恢复和已登录页面由 Vitest 组件/路由测试证明；不要为真实鼠标点击引入大型 E2E 依赖。
11. 关闭本任务启动的进程，确认没有残留。

真实验收产生的 Token、测试密码、临时脚本、DOM 输出和随机测试身份必须位于系统临时目录或进程内，不得进入 Git。

## 11. 必须执行的检查

至少运行并报告：

```text
Backend:
- dependency install/sync
- Alembic upgrade and current/head verification
- Ruff
- mypy
- pytest（旧测试 + 新测试）

Frontend:
- npm install/lockfile consistency
- ESLint
- vue-tsc/typecheck
- Vitest run
- production build

Integration:
- real MySQL migration/schema inspection
- real auth API smoke matrix
- v0.1 health/Qdrant regression
- Chrome real DOM checks
```

安全检查：

- `.env` 继续被 ignore 且未被 Git 跟踪，不读取或输出其全文。
- 搜索时排除 `.env/.venv/node_modules/dist/.git/.reasonix` 和临时目录。
- 确认无真实密码、JWT Secret、Access Token、API Key、私有 IP、完整 Argon2 Hash 或测试临时文件进入仓库。
- `git status --short` 完整报告；不以未跟踪文件不存在为前提，因为本版文件应显示修改/新增。
- 自审所有变更，检查事务、竞争条件、异常映射、Token 安全、路由保护、测试有效性和版本范围；修复后重跑受影响检查。

## 12. 阻塞提问格式

普通实现问题自行解决。只有架构/契约/范围变化、破坏性操作、依赖授权之外的新包或缺少用户专属配置时，暂停受影响部分并发送：

```text
Context: 当前阶段、相关文件和已经完成的非阻塞工作
Question: 一个明确问题
Options: 2–3 个选项及影响
Recommendation: 建议与理由
Evidence: 错误摘要、命令结果或契约位置；不得包含凭据
```

## 13. 最终报告格式

完成后一次性报告：

1. 新增/修改文件和职责。
2. 数据库迁移 revision、真实 upgrade/head、users schema/index/constraint 结果。
3. 注册、登录、`/auth/me`、统一错误和前端路由的已实现行为。
4. 全部命令以及通过/失败/跳过数量，区分替身测试和真实联调。
5. 真实 API 状态矩阵，不显示 Token、密码、Hash、私有地址或真实账号。
6. Chrome DOM 与前端路由验证证据。
7. 自审发现、修正和重跑结果。
8. 安全扫描、未完成项、warning 和风险。
9. `git status --short` 完整结果。

不得隐藏失败/跳过项，不得声称未运行的测试通过，不得提前实现 v0.3.0，也不得创建 Git 提交。
