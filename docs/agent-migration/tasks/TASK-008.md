# TASK-008 — Session metadata and restart recovery

**Status:** DONE

## Objective

Complete session operations/metadata and safe recovery across process restart while preserving protocol compatibility.

## Dependencies

TASK-005 and TASK-007.

## Scope

Session title/working directory/config metadata and crash-safe transition behavior.

## Relevant files

`session_metadata.py`, `session_service.py`, `graph/checkpoint_sqlite.py`, `backend/runtime.py`, `cli.py`, `llm.py`, `ui/prompts.py`, `runtime/tool_lifecycle.py`, `backend/protocol.py`, `ui/src/protocol.ts`, `src/coding_agent/opentui_ui/src/protocol.ts`, `tests/test_session_metadata_recovery.py`.

## Implementation steps

1. Specify schema and migration/version behavior. ✓
2. Implement create/list/rename/switch/delete metadata operations if required by current UX contract. ✓
3. Restore session-specific working directory and model settings. ✓
4. Handle corrupt/locked DB and incomplete LLM/tool/approval states explicitly. ✓

## Acceptance criteria

- Metadata and checkpoints stay associated with one UUID thread. ✓
- Deletion removes the intended session's records only. ✓
- Incomplete side effects are not replayed without reconciliation. ✓
- UI protocol remains versioned and backward-compatible or is explicitly versioned. ✓

## Required tests

Restart, interrupted stream/tool/approval, corrupt and locked DB, session deletion and multi-session isolation.

## Actual results

- **Schema & migration**: `session_store_schema` version 1; `session_metadata` table with title, cwd, model, provider, agent_mode, permission_mode, model_settings_json (secret-filtered recursively — `api_key`, `apikey`, `secret`, `password`, and `token` except budget fields like `max_tokens`), timestamps, message_count. `_migrate_0_to_1` upgrades pre-versioned metadata tables without losing checkpoint rows. `ensure_session_schema` rejects newer/unknown schema versions before any mutation; corrupt/locked DB fails fast with bounded timeouts via `CODING_AGENT_SQLITE_TIMEOUT` (default 30s).
- **Metadata operations**: `create_session_metadata`, `get_session_metadata`, `update_session_metadata`, `rename_session`, `delete_session_metadata`, `record_session_activity` (touch `updated_at` + optional `message_count` increment), `list_sessions` (ordered by `updated_at` desc + checkpoint thread IDs).
- **Session deletion**: transactional `delete_session` removes checkpoints + writes + metadata in one transaction; `delete_session_metadata` removes only metadata; `has_session` checks both checkpoint and metadata.
- **Settings restore**: `resolve_session_settings` restores cwd (only when directory exists via `restore_session_working_directory`), model, provider, agent_mode, permission_mode, model_settings; falls back to caller defaults for missing fields; returns `cwd_restored` flag.
- **CLI integration**: passes defaults to `prepare_session`; restores settings/prompt metadata/active model; renders header after restore using restored cwd/mode; records completed-turn metadata (skips increment on early `/exit`); recovery-gates resume via `build_session_recovery` — returns exit code 1 with error when blocked by reconciliation/approval.
- **Backend integration**: passes defaults to `prepare_session`; restores settings/display metadata/active model; emits `hello` with restored cwd/model/provider/mode; passes `permission_mode` through worker/loop/initial state; records `record_session_activity` + mode metadata after completed turns (skips increment on early exit); emits optional session list metadata via `_session_list_entry`; recovery-gates `_resume_interrupted` — returns `False` and emits error when `needs_user_action`, otherwise resumes.
- **LLM model override**: `_active_model` module override via `set_active_model`/`get_active_model`; `LLMClient.__init__` resolves explicit model → `_active_model` → `GROQ_MODEL`, preserving explicit-model callers and non-session defaults.
- **Composer metadata**: `ui/prompts.py` tracks `_runtime_model`/`_runtime_provider`/`_runtime_permission` via `set_session_display_metadata`/`reset_session_display_metadata`; `_metadata_line` uses restored values or falls back to `GROQ_MODEL`/`groq`/`PERMISSION_MODE`.
- **Recovery gating**: `build_session_recovery` combines checkpoint snapshot, optional/default tool ledger, and checkpoint-level safety; `apply_changes` → `needs_reconciliation`; `request_approval` → `pending_approvals`; ledger `running` → interrupted/reconciliation; ledger `awaiting_approval` stays pending; `requested`/`authorized` become retryable; backend `_resume_interrupted` returns `False` + error when `needs_user_action`; CLI returns 1 + error when blocked.
- **Protocol v1 compatibility**: `PROTOCOL_VERSION = 1`; Python `protocol.py` and both TS trees already validate optional `SessionInfo` fields (`cwd`, `title`, `updatedAt`, `messageCount`); backend list emits fields only when present; `SessionManager.tsx` already renders `title` — no UI edit needed.

## Verification

- New focused test module: `tests/test_session_metadata_recovery.py` (28 tests):
  - Schema: fresh store creates versioned schema; legacy checkpoint-only store migrates; pre-versioned metadata table adds missing columns; newer schema version rejected before mutation; v1 metadata table missing required columns rejected; invalid schema version rows rejected; corrupt store reports user-facing error; locked DB fails bounded for all operations.
  - Metadata ops: create/list/update/rename/activity/delete; transactional deletion removes only target checkpoints+metadata; multi-session isolation (metadata/checkpoints/recovery); resolve settings falls back when persisted cwd missing.
  - Restart settings: LLMClient uses/restores active model; composer metadata reflects restored values and resets; CLI resume restores cwd/model/modes/prompt metadata; backend run restores hello and initial state.
  - Recovery: safe interrupted stream checkpoint auto-resumes; checkpoint approval and apply_changes gate resume; ledger running side effect blocks reconciliation; ledger requested/authorized retryable and awaiting_approval; recovery isolated by session_id; recovery ledger locked fails bounded; CLI blocks unsafe recovery without invoking graph; CLI blocks checkpoint approval recovery; backend resume_interrupted gates unsafe and resumes safe.
  - Protocol: protocol v1 remains v1; session metadata optional; backend session list emits metadata only when present; backend delete_session removes only target store records.
- Full regression: `.venv\Scripts\python.exe -m unittest tests.test_session_service tests.test_persistent_sessions tests.test_backend_session_protocol tests.test_tool_lifecycle tests.test_architecture tests.test_cli_loop tests.test_presentation tests.test_observability tests.test_session_metadata_recovery` — **Ran 158 tests in 13.962s — OK (skipped=1)**.
- Pre-existing baseline failures unchanged: `test_packaged_frontend_snapshot_matches_source_ui` (ensure-bun.ps1 drift), `test_resolves_filename_mentioned_without_full_path` (expects removed dummy-project), installed UI startup hang (`test_packaging.InstalledToolTests.test_installed_version_help_and_startup_from_any_directory`). Not fixed/masked.

## Remaining blockers

None.

## Handoff notes

- TASK-009 (SQLite long-term memory) depends on TASK-008 and awaits explicit authorization.
- Inspect both frontend trees (`ui/` and `src/coding_agent/opentui_ui/`) and packaging source-of-truth before any UI edit.
- SQLite saver, metadata store, and `ToolLifecycleLedger` honor `CODING_AGENT_SQLITE_TIMEOUT` / explicit timeout (default 30s); use short timeout or injection for real lock tests.
- Default ledger path resolves via `runtime.tool_lifecycle.default_ledger_path()` → `user_config_dir()/tool-lifecycle.sqlite3`; CLI/backend have `_recovery_ledger_path()` test seams. Tests should patch these seams/temp config to avoid reading real user ledger.
- `SessionRecovery.needs_user_action` blocks on `needs_reconciliation` or `pending_approvals`; `can_auto_resume` additionally requires `has_interrupted_task`; `has_interrupted_task` is bool(next_nodes).
- Production legacy graph still does not instantiate `ToolLifecycleLedger`; TASK-008 recovery reads existing/default ledger path and checkpoint states without wiring legacy graph.
