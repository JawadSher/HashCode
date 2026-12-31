# Current Task

**Task:** TASK-004 — Registry-backed LangChain tool adapters
**Status:** DONE
**Previous task:** TASK-003 — Central LangChain model and agent factory (DONE)
**Next task:** TASK-005 — Durable tool lifecycle and safe recovery (not authorized)
**Implementation authorization:** None active; do not start TASK-005 or later tasks.

## Progress

- TASK-004 complete: registry-backed `StructuredTool` adapters expose only configured-mode tools, delegate through `ToolExecutionService` to the existing validator/permission/approval/evidence/journal executor, and preserve structured outcomes, correlation IDs, bounded results, duplicate calls, safe-read concurrency and mutation barriers.
- Factory integration is opt-in via `execution_service`; the TASK-003 no-tool default remains unchanged.
- TASK-003 remains complete; legacy `LLMClient`, graph runtime, permissions/approvals, JSONL bridge and OpenTUI remain callable; no runtime cutover.
- Known pre-existing baseline issues remain: two unrelated regression failures and the unverified/hanging installed UI startup packaging test.

## Handoff

See `tasks/TASK-004.md`. TASK-005 awaits explicit authorization.
