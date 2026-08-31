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

The accepted `v1.7.0` baseline contains all accepted `v0.5.0`/`v0.6.0`/`v0.7.0`/`v0.8.0`/`v0.9.0`/`v1.0.0`/`v1.1.0`/`v1.2.0`/`v1.3.0` capabilities (health checks, authentication, sessions/messages/feedback, multi-knowledge-base administration, safe TXT/Markdown upload and parsing, deterministic Chunk persistence, real DashScope Dense Embedding, Qdrant Dense and native BM25 sparse indexing, named Dense/Sparse hybrid collections, controlled Dense-to-hybrid rebuild with atomic activation, query-role DashScope Embedding, parallel Dense/BM25 recall, deterministic application-level RRF, exact content deduplication, internal retrieval diagnostics, single-turn core RAG (`POST /sessions/{id}/answers/stream`), real Qwen Max non-thinking streaming generation, POST SSE with heartbeats and replay, idempotent accept transactions with single-active-answer sessions, an explicit Evidence Gate, the frozen `rag-system-v1` prompt, incremental citation validation, structured citation snapshots, fallback answers without model calls, and deterministic terminal states including client disconnect, session multi-turn context (`rag-system-v2` prompt with a `<conversation_history>` block used only for coreference), hybrid query rewriting (rule trigger + `QWEN_AUX_MODEL` standalone rewriting with safe fallback to the original), per-user daily configurable question quota (`daily_usage_counters` table, Asia/Shanghai boundary, atomic decrement, idempotent replay not counted, accepted-then-fallback/failure/disconnect still counted), bounded model/retrieval retry and safe degradation, and frontend remaining-quota display) plus: text-extractable PDF ingestion (`.pdf` upload validated by its `%PDF-` magic header, pypdf text extraction, reused chunk/Embedding/Qdrant hybrid indexing chain, and safe `PARSE` failures `PDF_NO_TEXT` for scanned/no-text-layer PDFs and `PDF_PARSE_FAILED` for encrypted/corrupt/unreadable PDFs without leaking underlying exceptions or OCR), built-in sample knowledge documents (`backend/seed/`), and an idempotent `python -m app.cli.init --admin-user-id <uuid>` seed initializer (content-hash based: READY skip, PROCESSING reuse and wait, FAILED reuse the retry flow; repeat runs add no knowledge base/document/job/vector and only process the seed documents) — plus the v1.0.0 stable-core hardening: `retrieval_results` score columns `DECIMAL(12,8)` → `DOUBLE`, frontend `status` case-mismatch fix, stream-state lifecycle fixes, history-message citation rendering, and streaming-caret visibility — plus the v1.1.0 intent/suggestion capability: one pre-pass `QWEN_AUX_MODEL` call yielding both intent and a standalone rewrite, `message_suggestions` persistence, `status:classifying`/`intent`/`warning` SSE events, and clickable follow-up suggestion chips — plus the v1.2.0 automatic knowledge-base routing: `KNOWLEDGE_BASE_SELECTION_REQUIRED` is gone; when several ACTIVE/READY knowledge bases exist the backend routes to the 1–2 most relevant ones (routing-keyword exclusive win first → cross-domain keyword hits up to 2 → lexical/Dense/confidence gap), a single joint-filtered Dense+BM25 retrieval with global RRF/dedup/Top-K/Evidence Gate across the selected bases, one allowed restricted extension to the second candidate when the primary has no evidence (then fixed fallback if still none), `answer_runs.routed_knowledge_base_ids` rewritten with the final selection, and a `route` SSE event (strategy + KB names) kept consistent on replay/history and surfaced by the frontend — plus the v1.3.0 admin console: five masked admin endpoints (`GET /api/v1/admin/sessions`, `GET /api/v1/admin/feedback`, `GET /api/v1/admin/metrics/overview`, `GET /api/v1/admin/metrics/questions/daily`, plus a masked session detail + full messages branch), ACTIVE ADMIN-only access (non-admin and inactive users get 403 before any data query, no differential probing), user-identifier masking (email/phone), metrics aggregating existing `answer_runs`/`message_feedback` fact tables with no new stats table, Asia/Shanghai (fixed UTC+8) day windows (default 30, max 366, zero-filled gaps), explicit calc rules for counts/fallback_rate/average first-token latency, stable paginated/filtered lists with eager joins (no N+1), audit logging, and 4 new frontend admin pages — plus the v1.4.0 Evidence Guard Pipeline: a deterministic pure layer (`evidence_guard.py`) that turns selected candidates into traceable Evidence Cards, groups by document/heading/topic with neighbour-overlap deduplication and multi-sub-question coverage checks, classifies P0 (system/answer rules, caller-supplied) / P1 (prohibition/obligation/condition/exception/amount/time/limit key rules) / P2 (direct facts) / P3 (background) / P4 (conversation history), applies a dynamic character budget with fixed trimming order P4 → P3 → repeated P2 (never deleting P1; `P1OverBudget` triggers safe fallback), detects cross-document rule conflicts into a `ConflictSet` presented with their applicable conditions, and emits an `AnswerPlan` of must-cover points + Source IDs only (no model chain); the `guard` SSE event exposes minimal observability (triggered/key-rule-count/conflict-count/budget-trimmed-count/budget-fit/corrections, no Answer Plan), high-risk answers run a deterministic citation verifier (`verify_answer`) with one directed correction for missed P1/conflict coverage, then safe-terminate (keeping the answer UNCOMPLETED when output was already streamed) instead of appending a full fallback, and the `rag-system-v3` prompt carries the Answer Plan + rule conflicts with P0-P4 priority; the strict-RAG boundary is unchanged; plus the v1.5.0 scanned-PDF OCR: native-text pages use the pypdf fast path (never touching OCR), while pages lacking a native text layer (pure-scan / mixed PDFs) are OCR'd in the async INDEX worker with RapidOCR (`rapidocr` + onnxruntime/CPU, offline bundled models, lazily-built reusable instance) under a bounded pool (page count / image size / timeout / concurrency limits), merged in original page order; 1-based `page_start`/`page_end` flow from parsing through `ChunkSpec`/`ParsedChunk` into the Qdrant payload and `document_chunks` columns so citations resolve to the original PDF page; OCR results are cached (key = content_hash + page + engine + version + language + config signature, git-ignored) and precisely cleaned on document delete; and OCR failures map to a stable `failure_stage=OCR` (`OCR_UNAVAILABLE/OCR_TIMEOUT/OCR_SERVICE_FAILED/OCR_PAGE_CORRUPT/OCR_PAGE_LIMIT/OCR_IMAGE_LIMIT/OCR_LOW_QUALITY`, with `OCR_TIMEOUT`/`OCR_SERVICE_FAILED` retryable) without leaking any underlying command/path/service address — while `PDF_NO_TEXT` stays `PARSE` when OCR is disabled. — plus the v1.6.0 evaluation & delivery: an offline production-logic contract evaluation (`backend/tests/evaluation/run_offline_eval.py`) that drives the frozen `retrieval_v060.json` fixture + surrogate branch scores through the REAL `HybridRetriever`/`router.decide`/`select_evidence`/`build_guard_plan`/`verify_answer`/`SentenceBuffer` (metrics computed from real production outputs — distinguishing "still buffered" from "citation-rejected" via a full `feed()`+`finish()`, and summing the RRF expected value only over ranks that actually exist), a contract test (`tests/evaluation/test_contract_eval.py`) locking those results, and the delivery docs (`docs/RAG评估报告.md`/roadmap/AGENTS/run guide/project notes) — plus the v1.7.0 frontend visual & experience redesign (accepted, frontend-only): a CSS-variable design-token system with lightweight base components and Phosphor icons; a split-screen auth experience with a mobile brand header; a dependency-list system status page; a unified admin console shell (desktop sidebar with active accent state + mobile menu with aria-expanded drawer + keyboard-reachable table rows); a redesigned workspace (stable session sidebar, focused assistant content flow with compact user bubbles, pinned composer, streaming/error/empty/skeleton states, mobile drawer); safe assistant Markdown rendering via a singleton markdown-it (`html:false`, dangerous-protocol link rejection, pseudo-list normalization) with images degraded to plain alt text so model/document content never triggers external image requests; citation PDF page numbers; terminal-state sidebar session summary correction; accessible focus states and `prefers-reduced-motion` support. API routes, store/api contracts, database schema, and backend business behavior are unchanged (backend only synced version fields).

It contains the accepted v1.7.0 baseline (v1.5.0 scanned-PDF OCR + v1.6.0 evaluation & delivery + v1.7.0 frontend visual & experience redesign) described above. It does not yet contain multimodal behavior. v1.8.0+ capability versions have NOT been started; only represent future items as accepted after their implementation has passed Codex acceptance and the annotated release tag exists.

**v1.2.0 release (accepted):** this release adds automatic knowledge-base routing over the v1.1.0 intent/suggestion behavior. `KNOWLEDGE_BASE_SELECTION_REQUIRED` is removed: when several ACTIVE knowledge bases with READY documents exist, the backend routes to the 1–2 most relevant ones at retrieval time. Routing priority: an exclusive `routing_keywords` hit → that single KB; ≥2 distinct KBs each hitting their own keyword (cross-domain) → up to two; otherwise the lexical (name/description) + per-KB Dense probe + confidence gap decides 1–2. The query Dense vector is generated once and reused for both routing and retrieval. Selected KBs are searched with a single joint `knowledge_base_id IN (...)` filter (one Dense + BM25 pass), then globally RRF-fused / exact-deduped / Fused Top-K truncated and run through the Evidence Gate with `source_no` assigned continuously across KBs (single-KB path keeps `MatchValue` for backward compatibility). If the primary KB yields no evidence, one restricted extension to the second candidate occurs (then fixed fallback if still none). The final selection is written back to `answer_runs.routed_knowledge_base_ids` and surfaced via a `route` SSE event (`{strategy, knowledge_bases:[{id,name}]}`), consistent on replay/history; the frontend shows which KBs were used, without adding a manual selection flow. **Strict-RAG boundary unchanged** (no evidence → fixed fallback; intent detection never alters retrieval/evidence/fallback). Out of scope remains: the full Evidence Guard, OCR, multimodal.

**v1.3.0 release (accepted):** this release adds an admin console over the existing fact tables (no new stats table). The four documented admin endpoints now exist — `GET /api/v1/admin/sessions`, `GET /api/v1/admin/feedback`, `GET /api/v1/admin/metrics/overview`, `GET /api/v1/admin/metrics/questions/daily` — plus a masked admin session detail branch and a full-message history branch. Access is ACTIVE ADMIN-only: `get_current_admin` enforces `role == ADMIN` and `status == ACTIVE`, and because the dependency resolves before any data query an ordinary (or inactive) user receives `403 FORBIDDEN` even for non-existent UUIDs — no differential probing. User identifiers are masked (email `a***@domain`, phone `138****34`); passwords/tokens/prompts/connection strings are never part of any admin schema. Metrics aggregate `answer_runs` / `message_feedback` with an Asia/Shanghai (fixed UTC+8) day window (default 30, max 366, zero-filled gaps): `accepted_questions`/`completed_answers`/`fallback_answers`/`failed_answers` from answer-run statuses, `fallback_rate = fallback / accepted`, `positive/negative_feedback` from rating counts, `average_first_token_latency_ms` from non-null first-token latency on completed runs, and a per-day `{accepted, completed, fallback, failed}` series. Lists use stable pagination (`page`/`page_size` + PaginationMeta) and eager joins (no per-row N+1), support date / intent / has_dislike / rating filters, and admin actions are written to an audit log (no new audit table). Four frontend admin pages (metrics overview + daily chart, sessions list + detail with full messages, feedback list) are reachable from an admin-only sidebar entry. **Strict-RAG boundary unchanged**; quota, routing, SSE, citations and suggestions behavior are untouched. Out of scope remains: the full Evidence Guard, OCR, multimodal.

**v1.4.0 release (accepted):** this release adds the Evidence Guard Pipeline as a deterministic layer (`app/ai/rag/evidence_guard.py`) over the v0.7 Evidence Gate. Selected candidates become traceable Evidence Cards (grouped by document/heading/topic with neighbour-overlap deduplication and multi-sub-question anchor-coverage checks), and get a P0–P4 priority: P1 key rules (prohibition/obligation/condition/exception/amount/time/limit signals), P2 direct facts, P3 background, P4 conversation history (P0 = frozen answer/system safety rules, always recorded by the caller). A dynamic character budget trims in the fixed order P4 → P3 → repeated P2 and never deletes P1 — if P1 cannot fit, the run safely falls back (no unverified answer). Cross-document rule conflicts are grouped into a `ConflictSet` and surfaced so the model presents them together with their applicable conditions rather than arbitrarily picking one. An `AnswerPlan` of must-cover points + Source IDs (no reasoning/chain) is injected into the prompt along with the conflict set and P0-P4 priority. Streaming remains genuinely streaming (the deterministic `verify_answer` runs high-risk checks on completion; unverified content is never sent — instead a safe fallback/terminate happens), and a new `guard` SSE event carries minimal observability (triggered/key-rule-count/conflict-count/budget-trimmed-count/budget-fit/corrections, no Answer Plan); full prompts/answers/evidence bodies are never logged or persisted. Strict-RAG, routing, intent, suggestions, quota, idempotency and API behavior are unchanged. Out of scope remains: OCR, multimodal.

## 5. Normal execution protocol

1. Read this file and the active version instruction completely.
2. Perform the instruction's read-only baseline checks before edits.
3. Read only the files routed by the active instruction first. Expand the read set only when a concrete dependency, failure, or contract reference requires it; do not repeatedly rescan the whole repository.
4. Classify the version risk as A (metadata/docs), B (isolated behavior), or C (migration, concurrency, security, streaming, external AI, or cross-store consistency). Use the verification depth required by the active instruction for that class.
5. Maintain a short internal task list and execute directly. Do not ask for section-by-section design confirmation and do not create a second implementation plan beside the frozen instruction.
6. Stay inside the frozen version boundary. Do not add adjacent features, speculative abstractions, unrelated refactors, or formatting sweeps.
7. Reuse existing patterns and dependencies before proposing new ones. Search before creating parallel helpers, models, clients, or error types.
8. During development run focused tests for the changed slice. Run related subsystem regression after the slice is stable, then one complete required regression near the end. After a late fix, rerun the affected checks and only the complete suite required by the active instruction.
9. Combine real integration scenarios into the smallest safe fixture and lifecycle. Do not repeat paid model calls merely to reproduce evidence already proven by deterministic tests.
10. Implement code, tests, required real integration, self-review, fixes, and cleanup yourself.
11. Distinguish mocked tests, real local integration, and unverified claims in the final report. Report command summaries and exact counts once; do not paste long successful logs or duplicate unchanged reports.
12. Stop after the required report. Do not begin the next version.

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
