# Current Task

**Task:** TASK-007 — Thread-scoped short-term memory and session isolation
**Status:** DONE
**Previous task:** TASK-006 — Context middleware and compaction (DONE)
**Next task:** TASK-008 — Session metadata and restart/crash recovery (not authorized)
**Implementation authorization:** None active; wait for explicit TASK-008 authorization.

## Progress

- TASK-007 complete. Every `run_agent` call now uses a UUID or caller-supplied thread ID, passes it through checkpoint config, returns it to the caller, and associates events with that thread for the duration of the call. `project_directory` now carries across tasks within a session.
- Reused the existing SQLite checkpoint saver/session service. SQLite-backed LangChain resume after saver reopen, thread isolation, simultaneous threads, deletion, project-root carry, task reset/carry, and legacy backend/session regressions passed: 118 tests.
- TASK-006 and earlier remain complete; TASK-008 and later remain unauthorized.

## Handoff

See `tasks/TASK-007.md` for implementation, verification evidence, limits, and handoff. TASK-008 depends on TASK-005 and TASK-007 and awaits explicit authorization.
