# Reasonix Implementation Instruction — v0.1.0 Restart Revision

请在一个新的 Reasonix/DeepSeek 对话中完整读取并执行本文。该任务是清理后的 `v0.1.0` 重启版，只实现本版本，不得提前实现后续业务版本。

## 1. 你的角色与工作方式

你是本项目的执行工程师，负责按照已经冻结的设计完成代码、自动测试、真实环境联调、自我代码审查、问题修复和证据报告。你可以使用 Superpowers 进行计划、测试驱动开发和系统化调试，但不得自行改变架构、接口契约或版本范围。

Codex 负责架构、技术决策、范围和验收标准，不替你编写实现、运行测试或做常规逐行代码审查。你必须自行完成执行性工作，并提供可核验的原始结果；用户只负责转发问题及在本机填写不会发送到对话中的真实配置。

项目根目录：

```text
D:\wendang\ChatGPT\ai-customer-service
```

开始前必须：

1. 阅读 `docs/DEVELOPMENT_ROADMAP.md`、`docs/API文档.md`、`docs/数据库设计.md`、`docs/AI架构设计.md` 和 `docs/RAG评估报告.md`。
2. 查看当前 `git status`，保留所有现有文件和用户修改。
3. 在自己的工作区记录仅针对本版本的简短实施计划，然后直接开始编码；不要再把设计拆成多段要求用户逐段确认。
4. 采用测试先行或至少测试与实现同步的方式工作。
5. 只有遇到会改变冻结架构、接口、范围或确实缺少外部配置的阻塞问题时才提问；普通实现细节由你依据本文完成。

本文本身就是本版实施基线。不要再创建第二份架构或实施计划文档；如果 Superpowers 需要计划状态，使用其内部任务状态即可，避免在 `docs/superpowers/` 产生重复计划。

本文以及它引用的 D0 文档已经由用户批准，等同于完成了需求澄清和设计评审。不要重新运行 brainstorming、重新设计架构或再次请求计划批准；直接使用 Superpowers 的执行、TDD、调试和完成前验证能力。

直接在上述项目目录和当前 `main` 分支工作。不要使用 Superpowers 的 Git worktree、自动建分支、自动提交或自动清理能力；当前仓库尚无基线提交，这些操作既无必要也可能损坏未跟踪的 D0 文件。

用户已经授权在第 4 节文件范围内创建实现、在 `backend/.venv` 和 `frontend/node_modules` 安装依赖、启动并关闭本任务自己的前后端进程，以及执行本文规定的测试和只读联调；这些操作不需要再次询问。超出范围、破坏性操作和需要新增权限的动作仍必须提问。

## 2. 已冻结的环境与边界

- Vue、Vite、Node.js、FastAPI、Python 和 MySQL 在 Windows 原生运行。
- Qdrant 在 Ubuntu Docker 中运行，通过 `QDRANT_URL` 访问。
- 当前开发环境已存在本项目专属 Qdrant 服务。正常联调只通过 `QDRANT_URL` 访问，不登录 VM。
- 只有 `QDRANT_URL` 无法连接时，才可使用用户单独提供的本地连接信息和已配置的 SSH Key，对名称精确为 `ai-customer-service-qdrant` 的容器执行只读 `docker ps/inspect/logs --tail 100/stats --no-stream` 和端口检查。若确认该容器仅为 `stopped`，允许执行一次精确的 `docker start ai-customer-service-qdrant`。不得操作名称为 `qdrant` 的旧项目容器或任何其他容器、镜像、网络和数据卷。
- 不要创建 Dockerfile、Docker Compose、Nginx、Redis、Celery 或整套应用容器化配置。
- 不要在代码、测试、README 或日志中写入私有 IP、数据库密码、SSH 凭据或真实 API Key。
- 不要修改模型具体版本、Embedding 维度、检索阈值等尚待评测的决策。

## 3. 本版本目标

创建可安装、可启动、可测试的前后端骨架，并验证配置、MySQL 和 Qdrant 的连接边界。

本版本只包含：

1. 最终提交需要的基础目录结构。
2. 后端环境配置加载。
3. FastAPI 存活和就绪健康检查。
4. MySQL 与 Qdrant 的轻量连接探测。
5. Vue 健康状态页。
6. 后端/前端最小自动测试、静态检查和启动文档。

明确不包含：注册登录、JWT、业务表、知识库上传、解析切块、Embedding、BM25、RAG、SSE 问答、聊天 UI、管理后台或模拟这些功能的占位接口。

## 4. 允许创建或修改的文件

可以创建：

```text
backend/
  app/
  tests/
  database/
  requirements.txt
  requirements-dev.txt
  pyproject.toml
  README.md
frontend/
  src/
  index.html
  package.json
  package-lock.json
  vite.config.ts
  vitest.config.ts（仅在确有需要时）
  tsconfig*.json
  eslint.config.*
  README.md
```

可以在必要时更新：

- 根目录 `.env.example`：只能补充确实由本版代码读取的变量，不能写真实值。
- 根目录 `运行指南.md`：把预期命令替换成实际验证过的命令。
- 根目录 `.gitignore`：只能补充本版新产生的缓存、构建产物或本地配置。

不得修改 D0 已冻结文档中的数据库关系、API 路径、健康响应契约、SSE 格式或 RAG 决策。如发现矛盾，停止相关实现并按第 10 节提问。

## 5. 后端实现要求

建议保持以下职责边界，允许在不改变职责的前提下调整具体文件名：

```text
backend/app/
  api/routers/health.py
  core/config.py
  db/session.py
  integrations/qdrant.py
  schemas/health.py
  main.py
```

要求：

1. 使用 FastAPI、Pydantic Settings、SQLAlchemy 2.x 异步引擎、`asyncmy` 和异步 Qdrant Client。
2. 使用 `requirements.txt` 和锁定的直接依赖版本；`requirements-dev.txt` 通过 `-r requirements.txt` 包含运行依赖，再精确锁定开发测试依赖，确保一次安装可复现。
3. 配置从项目根目录 `.env` 和进程环境读取；进程环境优先。`backend/app/core/config.py` 以 `Path(__file__).resolve().parents[3]` 定位项目根，不能依赖启动时所在目录来猜测 `.env` 路径。
4. MySQL 连接配置使用离散环境变量构造，正确处理密码中的特殊字符；不要手工拼接未经转义的 URL。
5. `GET /health/live` 严格返回：

```json
{
  "status": "ok",
  "service": "backend",
  "version": "0.1.0"
}
```

6. `GET /health/ready` 并发或独立检查：
   - MySQL：执行轻量 `SELECT 1`。
   - Qdrant：调用轻量健康/集合列表接口，不创建集合、不写数据。
   - Qwen 与 Embedding：本版本只检查必需配置是否为非空且不是明显占位值，不调用付费 API。
7. 全部就绪时返回 HTTP `200` 和 D0 契约中的 `status=ready`；任一必需项不可用时返回 HTTP `503`、`status=not_ready`，并按依赖给出稳定状态值。
8. 健康响应不得返回连接字符串、主机地址、用户名、异常堆栈或上游完整错误。
9. `/health/live` 不依赖外部服务；MySQL/Qdrant 不可用时应用仍能启动并提供存活检查。
10. 外部检查必须设置较短、可配置的超时；应用关闭时释放数据库引擎和 Qdrant 客户端。
11. CORS 来源来自配置，只允许本地前端开发来源，不使用 `*` 与凭据组合。
12. 不在导入模块时连接外部服务，不在应用启动时创建业务数据库、表或 Qdrant Collection。
13. MySQL 与 Qdrant 探测分别使用 `asyncio.wait_for` 和 `HEALTHCHECK_TIMEOUT_SECONDS` 建立真正的超时边界；单项超时只能将该依赖标记为 `down`，不能取消其他检查。
14. CORS 使用 `allow_credentials=False`。允许方法显式覆盖 REST 方法与 `OPTIONS`；允许请求头至少包括 `Authorization`、`Content-Type`、`X-Request-ID` 和 `X-Idempotency-Key`。
15. 健康检查失败可以写结构化 warning，但只记录依赖名、异常类型和结果状态，不记录 `str(exception)`、连接信息或 traceback。
16. `EMBEDDING_DIMENSIONS` 使用可缺省的正整数配置；Pydantic Settings 设置 `env_ignore_empty=True` 和 `extra="ignore"`，`.env.example` 中该值留空。根 `.env.example` 包含后续版本预留变量，未被 v0.1 Settings 声明的变量必须被安全忽略。未配置维度不能阻止应用启动，只会令 `embedding_config=not_configured`。
17. 占位值检测只匹配明确形式，例如 `replace_`、`your_`、`change_me`、`changeme`、`<...>`、`example`、`placeholder`，忽略大小写并去除首尾空白；禁止因为值中偶然包含 `xxx` 就判定无效。
18. `GET /health/ready` 无论成功或失败都必须返回完整 `ReadyResponse`。失败时直接设置 HTTP `503`，不能改成 `HTTPException` 的统一错误结构；四个依赖字段必须始终存在。
19. `CORS_ORIGINS` 在 `.env.example` 中是逗号分隔字符串。必须显式去除空白、删除空项并校验每项；不能把它直接声明为未加解析器的 `list[str]`，否则 Pydantic 会按 JSON 解析而导致示例配置启动失败。任何 `*` 值均拒绝。
20. `llm_config=configured` 必须同时满足 Qwen API Key、Base URL、Primary Model、Aux Model 有效；`embedding_config=configured` 必须同时满足 OpenAI API Key、Base URL、Embedding Model 有效且 Dimensions 为正整数。两组检查互不影响。
21. MySQL 密码与可选 Qdrant API Key 使用秘密类型或等效保护，配置对象的 `repr`、错误和日志不得暴露其值。
22. Qdrant 客户端显式使用 REST/HTTP（`prefer_grpc=False`），因为当前开发环境只提供项目 Qdrant 的 HTTP 映射端口；不得假设 gRPC 端口可以访问。

后端测试至少覆盖：

- 项目根 `.env` 定位不受当前启动目录影响，进程环境优先于 `.env`。
- 逗号分隔 CORS 来源解析、空项清理和 `*` 拒绝。
- MySQL 密码含特殊字符时仍由 `URL.create()` 正确构造且不会泄漏到日志/响应。
- AI 占位值、空维度、非法维度与完整配置的判定。
- 存活接口精确响应和 HTTP `200`。
- 所有依赖成功时就绪接口返回 `200`。
- MySQL 失败时返回 `503`，且 Qdrant 状态仍可独立报告。
- Qdrant 失败或超时时返回 `503`。
- AI 配置缺失/仍为示例占位值时返回 `503`。
- 响应中不泄漏连接字符串、密码或原始异常。
- 未创建资源时与已创建资源时，shutdown 清理都能幂等完成。

这里明确区分两层验证：

- 第一层是可重复执行的 `pytest/Vitest` 测试套件。它必须使用依赖替身或 monkeypatch，不能连接真实 MySQL、Qdrant 或付费 API，确保面试官在没有外部服务时也能运行测试。
- 第二层是测试套件通过后的真实环境验收冒烟测试，由第 9.1 节规定，必须实际连接开发机 MySQL 和 VM Qdrant。

测试套件必须在替换依赖后调用 `create_app()` 创建独立实例，或使用明确的 FastAPI dependency override，不能依赖模块导入顺序碰巧生效。

## 6. 前端实现要求

使用 Vue 3、TypeScript 和 Vite，保留 `package-lock.json`。页面只实现清晰简洁的系统状态壳，不提前制作聊天或登录页面。

页面需要：

1. 显示项目名称、当前版本和“环境连接检查”说明。
2. 分别展示 Backend、MySQL、Qdrant、Qwen Config、Embedding Config 的状态。
3. 页面加载时调用 `/health/live` 和 `/health/ready`；提供手动重新检查按钮。
4. 正确区分 `loading`、`up/configured`、`down/not_configured` 和“后端无法访问”。`fetch` 收到 `/health/ready` 的 HTTP `503` 时仍必须解析合法的 `ReadyResponse` 并显示每项状态，不能把它误判为网络断开。
5. 从根目录 `.env` 的 `VITE_API_BASE_URL` 读取后端地址。`vite.config.ts` 明确设置 `envDir` 指向项目根；Vite 只会向浏览器暴露 `VITE_` 前缀变量，浏览器代码不得出现 MySQL、Qdrant 或模型凭据。
6. 请求具有短超时或可取消能力；组件卸载后不更新已销毁状态。
7. 布局在桌面和手机宽度均可读，使用少量原生 CSS 即可，不引入大型 UI 框架。
8. 本版本健康检查使用原生 `fetch`，不提前安装 Axios 或完整状态管理框架。

前端测试至少覆盖：

- 健康结果成功时正确渲染各项状态。
- `/health/ready` 返回 `503` 但响应体合法时，仍正确渲染各依赖状态。
- 后端请求失败时显示可理解的错误而不是白屏。
- 手动重新检查会再次发起请求。
- 组件卸载或新请求替换旧请求时取消未完成请求，不产生过期状态覆盖。

## 7. 版本与工具链要求

- 使用当前稳定版依赖，不使用 alpha、beta、RC 或来源不明的包。
- Python 目标版本为 3.12；Node.js 目标版本为 24。
- 保留前端 lockfile；Python 直接依赖必须精确锁定，避免只写宽泛范围。
- 配置 Ruff、mypy、pytest、Vitest、ESLint、Vue TypeScript 检查和生产构建命令。
- 不加入本版本没有实际使用的框架或依赖。
- `backend/.venv` 是上次中止后保留且被 Git 忽略的本地环境，可以复用，但不是依赖真相来源。生成新的锁定依赖文件后必须重新执行安装同步，并以依赖文件为准。
- mypy 不得通过全局忽略应用代码错误来伪造通过；第三方库确实缺少类型信息时只能做最小、定向配置。
- Vitest 的验收命令必须使用一次性 run 模式，不能留下 watch 进程等待输入。

## 8. README 与运行指南

`backend/README.md` 和 `frontend/README.md` 必须给出 Windows PowerShell 可执行命令。根目录 `运行指南.md` 应包含经过验证的整体顺序：

1. 复制并填写 `.env`。
2. 准备 MySQL 与 Qdrant。
3. 创建 Python 虚拟环境并安装依赖。
4. 运行后端检查、测试和服务。
5. 安装前端依赖，运行检查、测试、构建和开发服务。
6. 浏览器访问地址与两个健康接口。

命令不能依赖全局安装的项目包，不能包含开发机私有地址或任何真实凭据。

## 9. 完成前必须执行

你负责执行全部测试和自我审查。至少运行并报告实际结果：

```text
Backend:
- Ruff check
- mypy
- pytest

Frontend:
- ESLint
- vue-tsc / typecheck
- Vitest
- production build
```

### 9.1 真实环境联调

`pytest/Vitest` 测试套件通过后，还必须由你执行单独的真实环境验收冒烟测试。这一步不是测试替身的一部分，也不能交给 Codex 重复执行：

1. 使用本地 `.env` 连接 Windows MySQL 和已经存在的项目专属 Qdrant；只做 `SELECT 1` 与只读 `get_collections()`，不得创建表、Collection 或写入数据。
2. 当前本地开发允许使用用户已有的 MySQL 管理员账号，不创建新的项目账号。若缺少凭据，让用户只在被 Git 忽略的根 `.env` 中自行填写；不得要求用户把密码或 Key 发到对话、命令参数、脚本或可提交文件中。若独立的 `ai_customer_service` 数据库不存在，可以在用户明确授权后只创建该数据库。先继续完成所有不受影响的工作，只有真实联调阶段可以因此暂停。
3. 启动 FastAPI，验证 `/health/live` 为精确 `200` 响应。
4. 验证 `/health/ready` 中真实 MySQL 和 Qdrant 均为 `up`。本版本不调用模型 API；如果真实模型配置尚未确定，允许总体返回 `503`，但必须如实显示 `llm_config/embedding_config=not_configured`。
5. 启动前端，实际验证页面能够读取两个接口、展示各依赖状态、处理 `503` 响应，并能通过按钮重新检查。
6. 验证后关闭本次启动的前后端进程，不得停止用户原有服务。

因此，`v0.1.0` 同时要求两项都完成：

- 测试套件：使用替身，覆盖成功、失败、超时和无泄漏等确定性场景。
- 真实验收：实际连接 MySQL 和 Qdrant，只读验证当前开发环境确实可用。

真实联调报告必须区分：替身测试套件、真实 MySQL/Qdrant 探测、前端实际运行验证。不能用其中一项替代另一项，也不能声称调用了本版本明确禁止调用的付费模型 API。

### 9.2 自我代码审查

你必须在最终报告前自行审查全部新增文件，至少检查：职责边界、异常路径、资源释放、超时、类型、测试有效性、前端状态机、文档与实际命令一致性，以及是否出现超出 v0.1.0 的实现。发现问题后先修正并重新运行受影响测试，再报告最终结果。

还需检查：

- `git status --short`
- 使用 `git check-ignore` 和 `git ls-files` 确认 `.env` 被忽略且没有被 Git 跟踪；不要输出 `.env` 内容。
- 搜索项目文本文件时排除 `.env`、`.venv`、`node_modules`、构建产物和 Git 元数据，确认没有 API Key、密码、私有 IP 或 SSH 信息。
- 当前仓库尚无基线提交且实现文件为未跟踪状态，因此普通 `git diff --check` 不能覆盖新文件，禁止把空 diff 当作审查通过。由 Ruff/ESLint/Prettier（如配置）、类型检查和逐文件自审覆盖当前阶段；建立首个提交前再执行 `git diff --cached --check`。

不要执行 `git add`、`git commit`、`git push`、重置、清理或删除用户文件。完成后由 Codex 依据你的测试、自审和联调证据判断是否满足验收标准；Codex 不会替你重复这些执行工作。首个提交将在验收通过后由单独指令授权，仍由 Reasonix 执行。

## 10. 遇到问题时的提问格式

如果问题会影响架构、接口、依赖、版本范围或需要用户在本机补充真实配置，不要猜测。只暂停受影响部分，并向用户发送：

```text
Context: 当前做到哪里、涉及哪些文件
Question: 需要决定的唯一问题
Options: 2–3 个可行选项及影响
Recommendation: 你的建议及理由
Evidence: 已运行的命令、错误摘要或文档冲突位置
```

用户会把问题交给 Codex 决策。与该问题无关且安全的本版本工作可以继续。

## 11. 最终回报格式

完成后只回报事实：

1. 新增/修改的文件。
2. 已实现行为。
3. 实际执行的全部检查与测试命令，以及通过/失败/跳过数量。
4. 真实 MySQL/Qdrant 联调的状态矩阵与健康接口 HTTP 状态，隐藏实际地址和凭据。
5. 前端实际运行验证步骤和观察结果。
6. 自我代码审查发现的问题、修正内容及重跑结果；如果没有发现问题，也要明确报告检查范围。
7. 尚未完成、跳过或需要外部配置的内容。
8. 安全扫描结果和 `git status --short` 完整结果。

保留关键命令的原始输出或忠实摘录，使结果可以核验。不要声称未实际运行的测试已经通过，不要隐藏失败或跳过项，也不要把下一版本功能描述为已实现。
