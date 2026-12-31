# TASK-005 — Durable tool lifecycle and recovery

**Status:** DONE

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

Implemented:

- `runtime/tool_lifecycle.py`: durable SQLite ledger (`ToolLifecycleLedger`) recording per-call attempt state transitions (requested → authorized → awaiting_approval → running → completed/failed/cancelled/rejected/interrupted). Write-ahead "requested" row is required before any side-effecting call dispatches; storage failure blocks the call explicitly with a structured `lifecycle_storage_error` envelope. Completed side effects are never replayed (durable outcome returned with `replayed=True`). Interrupted side effects are marked `interrupted` and demand reconciliation on next delivery. Pending approvals are session-scoped (approval for session A never resolves session B). Crash recovery (`recover_session`) idempotently resolves crash-ambiguous states: requested/authorized → cancelled (safe to retry), awaiting_approval → stays pending (user decides again), running → interrupted (needs reconciliation). `lifecycle_recovery_plan` exposes retryable/pending/reconciliation counts for UI.
- `runtime/tool_executor.py`: `ToolExecutionService` optionally wraps every `execute`/`execute_many` call with the ledger. Duplicate delivery within a session returns the prior attempt's durable outcome instead of re-executing; failed/cancelled attempts open fresh attempt numbers so history stays distinct. Legacy `execute_tool_call`/`execute_tool_calls` paths are untouched (no ledger = no behavior change).
- `tests/test_tool_lifecycle.py`: 23 tests covering state transitions (valid/invalid/stale), crash recovery at each boundary, session-scoped approval isolation, completed-side-effect non-replay, reconciliation demand for interrupted side effects, storage failure blocking side effects but not read-only calls, cross-session isolation, duplicate delivery idempotence, batch ordering preservation, database failure handling, and legacy path non-interference.

Verification:

- `tests.test_tool_lifecycle`: `Ran 23 tests in 1.761s` — OK.
- Focused suite (`test_tool_lifecycle`, `test_tool_adapters`, `test_agent_factory`, `test_architecture`, `test_runtime`): `Ran 126 tests in 11.254s` — OK.
- Regression excluding `test_packaging` (47 modules): `Ran 785 tests in 90.895s` — `FAILED (failures=2, skipped=7)`, only the same two pre-existing baseline failures from TASK-002 (`test_packaged_frontend_snapshot_matches_source_ui`, `test_resolves_filename_mentioned_without_full_path`). No new failures introduced.
- Packaging subset excluding the known-hanging installed UI startup test: `Ran 7 tests in 28.710s` — OK; startup test remains unverified per TASK-002 baseline.
- Architecture guards pass: runtime still has no graph/langgraph imports; `execute_tool_calls` called only from `agent_loop.py`; `create_agent` remains the single graph entry point.
- No runtime cutover; legacy loop, graph, permissions/approvals, JSONL bridge, OpenTUI, and all existing tests remain intact. No commits created.

## Remaining blockers

None for TASK-005. Pre-existing unrelated baseline issues remain: the two regression failures noted above and the unverified/hanging installed UI startup packaging test. TASK-006 is not authorized.

## Handoff notes

- Completed side effects are never replayed: the ledger returns the stored `completed` envelope with `replayed=True`.
- Pending approvals are strictly session-scoped; an approval receipt in session A cannot resolve a request in session B.
- An interrupted side effect is marked `interrupted` and the next delivery returns `reconciliation_required` — the model must inspect/reconcile before retrying.
- Storage failure on the write-ahead row explicitly blocks side-effecting calls (`lifecycle_storage_error`); read-only calls proceed untracked (their failure mode is bounded by the existing pipeline).
- TASK-006 (context middleware/compaction) should integrate with the ledger's `lifecycle_recovery_plan` if it needs to surface reconciliation state to the model.
