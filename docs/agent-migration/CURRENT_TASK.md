# Current Task

**Task:** TASK-008 — Session metadata and restart/crash recovery
**Status:** DONE
**Previous task:** TASK-007 — Thread-scoped short-term memory and session isolation (DONE)
**Next task:** TASK-009 — SQLite long-term memory (not authorized)
**Implementation authorization:** Explicit user authorization received ("Ok, now start working on task 8").

## Progress

- TASK-008 complete. Session metadata (title, working directory, model/provider/modes, model_settings) now persists in the existing SQLite checkpoint database with versioned schema (`session_store_schema` version 1), migration from legacy checkpoint-only stores, and transactional session deletion removing checkpoints + writes + metadata atomically.
- CLI and backend restore session-scoped working directory (when it exists), model, provider, agent mode, permission mode, and model settings on resume. Restored metadata drives the `hello` event, composer header, and initial task state.
- Crash-safe restart recovery: `build_session_recovery` combines checkpoint snapshot, tool lifecycle ledger state, and checkpoint-level safety (`apply_changes`/`request_approval` nodes). Interrupted side-effecting tool calls (`running`) block auto-resume pending reconciliation; pending approvals (`awaiting_approval`) require fresh confirmation; pre-dispatch states (`requested`/`authorized`) are safely retryable.
- Schema versioning rejects newer/unknown versions before any mutation; corrupt/locked databases fail fast with bounded timeouts (via `CODING_AGENT_SQLITE_TIMEOUT`).
- Protocol v1 remains backward-compatible: `session_list` emits optional metadata fields (`title`, `cwd`, `updatedAt`, `messageCount`) only when present; legacy `{id, active}` payloads unchanged.
- Required tests verified: 28 new focused tests (`tests/test_session_metadata_recovery.py`) covering metadata CRUD/rename/activity/model-settings/secrets, schema migration/rejection, corrupt/locked DB, transactional deletion, multi-session isolation, restart restore (cwd/model/provider/modes/title/model_settings/secrets), interrupted stream auto-resume, ledger/checkpoint tool/approval gating, protocol v1 compatibility. Full regression suite: 158 tests pass (1 skipped, 2 pre-existing unrelated failures).
- TASK-007 and earlier remain complete; TASK-009 and later remain unauthorized.

## Handoff

See `tasks/TASK-008.md` for implementation, verification evidence, limits, and handoff. TASK-009 depends on TASK-008 and awaits explicit authorization.
