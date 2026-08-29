# Project Agent Instructions

## 1. Authority and collaboration

This repository is developed through a three-party workflow:

- The user owns the project, local environment, credentials, and final external actions.
- Codex makes requirement, architecture, version-scope, safety, and acceptance decisions.
- The active coding agent performs implementation work: editing code, migrations, dependency operations, tests, real local integration, self-review, fixes, cleanup, and evidence reporting.

Follow the current user message and the active version instruction under `docs/instructions/`. Do not implement future items merely because they appear in roadmap or design documents. If a version instruction conflicts with this file, stop and report the exact conflict instead of silently choosing one.

## 2. Workspace and shell discipline

- Canonical repository root: `D:\wendang\ChatGPT\ai-customer-service`.
- Do not use the obsolete `D:\wendang\ChatGPT\笔试项目` directory.
- Some agent shells reset their working directory after every command. Use the tool's explicit workdir, `git -C`, an absolute path, or `Set-Location -LiteralPath` in the same command. Never assume a previous `cd` persists.
- Search with `rg`/`rg --files` first. Preserve unrelated user changes.
- Do not create files outside the repository except explicitly authorized system-temporary test artifacts. Remove only exact temporary artifacts created by the current task.

## 3. Stable project architecture

- Frontend: Vue 3 + TypeScript + Vite, running natively on Windows.
- Backend: Python 3.12 + FastAPI + SQLAlchemy 2.x async + Alembic, running natively on Windows.
- Business database: local Windows MySQL 8.
- Vector database: Qdrant in an independent Docker container on the user's Ubuntu VM. Treat it as an external service; do not manage the VM/container unless the active instruction explicitly authorizes it.
- Model APIs: Qwen for generation and Alibaba Cloud Model Studio (DashScope) for Dense Embedding, called only by the backend. The Dense model frozen for v0.5.0 is `qwen3.7-text-embedding` with 1024 dimensions through the DashScope native HTTP API.
- Local document storage is beneath the configured dedicated storage root and is Git-ignored.
- MySQL is the business source of truth. Qdrant is a rebuildable retrieval index.
- The RAG core is implemented explicitly in backend modules. The frontend never calls model or vector APIs directly.

## 4. Accepted baseline and capability boundary

Determine the current accepted release from the latest annotated version tag, Git history, `项目说明.md`, and `docs/DEVELOPMENT_ROADMAP.md`; do not treat a hard-coded historical hash in an instruction file as the latest release forever.

The accepted `v0.6.0` baseline contains all accepted `v0.5.0` capabilities (health checks, authentication, sessions/messages/feedback, multi-knowledge-base administration, safe TXT/Markdown upload and parsing, deterministic Chunk persistence, real DashScope Dense Embedding, Qdrant Dense indexing, MySQL-persistent document jobs with lease/fence/retry mechanics, a production INDEX handler, and synchronized Qdrant/Chunk/file deletion) plus: Qdrant native BM25 sparse indexing, named Dense/Sparse hybrid collections, the controlled v0.5 → v0.6 rebuild with atomic activation, query-role DashScope Embedding, parallel Dense/BM25 recall, deterministic application-level RRF, exact content deduplication, and internal retrieval diagnostics.

It does not yet contain RAG generation, Evidence Guard, Qwen answer calls, SSE answers, a public Q&A interface, multi-turn context, quotas, intent recognition, follow-up suggestions, PDF, OCR, or multimodal behavior. Only represent v0.7.0 capabilities as accepted after their implementation has passed Codex acceptance and the annotated release tag exists.

## 5. Normal execution protocol

1. Read this file and the active version instruction completely.
2. Perform the instruction's read-only baseline checks before edits.
3. Maintain a short internal task list and execute directly. Do not ask for section-by-section design confirmation.
4. Stay inside the frozen version boundary. Do not add adjacent features or speculative abstractions.
5. Reuse existing patterns and dependencies before proposing new ones.
6. Implement code, tests, real local integration, self-review, fixes, and cleanup yourself.
7. Distinguish mocked tests, real local integration, and unverified claims in the final report.
8. Stop after the required report. Do not begin the next version.

Do not invoke Superpowers, Goal Mode, subagents, autonomous memory, or additional planning workflows unless the active version instruction explicitly asks for them. A concise internal checklist is allowed. These restrictions prevent duplicate planning and do not lower verification standards.

## 6. Safety and secrets

- Never print, paste, summarize, stage, or commit `.env`, credentials, passwords, JWT secrets, API keys, tokens, connection strings, private addresses, SSH data, or document contents.
- `.env.example` contains placeholders only. Real values stay in the ignored root `.env`.
- Do not read or modify `reasonix.toml` or `.reasonix/`.
- Do not change MySQL accounts, grants, service configuration, Docker, VM, or Qdrant state unless explicitly authorized by the active instruction.
- Use exact UUIDs/prefixes for test cleanup, verify ownership first, and never issue broad SQL/file deletion.
- Do not use recursive deletion, globs, repository-wide cleanup, `git reset`, or `git clean`.
- Do not expose absolute storage paths, raw database errors, internal stack traces, or untrusted document text in APIs/logs.
- When the selected model lacks multimodal input, use component tests, DOM text, logs, and command output; do not claim screenshot-based visual verification.

## 7. Git and release rules

- Baseline inspection is read-only: `git status`, `git diff`, `git log`, and tag inspection are allowed.
- Do not run `git add`, `commit`, `tag`, `push`, `reset`, `clean`, `rebase`, `amend`, or force operations unless the current user instruction explicitly authorizes that release step.
- Never move or overwrite an existing tag or rewrite accepted history.
- Before an authorized commit, stage only explicit paths, inspect the staged name list/stat/diff check, and scan for secrets and temporary artifacts.
- `.env`, virtual environments, `node_modules`, `dist`, storage, logs, local agent files, test accounts, and temporary integration artifacts must remain untracked.

## 8. Quality baseline

Unless the active version instruction narrows or expands verification, preserve these suites:

```text
Backend:
- .\.venv\Scripts\python.exe -m ruff check .
- .\.venv\Scripts\python.exe -m mypy app
- .\.venv\Scripts\python.exe -m pytest

Frontend:
- npm run lint
- npm run typecheck
- npm run test
- npm run build
```

Run commands from the correct `backend` or `frontend` directory. Do not hide failures or skips. When a fix changes code or tests, rerun affected checks and the complete regression required by the active instruction.

## 9. Blockers and reports

Ordinary coding, test failures, typing, framework usage, and debugging are the coding agent's responsibility. Ask only when the task requires a scope/contract change, a new dependency not already authorized, a secret/model decision, a destructive operation, or resolution of ambiguous parallel user changes.

Use this format:

```text
Context: completed work and the exact affected scope
Question: one concrete decision
Options: 2–3 choices and their impact
Recommendation: preferred choice and reason
Evidence: sanitized error or contract reference
```

Final reports must list changed files, implemented behavior, exact checks with pass/fail/skip counts, real integration separately, self-review fixes, cleanup/security evidence, known limitations, and complete `git status --short` output.
