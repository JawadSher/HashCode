# TASK-014: Expose session operations through backend bridge

## Status
TODO

## Objective
Add JSONL commands/responses for session listing, creation, resume, and deletion
backed by the TASK-009 session service, preserving checkpoint behavior and
updating the frontend-visible session metadata.

## Context
The frontend needs a session interface equivalent to existing CLI session
`--session`/`--new-session`/`--list-sessions`/`--delete-session` capabilities.
Session storage, validation, and resume behavior already live in Python and
must not be duplicated in TypeScript.

## Dependencies
- TASK-009 and TASK-011 must be DONE.

## Scope
### Included
- Backend handlers for protocol session operations (list, create/new, resume,
  delete) with correlated command results.
- Emit session lifecycle events (`session_updated`/list results with IDs and
  lightweight metadata, no sensitive content) and update active session ID used
  for audit events/checkpoints.
- Enforce ID normalization/validation, missing-session handling, persistence
  configuration, and SQLite error reporting as structured errors.
- Resume interrupted graph snapshots where existing CLI semantics require it.
- Tests using temporary SQLite persistence; CLI session flags remain unchanged.

### Excluded
- Frontend session UI components (TASK-024).
- Changing checkpoint storage format or adding cloud/shared persistence.
- Background switching mid-tool-call (define safe idle-boundary behavior and
  reject/queue appropriately).

## Relevant Files
- Backend bridge modules
- Session service from TASK-009
- `src/coding_agent/graph/checkpoint_sqlite.py`, `graph/builder.py`,
  `state.py`, `paths.py`, `config.py`
- Session tests

## Implementation Requirements
- Reuse session service; do not duplicate validation/storage logic.
- Validate session IDs and reject invalid operations without crashing.
- Session switching should only happen at safe boundaries; clearly report when
  a turn is active.
- Keep `events.set_session_id`/audit attribution and checkpoint thread IDs
  consistent after create/resume.
- Never write session data to protocol stdout except as protocol events.

## Acceptance Criteria
- [ ] Session operations round-trip over JSONL with correlation IDs and valid
      status/error results.
- [ ] Created/resumed/deleted sessions match CLI/service behavior in temp
      SQLite tests.
- [ ] Checkpoint resume works for a saved graph state/interrupted snapshot.
- [ ] Invalid IDs, missing sessions, corrupt storage errors, and operations
      during active turns are handled without crashes.
- [ ] Existing session/CLI tests and new backend tests pass.

## Testing Requirements
- [ ] Add backend protocol tests with temp checkpoint paths for list/create/
      resume/delete/invalid/missing and active-turn behavior.
- [ ] Run session/CLI tests and full Python suite.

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
