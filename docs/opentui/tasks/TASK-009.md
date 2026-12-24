# TASK-009: Extract session operations service shared by CLI and backend bridge

## Status
TODO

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
- [ ] Session logic exists in one reusable service; CLI uses it with identical
      behavior and messages.
- [ ] Service supports list/create/has/resume-info/delete needed by later
      protocol integration.
- [ ] Existing `--list-sessions`, `--delete-session`, `--session`,
      `--new-session` CLI behavior remains intact.
- [ ] Tests cover service operations with temporary SQLite storage and existing
      CLI/session tests pass.

## Testing Requirements
- [ ] Add unit tests for list/delete/missing/invalid IDs and resume state.
- [ ] Run existing session, checkpoint, and CLI tests.
- [ ] Run full Python suite if CLI refactor touches startup behavior.

## Implementation Notes
Not started.

## Files Changed
None yet.

## Test Results
Not run yet.

## Remaining Issues
Pending implementation.

## Completion
- Status: TODO
- Completed date:
- Commit: none
