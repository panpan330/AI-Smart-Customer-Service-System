# Implementation Instruction — v0.4.1

> Version: `v0.4.1`
>
> Theme: agent handoff and release-metadata consistency patch
>
> Repository: `D:\wendang\ChatGPT\ai-customer-service`
>
> Baseline: annotated tag `v0.4.0`, commit `4d9a9c8d7338f906391ce76db3bac2e41c67a04c`
>
> This is a frozen Codex specification for direct implementation by ZCode + DeepSeek.

## 0. Execution mode and baseline

This is the first bounded write trial after the coding-agent handoff. Do not use Superpowers, Goal Mode, subagents, project memory, or a separate planning workflow. Read the root `AGENTS.md` and this file completely, keep a small internal checklist, then implement directly.

Every shell operation must explicitly target the canonical repository because the ZCode shell may reset its cwd. Begin with read-only checks:

```text
git -C D:\wendang\ChatGPT\ai-customer-service status --short
git -C D:\wendang\ChatGPT\ai-customer-service rev-parse HEAD
git -C D:\wendang\ChatGPT\ai-customer-service tag --list v0.4.1
git -C D:\wendang\ChatGPT\ai-customer-service check-ignore -v reasonix.toml
```

Expected:

- HEAD is `4d9a9c8d7338f906391ce76db3bac2e41c67a04c` on `main`.
- `v0.4.1` does not exist.
- `reasonix.toml` is still precisely ignored.
- The only workspace changes are Codex additions/updates:

```text
?? AGENTS.md
 M docs/DEVELOPMENT_ROADMAP.md
?? docs/instructions/IMPLEMENTATION_v0.4.1.md
```

If another change exists, preserve it and report a blocker. Do not clean or overwrite it.

## 1. Objective

Create a patch release that:

1. Proves ZCode can safely edit, test, self-review, and report on the existing repository.
2. Aligns current release/runtime metadata at `0.4.1`.
3. Corrects the stale current-version heading and health-response example discovered during read-only onboarding.
4. Records the agent handoff truthfully without changing product behavior.

This patch has no database, API-contract, UI, Worker, storage, authentication, or RAG behavior change.

## 2. Required changes

### 2.1 Authoritative version surfaces

Set the current release to `0.4.1` in exactly the relevant current-version surfaces:

- `.env.example`: `APP_VERSION=0.4.1`.
- `backend/app/core/config.py`: default `app_version` is `0.4.1`.
- `backend/pyproject.toml`: project version is `0.4.1` (fixing the stale `0.3.0`).
- `frontend/package.json`: root package version is `0.4.1`.
- `frontend/package-lock.json`: only the two root-project version fields are `0.4.1`; do not alter dependency versions or integrity data.
- Backend tests that assert the current default/live version must expect `0.4.1`.

If the ignored root `.env` exists, update only its `APP_VERSION` value to `0.4.1` without outputting the file or any neighboring values. If it does not exist, do not create it; use a process-level `APP_VERSION=0.4.1` only for the smoke check.

Do not perform a blind global replacement. Historical labels such as “feature introduced in v0.3.0/v0.4.0”, older instruction files, generic schema-model examples, test fixture values intentionally exercising arbitrary versions, and dependency package versions must remain unchanged.

### 2.2 Documentation corrections

- `backend/README.md`: title/current release and health version become `v0.4.1`/`0.4.1`; describe this as a metadata/handoff patch with v0.4.0 behavior unchanged.
- `frontend/README.md`: title/current release becomes `v0.4.1`; describe this as the same v0.4.0 UI behavior with aligned release metadata.
- `运行指南.md`: replace the stale top “v0.1.0 development preparation” statement with an accurate v0.4.1 current-state summary. Current-version statements about model configuration become v0.4.1. Keep historical endpoint introduction labels for v0.3.0/v0.4.0.
- `docs/API文档.md`: the `/health/live` current example returns version `0.4.1`; add only a concise note that v0.4.1 changes release metadata, not API behavior. Keep historical implementation headings.
- `项目说明.md`: after implementation and verification, set the top status to “v0.4.1 implementation complete, awaiting Codex acceptance” while preserving the explicit “no real INDEX yet” boundary. Add a truthful AI-tool record: v0.4.1 is the first bounded implementation trial using ZCode with the configured DeepSeek model under a Codex-frozen instruction. Do not claim this tool is permanently better or that the patch has passed acceptance.
- `docs/DEVELOPMENT_ROADMAP.md`: preserve the Codex-created v0.4.1 scope and checklist; when implementation/reporting is complete, update the current-status paragraph to “implementation complete, awaiting Codex acceptance”, mark only the ZCode execution item complete, and leave Codex acceptance unchecked.

Do not change `backend/database/schema.sql` or historic `REASONIX_v0.*.md` files: the schema and those version records are unchanged.

## 3. Allowed files

Codex-owned inputs that must remain unchanged:

- `AGENTS.md`
- `docs/instructions/IMPLEMENTATION_v0.4.1.md`

ZCode may modify only:

- `.env.example`
- ignored local `.env`, only the `APP_VERSION` key if the file already exists
- `backend/app/core/config.py`
- `backend/pyproject.toml`
- `backend/README.md`
- current-version backend tests, only where required for `0.4.1`
- `frontend/package.json`
- `frontend/package-lock.json`, only root-project version fields
- `frontend/README.md`
- `运行指南.md`
- `docs/API文档.md`
- `项目说明.md`
- `docs/DEVELOPMENT_ROADMAP.md`

Any required change outside this list is a blocker question, not an implied authorization.

## 4. Strict non-goals

- No new dependency and no dependency upgrade/install/update.
- No business-code refactor or formatting sweep.
- No Alembic migration or `schema.sql` change.
- No MySQL write, test-user creation, file-storage write, Worker run, Qdrant write, Docker, SSH, or VM operation.
- No model API call and no model-key preparation.
- No v0.5 parsing, chunking, Embedding, Qdrant indexing, retrieval, RAG, or SSE work.
- No deletion of the empty/untracked `docs/superpowers/` directory.
- No Git staging, commit, tag, push, reset, clean, rebase, amend, or history rewrite.

## 5. Verification

### 5.1 Static consistency

Verify without global false positives:

- Runtime default, backend project metadata, frontend root metadata, `.env.example`, current README titles, current guide heading, and current health example all say `0.4.1`.
- The two root `package-lock.json` version fields match `package.json`; dependency versions are unchanged.
- Historic release descriptions and dependency versions were not rewritten.
- `git diff` contains no product behavior, schema, dependency, or unrelated formatting change.

### 5.2 Automated regression

Run the complete existing suites because this is also the ZCode execution pilot:

```text
Backend (from backend):
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy app
.\.venv\Scripts\python.exe -m pytest

Frontend (from frontend):
npm run lint
npm run typecheck
npm run test
npm run build
```

Do not install or update dependencies. Report exact pass/fail/skip counts and existing third-party warnings separately.

### 5.3 Read-only runtime smoke

- Start FastAPI with the existing local configuration, without migrations or database writes.
- Verify `GET /health/live` returns exact `200 {"status":"ok","service":"backend","version":"0.4.1"}`.
- Verify `/health/ready` preserves existing semantics: MySQL/Qdrant are reported independently; current placeholder model configuration may keep the overall response at 503.
- Stop the backend and prove no project process remains.
- No frontend server or browser check is required; the patch has no rendered UI change.

Do not output `.env`, connection details, private addresses, or dependency URLs while reporting the smoke result.

### 5.4 Repository safety

- Run `git diff --check` and inspect the complete `git status --short`.
- Scan changed/tracked content for secrets, private addresses, absolute storage paths, test accounts, logs, temporary files, and accidentally changed dependency metadata.
- Confirm `.env`, `.venv`, `node_modules`, `dist`, storage, `reasonix.toml`, `.reasonix`, and temporary artifacts remain ignored/untracked.
- Remove only exact test/build artifacts created by this run when they are not covered by existing ignore rules. Do not delete caches or directories broadly.

## 6. Self-review focus

Before reporting, explicitly check:

- Did any global replacement alter a historical version or dependency version?
- Did package-lock change anywhere beyond the root project version fields?
- Did the local `.env` change anywhere beyond `APP_VERSION`?
- Did any behavior/schema/dependency file change outside the authorized metadata locations?
- Do tests and live health agree on `0.4.1`?
- Does documentation avoid claiming v0.4.1 is accepted or v0.5 has started?

Fix issues, rerun affected checks, then run the required full regressions.

## 7. Blocker format

Ask only for a real scope/dependency/secret/destructive-operation/parallel-change blocker:

```text
Context: completed work and exact affected files
Question: one concrete decision
Options: 2–3 choices and impact
Recommendation: preferred choice and reason
Evidence: sanitized output or contract location
```

Ordinary editing, testing, path handling, command approval, and warning interpretation are not blockers.

## 8. Final report

Report once with:

1. Changed files and exact metadata/document correction in each.
2. Proof that `AGENTS.md` and this instruction were not modified.
3. A current-version matrix for backend default/project, frontend package/lock, `.env.example`, docs, and live health.
4. Proof package-lock dependencies and product behavior/schema/dependencies were unchanged.
5. Backend/frontend command results with exact counts and warnings.
6. Sanitized health smoke result and process cleanup.
7. Self-review findings/fixes.
8. Secret/temp/ignore/diff-check evidence.
9. Complete `git status --short`.
10. Explicit confirmation: no Superpowers/Goal Mode/subagents/memory; no Git write; no database/Qdrant/Docker/VM/model action; no v0.5 work.

Do not create a commit/tag or mark Codex acceptance complete. Stop and wait for Codex evidence review.
