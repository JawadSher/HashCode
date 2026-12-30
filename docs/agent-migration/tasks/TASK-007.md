# TASK-007 — Thread-scoped short-term memory and session isolation

**Status:** TODO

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

## Actual results

Not started.

## Remaining blockers

TASK-006 and checkpointer API compatibility.

## Handoff notes

No session rename requirement is implemented in this task unless protocol audit confirms it is already expected.
