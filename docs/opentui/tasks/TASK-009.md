# TASK-009: Extract session operations service shared by CLI and backend bridge

## Status
DONE

## Objective
Move persistent session listing, lookup, creation/resume state preparation, and
deletion logic out of `cli.py` into a reusable Python session service while
preserving all existing CLI flags and output.

## Context
`cli.py` directly imports SQLite/graph session helpers for `--list-sessions`,
`--delete-session`, `--session`, `--new-session`, and the interactive loop.
The backend bridge needs the same operations without duplicating session
storage or validation logic.

## Dependencies
- TASK-001 must be DONE.

## Scope
### Included
- New session service module (e.g., `src/coding_agent/session_service.py`)
  wrapping existing `build_checkpoint_saver`, `build_graph`,
  `session_checkpoint_path`, and state carry helpers.
- Operations: normalize/validate session ID, list sessions, has session, create
  new ID, get session snapshot/next nodes and resume state, delete session,
  resolve persistence behavior (`PERSIST_SESSIONS`/explicit flags).
- Refactor CLI list/delete/interactive session handling to call the service;
  keep exact messages, return codes, and parser behavior.

### Excluded
- Protocol events/commands for sessions (TASK-014).
- Frontend session UI (TASK-024).
- Changing checkpoint schema, SQLite saver, or persistence defaults.

## Relevant Files
- `src/coding_agent/cli.py`
- New session service module
- `src/coding_agent/graph/builder.py`, `graph/checkpoint_sqlite.py`
- `src/coding_agent/state.py`, `paths.py`, `config.py`
- CLI/session/checkpoint tests

## Implementation Requirements
- Preserve existing session ID validation regex and error messages.
- Preserve SQLite errors as user-facing failures, not crashes.
- Keep `_run_interactive_agent` semantics: thread ID, event session context,
  resume of interrupted snapshot, continuation loop state carry.
- Service must be importable/testable without starting the interactive CLI and
  accept injectable paths/savers for tests.

## Acceptance Criteria
- [x] Session logic exists in one reusable service; CLI uses it with identical
      behavior and messages.
- [x] Service supports list/create/has/resume-info/delete needed by later
      protocol integration.
- [x] Existing `--list-sessions`, `--delete-session`, `--session`,
      `--new-session` CLI behavior remains intact.
- [x] Tests cover service operations with temporary SQLite storage and existing
      CLI/session tests pass.

## Testing Requirements
- [x] Add unit tests for list/delete/missing/invalid IDs and resume state.
- [x] Run existing session, checkpoint, and CLI tests.
- [x] Run full Python suite if CLI refactor touches startup behavior.

## Implementation Notes
- New `src/coding_agent/session_service.py` owns persistent-session operations:
  `normalize_session_id` (existing regex/message), `new_session_id`,
  `list_sessions`/`has_session`/`delete_session` returning empty/False for an
  absent store, `prepare_session` resolving persistence from
  `persist_sessions`/`session_id`/`new_session` and lazily resolving the store
  path (path or callable) only when persistent, `session_snapshot` for
  next-nodes/values resume info, and `task_state_with_session_fields` for
  carrying session-scoped fields (excluding `pending_tasks`) with list copies.
- Storage/graph factories are injectable; `OSError`/`sqlite3.Error` across all
  operations become `SessionStoreError` with the original message so callers
  keep showing user-facing failures. Checkpoint schema, saver, and
  persistence defaults are unchanged.
- `cli.py` delegates `_list_sessions`, `_delete_session`, and
  `_run_interactive_agent` session setup/snapshot/carry to the service while
  preserving exact messages, return codes, parser flags, and test seams
  (`cli.session_checkpoint_path`, `cli.build_checkpoint_saver`,
  `cli.build_graph`, `cli.PERSIST_SESSIONS`, `cli.emit_event`, `cli.uuid`
  patching, and the `_normalize_session_id`/`_task_state_with_session_fields`
  import wrappers).

## Files Changed
- `src/coding_agent/session_service.py` (new)
- `src/coding_agent/cli.py`
- `tests/test_session_service.py` (new, 17 tests)
- `docs/opentui/tasks/TASK-009.md`, `docs/opentui/TASK_BOARD.md`,
  `docs/opentui/CURRENT_TASK.md`, `docs/opentui/PROGRESS_LOG.md`,
  `docs/opentui/ARCHITECTURE.md`

## Test Results
- `uv run python -m unittest tests.test_session_service` -> 17 tests, OK.
- `uv run python -m unittest tests.test_persistent_sessions
  tests.test_presentation tests.test_cli_loop tests.test_architecture` -> 76
  tests, OK.
- Full suite: `uv run python -m unittest discover -s tests` -> Ran 627 tests
  in 151.990s, OK (skipped=2); baseline 610, +17 new tests, no regressions.

## Remaining Issues
None.

## Completion
- Status: DONE
- Completed date: 2026-12-26
- Commit: none
