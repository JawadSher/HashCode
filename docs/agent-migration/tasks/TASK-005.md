# TASK-005 — Durable tool lifecycle and recovery

**Status:** TODO

## Objective

Persist enough execution lifecycle state to recover after interruption without blindly replaying side effects.

## Dependencies

TASK-004.

## Scope

Tool call correlation/state transitions, approval recovery and checkpoint ordering.

## Relevant files

`runtime/tool_executor.py`, `runtime/session.py`, `session_service.py`, `graph/checkpoint_sqlite.py`, backend request registry, change journal.

## Implementation steps

1. Define durable states for requested, authorized, awaiting approval, running, completed and failed/cancelled.
2. Persist transitions around side effects and correlate to session/tool call.
3. Define restart behavior for approval, uncertain execution and partial results.
4. Ensure idempotent retry policy or require reconciliation where certainty is impossible.

## Acceptance criteria

- Completed side effects are not automatically repeated on resume.
- Pending approval is session-scoped and cannot resolve another session's request.
- Uncertain interrupted operations are surfaced for reconciliation.
- Storage failure is explicit and does not silently authorize execution.

## Required tests

Crash/interruption points, approval resume/reject, duplicate delivery, DB lock/error and cross-session correlation.

## Actual results

Not started.

## Remaining blockers

TASK-004; persistence schema proposal.

## Handoff notes

Do not infer successful execution from an LLM message or an incomplete checkpoint alone.
