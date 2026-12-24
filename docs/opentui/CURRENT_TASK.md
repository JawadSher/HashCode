# Current Task

## Active task

None. TASK-003 is DONE and no task is currently IN_PROGRESS.

Per the one-task execution rule, the next task must not begin until the user
explicitly authorizes it (for example, "Start the next task" or
"Start TASK-004").

## Next available task

**TASK-004 — Add Python presentation interface and legacy Rich adapter**

- **Status:** TODO
- **Dependencies:** TASK-001 (DONE).
- **Objective:** Introduce an explicit Python presentation boundary
  (render/report/status/streaming/tool/approval/request methods) with a legacy
  Rich/prompt_toolkit adapter so graph/runtime code can stop hardcoding terminal
  behavior.
- **Scope:** new `src/coding_agent/presentation/` interface + legacy adapter
  and tests; no caller refactors (TASK-005/006/007/008), no JSONL bridge
  (TASK-010+), no behavior changes.
- **Relevant files:** `docs/opentui/tasks/TASK-004.md`,
  `src/coding_agent/presentation/*` (new), `src/coding_agent/ui/*`,
  `src/coding_agent/graph/nodes.py`, `permissions/approval.py`, `cli.py`
  (inspection only), new tests under `tests/`.
- **Acceptance criteria:** interface imports no Rich/prompt_toolkit; legacy
  adapter delegates with identical output/request behavior; focused tests cover
  rendering/status/streaming/approval delegation; no graph/runtime behavior
  changes; existing UI/approval tests pass.
- **Known issues / notes:** Protocol v1 is now implemented and documented in
  `ui/src/protocol.ts` and `docs/opentui/ARCHITECTURE.md`. `TASK-016`/`TASK-017`
  are also dependency-eligible after TASK-003 but the next roadmap task in
  order is TASK-004. TASK-028/029/030 remain blocked by their listed
  dependencies; genuine Windows ARM64 verification is future task TASK-031 and
  no ARM64 support is claimed.
- **Exact next action:** wait for user authorization, then set TASK-004
  `IN_PROGRESS` in `TASK_BOARD.md` and this file and begin its specified work.

## Completed recently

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
