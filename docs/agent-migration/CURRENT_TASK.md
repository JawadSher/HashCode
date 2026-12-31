# Current Task

**Task:** TASK-005 — Durable tool lifecycle and safe recovery
**Status:** DONE
**Previous task:** TASK-004 — Registry-backed LangChain tool adapters (DONE)
**Next task:** TASK-006 — Context middleware and compaction (not authorized)
**Implementation authorization:** None active; do not start TASK-006 or later tasks.

## Progress

- TASK-005 complete: durable `ToolLifecycleLedger` records every tool call's state transitions (requested → authorized → awaiting_approval → running → completed/failed/cancelled/rejected/interrupted). Write-ahead row required before side effects; completed calls never replayed; interrupted calls demand reconciliation; approvals are session-scoped; crash recovery resolves ambiguous states idempotently. `ToolExecutionService` integrates optionally; legacy paths unchanged.
- TASK-004 remains complete; TASK-003 remains complete; no runtime cutover.
- Pre-existing baseline issues unchanged: two unrelated regression failures and the unverified/hanging installed UI startup packaging test.

## Handoff

See `tasks/TASK-005.md`. TASK-006 awaits explicit authorization.
