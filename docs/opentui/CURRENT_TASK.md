# Current Task

## Active task

None. TASK-004 is DONE and no task is currently IN_PROGRESS.

Per the one-task execution rule, the next task must not begin until the user
explicitly authorizes it (for example, "start task 5" or "start the next
task").

## Next available task

**TASK-005 — Route graph rendering and visible streaming display through
presentation**

- **Status:** TODO
- **Dependencies:** TASK-004 (DONE).
- **Objective:** Replace direct `coding_agent.ui` rendering/streaming calls in
  `graph/nodes.py` (`_chat_with_events` Live/Spinner inline streaming,
  `render_*`, `status`, `console.print`) with `presentation.get_presenter()`
  calls while keeping identical legacy behavior.
- **Scope:** `graph/nodes.py` render/stream call sites only; no request
  broker (TASK-006), no command service (TASK-007), no runtime lifecycle
  events (TASK-008).
- **Relevant files:** `docs/opentui/tasks/TASK-005.md`,
  `src/coding_agent/graph/nodes.py`, `src/coding_agent/presentation/*`,
  `tests/test_cli_loop.py`, `tests/test_ui.py`.
- **Acceptance criteria:** graph nodes no longer import Rich render helpers
  for output paths; legacy output behavior is unchanged; full Python test
  suite passes.
- **Known issues / notes:** TASK-008 (also eligible after TASK-004) covers
  runtime tool lifecycle events and can proceed independently; TASK-009 is
  TASK-001-eligible as well. TASK-028/029/030 remain blocked by their listed
  dependencies; genuine Windows ARM64 verification is future task TASK-031
  and no ARM64 support is claimed.
- **Exact next action:** wait for user authorization, then set the chosen task
  `IN_PROGRESS` in `TASK_BOARD.md` and this file and begin its specified
  work.

## Completed recently

- TASK-004: added `src/coding_agent/presentation/` (`base.py` Rich-free
  `Presentation` protocol + contextvar accessor, `legacy.py` delegating
  `LegacyRichPresentation` with legacy-identical streaming behavior, lazy
  `__init__.py`), plus `tests/test_presentation.py` (18 tests). Interface
  purity enforced by AST and fresh-interpreter tests; no graph/runtime code
  touched. Full suite: 545 tests OK (skipped=2).
- TASK-003: hardened JSONL protocol v1 schema/validators/framing in
  `ui/src/protocol.ts`, added 14 protocol tests, documented contract in
  `ARCHITECTURE.md`; `npx tsc --noEmit` exit 0; `npx vitest run` 2 files,
  17 tests passed. Reducer state expansion remains TASK-017; Python mirror
  remains TASK-010.
- TASK-002: provisioned pinned Bun 1.5.0 via `ui/scripts/ensure-bun.ps1`,
  added `ui/scripts/smoke-renderer.tsx` and `bun run smoke`, verified real
  in-memory OpenTUI renderer renders and exits cleanly; `tsc --noEmit` and
  Vitest pass; docs updated. No Python or default CLI changes.
- TASK-001: audit and baseline in `docs/opentui/AUDIT.md`.
