# TASK-001 — Architecture audit and migration plan

**Status:** DONE

## Objective

Inspect the local checkout and create durable audit, target design, plan and task handoff documentation without changing production application code.

## Dependencies

None.

## Scope

Read-only source/repository inspection and new files under `docs/agent-migration/` only.

## Relevant files

`src/coding_agent/graph/`, `runtime/`, `state.py`, `llm.py`, `tools/`, `permissions/`, `session_service.py`, `context/`, `backend/`, `src/coding_agent/opentui_ui/`, `ui/`, `tests/`, `pyproject.toml`, `uv.lock`, existing architecture docs.

## Implementation steps

1. Inspect worktree and local project identity.
2. Inventory graph topology/state, tools, security, provider, memory/checkpoints, sessions, protocol and tests.
3. Document target architecture and migration risks.
4. Create phased task board and individual task specs.

## Acceptance criteria

- Required audit and handoff docs exist.
- All tasks include required handoff sections.
- No production source, test, dependency or lockfile is changed.
- No task is claimed complete based on unrun tests.

## Required tests

None; documentation-only audit. Do not run tests for this task.

## Actual results

- Audit and plan docs created.
- Worktree was clean before documentation changes.
- No tests run.
- Production files unchanged by this task.

## Remaining blockers

Explicit authorization is required before beginning TASK-002, which may lead to dependency installation and production implementation.

## Handoff notes

Read `CURRENT_TASK.md`. `TASK-002` is the next planned task but remains TODO.
