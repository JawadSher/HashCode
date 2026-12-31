# TASK-007 — Thread-scoped short-term memory and session isolation

**Status:** DONE

**Completed:** 2026-12-31
**Authorization:** TASK-007 only.

## Objective

Use supported agent checkpointing for conversation state with UUID-based isolated threads and existing SQLite storage.

## Dependencies

TASK-006.

## Scope

Thread IDs, checkpointer compatibility, session configuration and state isolation.

## Relevant files

`session_service.py`, `graph/checkpoint_sqlite.py`, `graph/builder.py`, `state.py`, backend session runtime and tests.

## Implementation steps

1. Verify LangChain agent invocation/checkpointer contract against current saver.
2. Carry UUID thread ID through every backend and agent call.
3. Separate session-owned values from task-owned state and preserve working directory/model settings.
4. Prevent pending approvals, changes and histories crossing thread boundaries.

## Acceptance criteria

- New, resumed and switched sessions preserve their own conversation/checkpoint.
- Session A cannot observe/mutate session B state.
- Existing SQLite store remains source of short-term state or a migration is explicitly designed.
- Default non-persistent behavior remains documented and tested.

## Required tests

Create/resume/restart/switch, simultaneous independent threads, deletion and state reset/carry behavior.

## Implementation

- `run_agent` now resolves one thread ID for every call: explicit `thread_id` wins, then `run_config.configurable.thread_id`, otherwise a new UUID is generated. The resolved ID is always sent in LangGraph config and returned as `AgentRunResult.thread_id`.
- Agent events run inside a context-scoped session ID matching the checkpoint thread, then restore the caller's prior event session context even when execution fails. This keeps event records aligned with their checkpoint without leaking one invocation's identity into another.
- Existing `prepare_session` and `SQLiteCheckpointSaver` remain the session/checkpoint source of truth. No second transcript store or migration was added. Explicit session IDs and the existing prepared-session config continue to resume the same thread; generated sessions remain UUID-based.
- Added `project_directory` to `SESSION_SCOPED_FIELDS`, so task resets and fresh-task reconstruction retain the selected project root within one thread; different threads remain isolated by the checkpoint key. Agent/model settings remain in the caller's `AgentConfig` and are not serialized into conversation state or checkpoints (credentials must not enter checkpoints). Reuse the same config for a resumed thread; persistent session metadata is assigned to TASK-008.
- The LangChain factory accepts a supplied saver and thread ID/config without changing model or agent settings. Existing CLI/backend graph session loops remain intact. LangChain cutover in the backend remains assigned to TASK-010/011.
- Without a checkpointer, each `run_agent` call still gets a UUID for isolation and event attribution, but its conversation is non-persistent. Persistence requires passing the existing SQLite saver and reusing the returned/provided thread ID.

## Files modified

- `src/coding_agent/agent_factory.py`
- `src/coding_agent/state.py`
- `src/coding_agent/graph/nodes.py`
- `tests/test_agent_factory.py`
- `tests/test_agent_sessions.py` (new)
- `tests/test_persistent_sessions.py`
- `tests/test_task_state_reset.py`
- `docs/agent-migration/tasks/TASK-007.md`
- `docs/agent-migration/tasks/TASK-006.md` (handoff updated)
- `docs/agent-migration/TASK_BOARD.md`
- `docs/agent-migration/CURRENT_TASK.md`
- `docs/agent-migration/PROGRESS_LOG.md`
- `docs/agent-migration/DECISIONS.md`

## Required tests and actual results

Executed:

```
.venv\Scripts\python.exe -m unittest tests.test_agent_sessions tests.test_agent_factory tests.test_session_service tests.test_persistent_sessions tests.test_task_state_reset tests.test_backend_session_protocol tests.test_backend_bridge
```

Result: **Ran 118 tests in 6.712s — OK** (exit 0; final rerun).

Coverage includes generated UUIDs, configured thread IDs, SQLite-backed create/resume after reopening the saver, session switching/isolation, four simultaneous independent threads, session deletion, project-root carry across tasks and checkpoint restart, existing task-state reset/carry behavior, and CLI/backend session protocol regression.

## Remaining blockers

None for TASK-007. TASK-008 owns persistent session metadata (including persisted working-directory/model metadata if required); this task keeps those settings in the existing per-run configuration and does not add a competing metadata store. Backend migration to the LangChain factory remains in TASK-010/011. TASK-008 is not authorized.

## Handoff notes

TASK-007 is complete. TASK-008 (session metadata and restart/crash recovery) depends on TASK-005 and TASK-007 and awaits explicit authorization. Preserve the shared SQLite checkpoint store and current JSONL/OpenTUI behavior. Standalone LangChain runs are non-persistent unless a checkpointer is supplied; reuse `AgentRunResult.thread_id` to resume when a saver is supplied. Do not start TASK-008 without explicit authorization.
