# AI Customer Service — Backend (v0.1.0)

v0.1.0 后端骨架：配置加载、FastAPI 存活/就绪健康检查、MySQL 与 Qdrant 轻量只读连接探测。

## 环境要求

- Python 3.12（Windows 原生）
- MySQL 8（可选，`/health/ready` 探测需要）
- Qdrant 服务（可选，通过 `QDRANT_URL` 访问；本版只读 `get_collections()`）

## 安装

在项目根目录把 `.env.example` 复制为 `.env` 并填写本地配置：

```powershell
Copy-Item -Path .env.example -Destination .env
```

在 `backend` 目录创建虚拟环境并安装依赖：

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
```

`requirements-dev.txt` 通过 `-r requirements.txt` 包含全部运行依赖，一次安装即可复现。

## 检查与测试

```powershell
.\.venv\Scripts\ruff check .
.\.venv\Scripts\mypy app
.\.venv\Scripts\python -m pytest
```

## 启动

```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

浏览器访问：

- `GET http://127.0.0.1:8000/health/live` — 进程存活，返回 `200`
- `GET http://127.0.0.1:8000/health/ready` — 检查 MySQL、Qdrant 与 AI 配置；全部就绪返回 `200`，任一不可用返回 `503`，响应体均为 `{"status": ..., "dependencies": {...}}`

说明：

- `v0.1.0` 不调用任何模型付费 API；模型配置未填时 `/health/ready` 会如实返回 `llm_config/embedding_config=not_configured` 并整体返回 `503`，MySQL、Qdrant 仍各自独立显示状态。
- 配置从项目根目录 `.env` 与进程环境读取，进程环境优先；`EMBEDDING_DIMENSIONS` 可留空。
- 浏览器代码不接触任何数据库、Qdrant 或模型凭据。
