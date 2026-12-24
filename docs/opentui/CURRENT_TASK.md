# Current Task

## Active task

None. TASK-001 is DONE and no task is currently IN_PROGRESS.

Per the one-task execution rule, the next task must not begin until the user
explicitly authorizes it (for example, "Start the next task" or "Start
TASK-002").

## Next available task

**TASK-002 — Establish supported OpenTUI runtime toolchain and renderer smoke
test**

- **Status:** TODO
- **Dependencies:** TASK-001 (DONE).
- **Objective:** Provision or identify a supported OpenTUI 0.9.19 runtime
  (Bun >= 1.3.14 or Node >= 26.4.0), make the invocation reproducible from the
  repository, and add a real renderer smoke test that runs and exits cleanly.
- **Scope:** `ui/` runtime scripts/configuration and a renderer smoke test;
  document exact runtime/version evidence. Do not bundle runtime in the Python
  wheel yet (TASK-028) and do not switch the default `hashcode` entrypoint
  (TASK-030).
- **Relevant files:** `docs/opentui/tasks/TASK-002.md`,
  `docs/opentui/AUDIT.md`, `ui/package.json`, `ui/package-lock.json`,
  `ui/tsconfig.json`, `ui/src/main.tsx`, installed OpenTUI package types/APIs.
- **Acceptance criteria:** supported runtime version recorded; actual OpenTUI
  renderer smoke test passes (or task marked BLOCKED with exact evidence if a
  supported runtime cannot be provisioned); `npx tsc --noEmit` and
  `npx vitest run` still pass; no default CLI change.
- **Known issues:** local machine currently has Node v20.19.6 and no `bun`;
  installed `@opentui/core` 0.9.19 requires `bun >=1.3.14` or `node >=26.4.0`.
  Renderer startup was not verified in TASK-001. If a supported runtime cannot
  be obtained, record exact attempted commands and mark TASK-002 BLOCKED rather
  than claiming success.
- **Exact next action:** wait for user authorization, then set TASK-002
  `IN_PROGRESS` in `TASK_BOARD.md` and this file and begin its specified work.

## Completed in the initial session

- TASK-001: audit completed and recorded in `docs/opentui/AUDIT.md`; baseline
  checks recorded (Python: 527 tests OK, 2 skipped; frontend typecheck passed;
  Vitest: 3 tests passed). All documentation is uncommitted.
