# Current Task

## Active task

None. TASK-007 is DONE. No task is IN_PROGRESS; wait for explicit user
authorization before starting another task.

## Next available task

No task may start without explicit user authorization. The dependency-eligible
TODO tasks now are TASK-008 (runtime tool lifecycle/status events), TASK-009
(session operations service), and TASK-010 (Python JSONL bridge transport);
TASK-011 still waits on TASK-008/009/010. TASK-028/029/030 remain gated and
TASK-031 tracks genuine Windows ARM64 verification (no ARM64 support claimed).

## Completed recently

- TASK-007: extracted slash-command semantics into
  `src/coding_agent/runtime/commands.py` (`CommandService`, structured
  `CommandResult`/`CommandEvent`/`CommandOutput`, `parse_command`,
  `command_help`, and shared `undo_session_changes`/confirmation helpers) and
  routed `nodes.user_input` through it while preserving EOF/blank handling,
  normal-request fallthrough, and existing `theme_manager`/`THEMES`/`set_mode`/
  `emit_event`/`_undo_confirmation_answer` seams. Commands output and perform
  theme/activity/clear through the active presenter; `/undo` confirms via the
  typed request hook and keeps `ChangeJournal` rollback and audit events.
  `ui/prompts.py` reuses the service's command metadata/parser/help without
  duplicating definitions and keeps prompt mode override globals unchanged.
  Added 15 tests in `tests/test_commands.py` covering every command, invalid
  inputs, aliases, continuation/exit outcomes, presenter integration, and
  broker-backed `/undo`. Focused 216 tests OK; full suite 594 tests OK
  (skipped=2).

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
