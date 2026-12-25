# Current Task

## Active task

None. TASK-005 is DONE and no task is currently IN_PROGRESS.

Per the one-task execution rule, the next task must not begin until the user
explicitly authorizes it (for example, "start task 6" or "start the next
task").

## Next available task

**TASK-006 — Route interactive input, approvals, and confirmations through a
request broker**

- **Status:** TODO
- **Dependencies:** TASK-004 (DONE), TASK-005 (DONE).
- **Objective:** Route interactive input, approval prompts, and confirmations
  through the presentation request interface / broker while preserving legacy
  behavior.
- **Scope:** request input/approval/confirmation paths; no JSONL backend
  transport (TASK-010) or runtime lifecycle events (TASK-008).
- **Relevant files:** `docs/opentui/tasks/TASK-006.md`,
  `src/coding_agent/permissions/approval.py`, `src/coding_agent/graph/nodes.py`,
  `src/coding_agent/presentation/*`, tests for prompts/approvals/CLI.
- **Acceptance criteria:** input and approval/confirmation paths use the active
  presentation request contract; legacy behavior unchanged; tests cover
  recording/broker and legacy paths; full suite passes.
- **Known issues / notes:** TASK-008 (runtime tool lifecycle events) and
  TASK-009 (session operations service) remain dependency-eligible after
  TASK-004; TASK-007 depends on TASK-005/006; TASK-028/029/030 remain blocked;
  TASK-031 tracks genuine Windows ARM64 verification and no ARM64 support is
  claimed.
- **Exact next action:** wait for user authorization, then set the chosen task
  `IN_PROGRESS` in `TASK_BOARD.md` and this file and begin its specified
  work.

## Completed recently

- TASK-005: routed migrated graph output and visible streaming through
  `presentation.get_presenter()` (`status`, user/command output, clear,
  conversation frame, streaming via `StreamingDisplay`, proposal/approval-stage
  lines, verification, undo output, next-task heading, final report, tool
  activity), migrated interactive CLI header/session notices, extended the
  Rich-free interface and legacy adapter, and added recording-presenter,
  streaming, CLI, and Rich-free graph-node tests. Interface purity remains
  enforced; full suite 559 tests OK (skipped=2).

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
