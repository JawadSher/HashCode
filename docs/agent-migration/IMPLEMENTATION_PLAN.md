# Implementation Plan

One task at a time. Tasks are dependency ordered. Every phase requires passing focused and regression tests before dependent work begins. Existing runtime remains available until the replacement meets parity acceptance.

| Phase | Task(s) | Exit condition |
| --- | --- | --- |
| 0 Audit and plan | TASK-001 | Audit, target design and handoff docs complete. |
| 1 Foundation | TASK-002, TASK-003 | Compatible model adapter and central `create_agent()` factory work with deterministic fake model and streaming/error coverage. |
| 2 Safe tools | TASK-004, TASK-005 | Every exposed tool flows through registry validation, permission/approval, existing execution, lifecycle tracking and bounded results. |
| 3 Agent context | TASK-006 | Token budgeting, safe trimming, summarization, tool-result bounds and restart reconstruction pass context tests. |
| 4 Sessions | TASK-007, TASK-008 | UUID thread sessions resume/isolate via SQLite; metadata and interrupted-action behavior are covered. |
| 5 Long-term memory | TASK-009 | Local validated project/user memory with retrieval/update/delete and privacy tests. |
| 6 Frontend integration | TASK-010 | Existing JSONL/OpenTUI lifecycle, streaming, approval, cancellation and session flows work against new runtime. |
| 7 Cutover | TASK-011 | Parity/regression/security acceptance passes; then remove only obsolete high-level orchestration with migration notes. |
| 8 Release/handoff | TASK-012 | Full suite, packaging and docs pass; migration status and remaining risks recorded. |

## Dependencies and sequencing

`TASK-002` depends on `TASK-001`; `TASK-003` depends on `TASK-002`; `TASK-004` depends on `TASK-003`; `TASK-005` depends on `TASK-004`; `TASK-006` depends on `TASK-003`; `TASK-007` depends on `TASK-006`; `TASK-008` depends on `TASK-005` and `TASK-007`; `TASK-009` depends on `TASK-007`; `TASK-010` depends on `TASK-008` and `TASK-009`; `TASK-011` depends on all previous tasks; `TASK-012` depends on `TASK-011`.

Run one active task at a time, even where the dependency graph would allow parallel work. Before each task, inspect the worktree and relevant current source; task notes are not a substitute for source verification.

## Acceptance policy

- Security and regression requirements are gates, not follow-up work.
- Tests use deterministic fakes wherever possible and do not require paid provider calls.
- Keep existing tests. Update a test only when intentional behavior replacement is documented and replacement coverage is added.
- No old runtime removal before TASK-011.
- Do not claim a task is complete until its required commands ran and actual results are recorded.
