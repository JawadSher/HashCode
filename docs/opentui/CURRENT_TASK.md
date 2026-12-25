# Current Task

## Active task

None. TASK-006 is DONE and no task is currently IN_PROGRESS.

Per the one-task execution rule, the next task must not begin until the user
explicitly authorizes it (for example, "start task 7" or "start the next
task").

## Next available task

**TASK-007 — Extract slash command execution service preserving existing
commands**

- **Status:** TODO
- **Dependencies:** TASK-005 (DONE), TASK-006 (DONE).
- **Objective:** Extract slash command execution service preserving existing
  commands while keeping command semantics in Python and rendering through the
  presentation boundary.
- **Scope:** slash command parsing/execution extraction; no JSONL transport
  (TASK-010) or runtime lifecycle events (TASK-008).
- **Relevant files:** `docs/opentui/tasks/TASK-007.md`,
  `src/coding_agent/graph/nodes.py`, `src/coding_agent/ui/prompts.py`, command
  and presentation tests.
- **Acceptance criteria:** service owns existing command semantics; existing
  CLI command behavior and tests remain preserved; presentation boundary used
  for output; full suite passes.
- **Known issues / notes:** TASK-008 (runtime tool lifecycle events), TASK-009
  (session operations service), and TASK-010 (JSONL bridge transport/request
  correlation) are also dependency-eligible now that TASK-004/005/006 are DONE;
  TASK-028/029/030 remain blocked; TASK-031 tracks genuine Windows ARM64
  verification and no ARM64 support is claimed.
- **Exact next action:** wait for user authorization, then set the chosen task
  `IN_PROGRESS` in `TASK_BOARD.md` and this file and begin its specified
  work.

## Completed recently

- TASK-006: added typed request/result dataclasses with stable request IDs
  (`presentation/requests.py`) and a thread-safe `RequestBroker`
  (`presentation/broker.py`); extended the Rich-free `Presentation` protocol
  and legacy adapter with composer input, run approval, per-operation approval,
  typed deletion confirmation, and undo confirmation hooks; routed
  `ApprovalManager`, `nodes.user_input`, `nodes.request_approval`,
  `nodes._undo_session_changes`, and deletion/undo paths through the active
  presenter while preserving `input_fn`, `nodes.prompt_input`, `builtins.input`,
  session allowance, exact `DELETE`/`DELETE <project>` rules, rejection reasons,
  EOF/cancel behavior, and legacy pausing/rendering; added 20 fake-broker and
  worker-thread tests. Focused 284 tests OK; full suite 579 tests OK
  (skipped=2).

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
