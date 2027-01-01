# Progress Log

## 2026-12-30 — Documentation-only first pass

- Confirmed local checkout is the Python/LangGraph/Groq/OpenTUI project and worktree was clean at start.
- Inspected graph nodes/edges, `AgentState`, runtime loop/tool executor, registry, permissions/approval, LLM wrapper, context/compaction, checkpoint/session service, JSONL protocol/backend and test inventory.
- Wrote audit, target architecture, implementation plan, task board, decisions and task specifications.
- Production source, tests, dependency manifests and lockfiles remain unchanged.
- No test suite was run; this pass was limited to architecture inspection and documentation.
- Awaiting explicit authorization before TASK-002 or any dependency installation/production implementation.

## 2026-12-31 — TASK-002 compatibility validation and baseline

- Authorization: TASK-002 only. Verified TASK-001 is `DONE`; worktree clean at start on `main`/`0aabe77`; runtime Python `3.14.6`, `uv 0.13.7`, lock has 57 packages.
- Researched PyPI metadata and wheel contents without installing:
  - `langchain 1.7.1` (`>=3.11,<4`; Python 3.14 classifier; needs `langchain-core>=1.9.4,<2`, `langgraph>=1.3.2,<1.4`).
  - `langchain-groq 1.2.1` (`>=3.11,<4`; Python 3.14 classifier; needs `groq>=0.30.0`, `langchain-core>=1.8.2,<2`).
  - Locked `langchain-core 1.9.4`, `langgraph 1.3.3`, `langgraph-checkpoint 4.3.2`, `groq 1.7.0` all satisfy requirements without upgrades.
- Chose `langchain~=1.7.1` and `langchain-groq~=1.2.1` (decision D-008). Temporary manifest+lock dry run (`uv lock --dry-run`) reported only `Add langchain v1.7.1` and `Add langchain-groq v1.2.1`, resolved 59 packages, no other changes. Repo `pyproject.toml`/`uv.lock` intentionally untouched.
- Documented verified API surface (D-009): `langchain.agents.create_agent` signature/middleware/checkpointer support, `langchain_groq.ChatGroq` fields and tool/structured-output methods, `langchain_core.tools` and fake chat models.
- Verified existing `SQLiteCheckpointSaver` works with `create_agent` via non-invasive wheel-on-PYTHONPATH smoke test: `thread_id` resume 2 -> 4 messages, 6 checkpoints, thread listed; updates D-004 to verified.
- Baseline command outcomes:
  - `uv lock --check`: 57 packages, exit 0.
  - Focused 16-module suite (agent loop, LLM/tools/retries/output, runtime, persistent sessions, session service, permissions, registry, context*, backend*, integration fake LLM): `288 tests`, `OK`, 15.686s.
  - Regression 44 modules excluding `test_packaging`: `721 tests`, `FAILED (failures=2, skipped=7)`, 89.660s. Pre-existing failures: `test_opentui_packaging...test_packaged_frontend_snapshot_matches_source_ui` (`scripts/ensure-bun.ps1` drift between `ui/` and packaged tree) and `test_target_file_extraction...test_resolves_filename_mentioned_without_full_path` (expects removed `dummy-project`). Both unrelated to TASK-002.
  - Full 45-module run hung in `test_packaging.InstalledToolTests.test_installed_version_help_and_startup_from_any_directory` (launches real OpenTUI/Bun/backend children; observed failure then hang >900s); terminated and orphan processes stopped. Packaging module minus that one test: `7 tests`, `OK`, 51.435s.
- Non-invasive smoke tests of `create_agent` + fake model and `ChatGroq` construction succeeded under Python 3.14.6 with existing locked deps.
- Files modified: only `docs/agent-migration/` docs (`TASK-002.md`, `TASK_BOARD.md`, `CURRENT_TASK.md`, `PROGRESS_LOG.md`, `DECISIONS.md`). No code, test, dependency manifest or lockfile changes.
- TASK-002 is `DONE`. Next: TASK-003 awaits explicit authorization. Known limitations: installed UI-launch startup test unverified/hanging in this environment; two pre-existing test failures recorded; dependency addition itself deferred to TASK-003.

## 2026-12-31 — TASK-003 central LangChain model and agent factory

- Authorization: TASK-003 only. Confirmed TASK-002 is `DONE`; legacy `LLMClient`/graph/runtime remain callable; no runtime cutover and no real HashCode tools exposed.
- Added `langchain~=1.7.1` and `langchain-groq~=1.2.1` to `pyproject.toml`; ran `uv lock` and `uv sync --frozen`. Lock resolved 59 packages with only `langchain v1.7.1` and `langchain-groq v1.2.1` added to `uv.lock` (31 insertions, no upgrades); `uv lock --check` exits 0.
- Implemented new provider-neutral construction modules:
  - `model_config.py`: typed/validated `ModelSettings` + `AgentConfig`, safe summaries excluding `api_key`, environment defaults preserving `GROQ_MODEL`/`GROQ_API_KEY`/retry settings; `config.py` adds `LLM_PROVIDER` (env `CODING_AGENT_LLM_PROVIDER`, default `groq`).
  - `model_providers.py`: provider registry plus `GroqModelProvider` using `ChatGroq` (`max_retries=0`, `reasoning_format="hidden"` when hiding reasoning) and deterministic injected-model path bypassing credentials.
  - `agent_prompt.py`: shared base/mode/untrusted-instructions prompt, also imported by legacy `runtime/agent_loop.py` without behavior change.
  - `agent_factory.py`: central `AgentFactory`, `build_agent()` using supported `langchain.agents.create_agent(...)`, `RetryObservabilityMiddleware` sync/async retry with metadata-only `llm_retry`/`llm_retry_exhausted`, `run_agent()` streaming/non-streaming with bounded visible chunks, reasoning suppression, agent lifecycle statuses, redacted provider-neutral errors, structured `complete`/`llm_error`/`invalid_response` results, and checkpointer/thread config forwarding.
  - No real tools passed by default; TASK-004 will supply registry-backed adapters.
- Added `tests/test_agent_factory.py` (21 tests): fake direct answer, fake tool-call loop, prompt/middleware/`create_agent` wiring, non-streaming invoke, retry success/exhaustion, permanent/malformed errors, redaction/no-content logging, bounded streaming and private-reasoning suppression, presenter lifecycle, invalid responses, config validation, Groq adapter mapping, provider registry, and injected fake model.
- Verification outcomes:
  - `tests.test_agent_factory`: `Ran 21 tests` — OK (0.378s).
  - Focused suite (`test_architecture`, `test_llm_retries`, `test_llm_output`, `test_llm_tools`, `test_agent_loop`, `test_runtime`, `test_agent_factory`): `Ran 122 tests` — OK (10.417s).
  - Regression excluding `test_packaging` (45 modules): `Ran 742 tests in 85.726s` — FAILED (failures=2, skipped=7), with only the same two pre-existing failures from TASK-002 (`test_packaged_frontend_snapshot_matches_source_ui`, `test_resolves_filename_mentioned_without_full_path`); no new failures.
  - Packaging subset excluding known-hanging installed UI startup test: `Ran 7 tests` — OK (37.291s); startup test remains unverified per TASK-002 baseline.
  - Import/version check: `langchain 1.7.1`, `langchain_groq 1.2.1`; no live Groq call made.
- Updated `tasks/TASK-003.md`, `TASK_BOARD.md`, `CURRENT_TASK.md`, `DECISIONS.md` (D-008 applied, D-009 implemented, D-010 added) and this log.
- TASK-003 is `DONE`; TASK-004 awaits explicit authorization. Known limitation: retry middleware restarts a model call after a transient stream failure, so already-forwarded partial chunks are not retracted.

## 2026-12-31 — TASK-004 registry-backed LangChain tool adapters

- Authorization: TASK-004 only. Confirmed TASK-003 is `DONE`; legacy loop/graph/bridge/frontend remain callable; no runtime cutover and no TASK-005 work.
- Added `ToolExecutionService` and bounded envelope serialization in `runtime/tool_executor.py`; execution still delegates to the existing `execute_tool_call`/`execute_tool_calls` path (including validation, mode/permission checks, approvals, evidence/journaling, timeout and truncation). Added structured cancellation/error envelopes and preserved legacy patch behavior.
- Added `tool_adapters.py`: registry-schema/metadata `StructuredTool` adapters, mode-filtered offering, and `ToolExecutionMiddleware` that batches pending model tool calls in exact model order with correlation IDs, duplicate-call support, per-turn call limits and bounded `ToolMessage` envelopes. Safe-read concurrency and mutation barriers remain owned by `execute_tool_calls`; malformed input is passed to the executor rather than validated by Pydantic.
- Integrated optional `execution_service` into `AgentFactory.build_agent`/`run` and module `build_agent`: configured-mode registry tools and ordered middleware are installed only when a service is supplied; TASK-003 no-tool default remains unchanged.
- Added `tests/test_tool_adapters.py` (20 tests): schema/metadata mapping, mode offering, single/multiple/duplicate calls and IDs, direct adapter delegation, invalid schema/malformed input, unknown/unoffered tools, permissions/approval rejection/allow, boundaries, timeout, cancellation/interrupt, tool failure, truncation, call limits, async invocation, safe-read concurrency/mutation ordering and legacy executor compatibility.
- Verification outcomes:
  - `tests.test_tool_adapters`: `Ran 20 tests` — OK (three repeated runs; concurrency test stable).
  - Focused suite (`test_tool_adapters`, `test_agent_factory`, `test_architecture`, `test_runtime`): `Ran 103 tests in 9.212s` — OK.
  - Regression excluding `test_packaging` (46 modules): `Ran 762 tests in 87.961s` — FAILED (failures=2, skipped=7), only the same two pre-existing failures from TASK-002/TASK-003; no new failures.
  - Packaging subset excluding known-hanging installed UI startup test: `Ran 7 tests in 37.413s` — OK; startup test remains unverified per baseline.
- Updated `tasks/TASK-004.md`, `TASK_BOARD.md`, `CURRENT_TASK.md`, `DECISIONS.md` (D-011) and this log.
- TASK-004 is `DONE`; TASK-005 awaits explicit authorization. Handoff note: legacy loop repetition/prepare_call guard is not yet ported into the LangChain middleware path.

## 2026-12-31 — TASK-005 durable tool lifecycle and safe recovery

- Authorization: TASK-005 only. Confirmed TASK-004 is `DONE`; legacy loop/graph/bridge/frontend remain callable; no runtime cutover and no TASK-006 work.
- Added `runtime/tool_lifecycle.py`: `ToolLifecycleLedger` (SQLite) with enforced state machine (requested→authorized→awaiting_approval→running→completed/failed/cancelled/rejected/interrupted). Write-ahead "requested" row required before side-effect dispatch; completed side effects never replayed (durable outcome returned with `replayed=True`); interrupted calls marked `interrupted` and demand reconciliation; approvals are session-scoped (cannot cross-resolve). Crash recovery (`recover_session`) resolves crash-ambiguous states idempotently. `lifecycle_recovery_plan` exposes retryable/pending/reconciliation counts for UI.
- Extended `ToolExecutionService` in `runtime/tool_executor.py` to optionally wrap `execute`/`execute_many` with ledger tracking: duplicate delivery returns prior durable outcome; failed/cancelled attempts open fresh attempt numbers; legacy path without ledger is unchanged.
- Exported new module from `runtime/__init__.py` for future integration.
- Added `tests/test_tool_lifecycle.py` (23 tests): state transitions, crash recovery at each boundary, session-scoped approval isolation, completed-side-effect non-replay, reconciliation demand, storage failure blocking (side effects blocked, read-only proceed), cross-session isolation, duplicate delivery idempotence, batch ordering preservation, database failure handling, legacy path non-interference.
- Verification outcomes:
  - `tests.test_tool_lifecycle`: `Ran 23 tests in 1.761s` — OK.
  - Focused suite (`test_tool_lifecycle`, `test_tool_adapters`, `test_agent_factory`, `test_architecture`, `test_runtime`): `Ran 126 tests in 11.254s` — OK.
  - Regression excluding `test_packaging` (47 modules): `Ran 785 tests in 90.895s` — `FAILED (failures=2, skipped=7)`, only the same two pre-existing baseline failures from TASK-002 (`test_packaged_frontend_snapshot_matches_source_ui`, `test_resolves_filename_mentioned_without_full_path`). No new failures.
  - Packaging subset excluding known-hanging installed UI startup test: `Ran 7 tests in 28.710s` — OK; startup test remains unverified per baseline.
  - Architecture guards pass: runtime still has no graph/langgraph imports; `execute_tool_calls` called only from `agent_loop.py`; `create_agent` remains the single graph entry point.
- Updated `tasks/TASK-005.md`, `TASK_BOARD.md`, `CURRENT_TASK.md`, `DECISIONS.md` (D-012) and this log.
- TASK-005 is `DONE`; TASK-006 awaits explicit authorization.

## 2026-12-31 — TASK-006 context middleware and compaction

- Authorization: TASK-006 only. Confirmed TASK-003 dependency is `DONE`; preserved the existing untracked partial middleware work and completed it under `src/coding_agent/context/middleware.py` to keep the legacy `runtime/` package free of LangGraph imports.
- Integrated default `ContextCompactionMiddleware` into `AgentFactory`; caller-supplied instance can override defaults. It runs before every model request and charges the character-estimated message context, system prompt, tool names/descriptions/JSON schemas, and a configurable response reserve (default 1,024 tokens) against the configured hard budget.
- Reused `compact_messages` and `enforce_context_budget` for grouped turn summaries, valid structured tool-result truncation, explicit markers, private-reasoning removal, and hard deterministic budget enforcement. LangGraph message state is replaced using `RemoveMessage(REMOVE_ALL_MESSAGES)` plus reconstructed messages, avoiding stale checkpoint messages being re-added by the reducer.
- Preserves message IDs, tool-call IDs/arguments, tool result IDs/names/status, original request and summary, task/error/verification/change/permission/approval facts, and evidence references. Checkpointed compacted message history reconstructs on restart without a parallel store.
- Added `tests/test_context_middleware.py`; updated factory and architecture tests. Metadata-only context telemetry has no request/result content.
- Verification:
  - Initial focused 55-test run: failed 3 tests while default factory middleware and architecture expectations were still being integrated; those expected integration issues were fixed.
  - Final command: `.venv\Scripts\python.exe -m unittest tests.test_context_middleware tests.test_context_budget tests.test_context tests.test_context_engineering tests.test_agent_factory tests.test_tool_adapters tests.test_architecture`
  - Result: `Ran 96 tests in 7.287s` — `OK` (exit 0).
- Known limitation: budget counts use the existing deterministic approximate character estimator, not provider-specific tokenization. The response reserve is configurable. No full suite was run; TASK-002’s unrelated two baseline failures and installed UI startup hang remain recorded.
- Updated `tasks/TASK-006.md`, `TASK_BOARD.md`, `CURRENT_TASK.md`, `DECISIONS.md` (D-013), and this log. TASK-006 is `DONE`; TASK-007 (thread-scoped short-term memory and session isolation, depends on TASK-006) awaits explicit authorization. Stop here.

## 2026-12-31 — TASK-007 thread-scoped short-term memory and session isolation

- Authorization: TASK-007 only. Confirmed TASK-006 is `DONE`; inspected the current session service, `SQLiteCheckpointSaver`, CLI/backend invocation config, task/session field ownership, and factory API. Existing session storage already keys checkpoint and pending-write rows by `thread_id`, so no parallel transcript/checkpoint store was introduced.
- Updated LangChain `run_agent`: choose explicit `thread_id`, then `run_config.configurable.thread_id`, otherwise generate UUID; validate it; always pass it in the LangGraph config; include it in `AgentRunResult.thread_id`; and scope event ContextVar attribution to that ID with guaranteed restoration afterward.
- Added `project_directory` to `SESSION_SCOPED_FIELDS`; task resets and fresh-task reconstruction now retain the working root within a thread. Model settings remain caller-owned in `AgentConfig`; API credentials are not checkpoint state. Added `tests/test_agent_sessions.py`: UUID/default and configured ID behavior; real SQLite create/resume after reopening the saver; session A/B history isolation and selective deletion; four simultaneous independent threads. Existing task state reset/carry and backend/CLI session flows remain covered by their suites.
- Verification command: `.venv\Scripts\python.exe -m unittest tests.test_agent_sessions tests.test_agent_factory tests.test_session_service tests.test_persistent_sessions tests.test_task_state_reset tests.test_backend_session_protocol tests.test_backend_bridge`
- Result: first run `Ran 118 tests in 6.824s` — `OK`; final rerun `Ran 118 tests in 6.712s` — `OK` (exit 0).
- Limitation: standalone LangChain calls remain non-persistent unless a checkpointer is explicitly supplied; callers resume by reusing `AgentRunResult.thread_id` with the existing SQLite saver. LangChain cutover inside the OpenTUI backend remains TASK-010/011. No full suite run.
- Updated `tasks/TASK-007.md`, `TASK_BOARD.md`, `CURRENT_TASK.md`, `DECISIONS.md` (D-014), and this log. TASK-007 is `DONE`; TASK-008 (session metadata and restart/crash recovery) depends on TASK-005 and TASK-007 and awaits explicit authorization. Stop here.

## 2027-01-01 — TASK-008 session metadata and restart/crash recovery

- Authorization: TASK-008 only. Confirmed TASK-005 and TASK-007 are `DONE`; explicit user authorization received ("Ok, now start working on task 8"). Legacy graph/CLI/backend/presentation remain callable; no runtime cutover and no TASK-009 work.
- Added `session_metadata.py`: versioned SQLite metadata store colocated in the existing checkpoint database. Schema version 1 via `session_store_schema`; `session_metadata` table with title, cwd, model, provider, agent_mode, permission_mode, model_settings_json (secret-filtered), timestamps, message_count. Migration `_migrate_0_to_1` upgrades pre-versioned metadata tables without losing checkpoint rows. `ensure_session_schema` rejects newer/unknown schema versions before any mutation; corrupt/locked databases fail fast with bounded timeouts (honors `CODING_AGENT_SQLITE_TIMEOUT` / 30s default).
- Extended `session_service.py`: metadata CRUD (`create_session_metadata`, `get_session_metadata`, `update_session_metadata`, `rename_session`, `delete_session_metadata`, `record_session_activity`); `restore_session_working_directory` changes cwd only when directory exists; `resolve_session_settings` merges persisted metadata with caller defaults (model/provider/agent_mode/permission_mode/model_settings); `SessionRecovery` + `build_session_recovery` combines checkpoint snapshot, tool lifecycle ledger state, and checkpoint-level safety (`apply_changes`/`request_approval` nodes). Recovery gating: `needs_reconciliation` (checkpoint apply_changes or ledger running side effects) and `pending_approvals` (checkpoint request_approval or ledger awaiting_approval) block auto-resume; `requested`/`authorized` ledger states become safely retryable.
- Extended `graph/checkpoint_sqlite.py`: initializes metadata schema before checkpoint tables; adds `get_session_metadata`, `list_session_metadata`, `update_session_metadata`, `delete_session_metadata`, transactional `delete_session` (removes checkpoints + writes + metadata in one transaction), `has_session`, `list_session_ids` (includes metadata-only sessions).
- CLI (`cli.py`): `prepare_session` receives defaults, restores settings/display metadata/active model; renders header after restore using restored cwd/mode; records completed-turn metadata (skips increment on early exit); recovery-gates resume via `build_session_recovery` — returns exit code 1 with error when blocked by reconciliation/approval.
- Backend (`backend/runtime.py`): passes defaults to `prepare_session`, restores settings/display metadata/active model, emits `hello` with restored cwd/model/provider/mode; passes `permission_mode` through worker/loop/initial state; records `record_session_activity` + mode metadata after completed turns; emits optional session list metadata via `_session_list_entry`; recovery-gates `_resume_interrupted` — returns `False` and emits error when `needs_user_action`, otherwise resumes.
- `llm.py`: `_active_model` module override via `set_active_model`/`get_active_model`; `LLMClient.__init__` resolves explicit model, then `_active_model`, then `GROQ_MODEL` — preserves explicit-model callers and non-session defaults.
- `ui/prompts.py`: `_runtime_model`/`_runtime_provider`/`_runtime_permission` via `set_session_display_metadata`/`reset_session_display_metadata`; `_metadata_line` uses restored values or falls back to `GROQ_MODEL`/`groq`/`PERMISSION_MODE`.
- `runtime/tool_lifecycle.py`: configurable `timeout` (uses `session_metadata.sqlite_timeout()`); public `default_ledger_path()` added.
- Protocol v1 backward-compatible: `SessionInfo` optional fields (`cwd`, `title`, `updatedAt`, `messageCount`) in both `protocol.py` and both TypeScript trees; backend list emits fields only when present; `SessionManager.tsx` already renders `title` — no UI edit needed.
- Added `tests/test_session_metadata_recovery.py` (28 tests): metadata CRUD/rename/activity/model-settings/secrets, schema migration/rejection, corrupt/locked DB, transactional deletion + metadata-only deletion + multi-session isolation, restart restore (cwd/model/provider/modes/title/model_settings/secrets), interrupted stream auto-resume, ledger/checkpoint tool/approval gating (CLI/backend), protocol v1 compatibility + optional list metadata.
- Verification:
  - `tests.test_session_metadata_recovery`: 28 tests OK.
  - Full regression: `.venv\Scripts\python.exe -m unittest tests.test_session_service tests.test_persistent_sessions tests.test_backend_session_protocol tests.test_tool_lifecycle tests.test_architecture tests.test_cli_loop tests.test_presentation tests.test_observability tests.test_session_metadata_recovery` — Ran 158 tests in 13.962s — OK (skipped=1).
  - Pre-existing baseline failures unchanged: `test_packaged_frontend_snapshot_matches_source_ui` (ensure-bun.ps1 drift), `test_resolves_filename_mentioned_without_full_path` (expects removed dummy-project), installed UI startup hang (`test_packaging.InstalledToolTests.test_installed_version_help_and_startup_from_any_directory`). Not fixed/masked.
- Updated `tasks/TASK-008.md`, `TASK_BOARD.md`, `CURRENT_TASK.md`, `DECISIONS.md` (D-015), and this log. TASK-008 is `DONE`; TASK-009 awaits explicit authorization.
