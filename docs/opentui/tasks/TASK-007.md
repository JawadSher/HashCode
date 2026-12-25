# TASK-007: Extract slash command execution service preserving existing commands

## Status
DONE

## Objective
Move slash-command interpretation and execution out of `graph/nodes.py` into a
testable Python command service that uses the presentation/request interfaces,
while preserving every existing command and its side effects.

## Context
`nodes.user_input` previously parsed commands and directly manipulated console,
theme manager, mode override globals, activity toggles, undo, and clear. The
backend bridge needs the same semantics without Rich/prompt_toolkit, and
frontend command UX needs meaningful results/events.

## Dependencies
- TASK-005 and TASK-006 must be DONE.

## Scope
### Included
- New command service module `src/coding_agent/runtime/commands.py` invoked by
  `user_input`.
- Preserve commands: `/help`, `/theme` (list or select), `/mode` (show or
  switch build/plan/explore/review), `/thinking`, `/activity`, `/tools`
  (activity drawer toggles/aliases), `/status`, `/undo` (with existing
  confirmation and change journal result), `/clear`, `/exit`/`quit`/`q`
  behavior and aliases.
- Preserve unknown-command and invalid theme/mode/argument messages.
- Update state (`agent_mode`, `execution_status`, etc.) exactly as before.
- Return a structured result (continue/exit, output/events) suitable for
  legacy and backend presenters.

### Excluded
- Frontend command palette rendering (TASK-024).
- Session switching commands/protocol (TASK-014/024).
- Changing theme files, undo logic, or activity behavior.
- Direct JSONL output (use presentation methods).

## Relevant Files
- `src/coding_agent/graph/nodes.py` (`user_input` command block)
- New command service module
- `src/coding_agent/ui/prompts.py` (`parse_command`, mode helpers),
  `ui/theme.py`, `ui/theme_manager.py`, `ui/activity.py`
- `src/coding_agent/state.py`, undo/change journal code
- Command/UI/node tests

## Implementation Requirements
- No duplicated command semantics: `user_input` delegates to the service.
- Use presentation for all output and request broker for `/undo` confirmation.
- `/theme` still persists selection and applies the Rich theme in legacy mode;
  backend mode emits theme update events through presentation without changing
  filesystem semantics unexpectedly.
- `/mode` preserves prompt mode override/state behavior used by graph routing.
- `/undo` continues to use `ChangeJournal`/state logic; do not reimplement undo.
- Clear-screen is a presentation action (legacy console.clear; backend event).

## Acceptance Criteria
- [x] Command handling lives in a dedicated service and `user_input` uses it.
- [x] All existing commands, aliases, invalid inputs, and messages preserve
      behavior in legacy mode.
- [x] Structured results allow a backend adapter to observe outputs/theme/mode/
      clear/exit without terminal access.
- [x] Command tests cover every command plus continuation/exit outcomes, and
      existing node/CLI tests pass.

## Testing Requirements
- [x] Add unit tests for each command and invalid argument/mode/theme cases.
- [x] Add integration test through `user_input` with a fake presentation/broker.
- [x] Run relevant existing command, theme, mode, undo, and CLI tests; run full
      Python suite if behavior changes broadly.

## Implementation Notes
Implemented the slash-command service and routed the graph's input loop through
it:

- Added `src/coding_agent/runtime/commands.py`, owning command metadata
  (`COMMANDS`), parsing (`Command`, `parse_command`), help text
  (`command_help`), and dispatch (`CommandService`, `execute_command`). The
  service preserves bare `exit`/`quit`/`q` normalization and `/exit`/`/quit`/
  `/q` aliases, `/help`, `/theme` listing/selection/invalid-name messages,
  `/mode` showing/switching/rejecting unknown modes, `/thinking`, `/activity`,
  `/tools`, `/status`, `/undo`, `/clear`, unknown-command messages, and the
  existing exact output strings and styles.
- Structured outcomes are frozen dataclasses: `CommandOutput` (text/style),
  `CommandEvent` (side-effect kind/name/value/enabled), and `CommandResult`
  (`handled`, `command`, `argument`, `should_exit`, plus
  `should_continue`/`exit_requested`, outputs/events, theme, mode,
  `cleared`/`clear_requested`, `activity_enabled`, and `undo_status`).
  Ordinary non-command input returns `handled=False` without touching the
  presentation or state; handled commands continue unless `should_exit` is set.
- All visible results and side effects go through the active `Presentation`:
  `command_output`, `apply_theme`, `toggle_tool_activity`, `clear`, and typed
  `request_undo_confirmation`. The service never writes to a terminal or JSONL
  stream directly. `/theme` uses the existing `ThemeManager.select` persistence
  and applies the selected theme through the presenter; `/mode` updates
  `state.agent_mode` and calls the existing prompt `set_mode`; `/clear` calls
  `presenter.clear()`; `/thinking` keeps its muted explanation plus activity
  toggle; `/status` reports `state.agent_mode` and `theme_manager.name`.
- `/undo` semantics remain in `ChangeJournal`/state code: `undo_session_changes`
  confirms through `request_undo_confirmation`, emits existing
  `rollback_cancelled`/`rollback` audit events with `source="slash_command"`,
  calls `journal.rollback()`, updates `state.change_summary`, and renders the
  existing listing/complete/incomplete/conflict/error lines through the
  presenter. `nodes._undo_session_changes` and `nodes._undo_confirmation_answer`
  remain compatibility seams for existing tests and callers.
- Refactored `nodes.user_input` to construct a `CommandService` with the active
  presenter and existing patch seams (`theme_manager`, `THEMES`, `set_mode`,
  `emit_event`, `_undo_confirmation_answer`) and delegate every non-blank input
  line. EOF, blank input skipping, normal-request fallthrough into the existing
  run setup (including prompt mode override and run approval), and exit
  handling are unchanged; command-only input never calls `reset_events`.
- `ui/prompts.py` now reuses `COMMANDS`, `Command`, `parse_command`, and
  `command_help` from `runtime.commands` (preserving its existing imports for
  completion/tests) and no longer duplicates parsing/help definitions. Prompt
  mode override globals/helpers are untouched.
- Added `tests/test_commands.py` (15 tests) covering parsing/help/metadata,
  `/help`, `/theme` list/select/persistence/apply/invalid, `/mode` show/switch/
  invalid/case-insensitive, `/thinking` + `/activity` + `/tools` toggles,
  `/status`, `/undo` nothing/confirm/cancel/EOF with rollback and audit events,
  `/clear`, `/exit` aliases and structured exit flags, unknown/bare-slash
  commands, plain/blank input, and `nodes.user_input` integration through a
  recording presenter and a real `RequestBroker` resolving `/undo` from another
  thread. Integration tests patch `builtins.input` to fail if terminal input is
  touched.

## Files Changed
- `src/coding_agent/runtime/commands.py` (new)
- `tests/test_commands.py` (new)
- `src/coding_agent/graph/nodes.py`
- `src/coding_agent/ui/prompts.py`
- `src/coding_agent/presentation/base.py` (ownership docstring only)
- `docs/opentui/tasks/TASK-007.md`
- `docs/opentui/TASK_BOARD.md`
- `docs/opentui/CURRENT_TASK.md`
- `docs/opentui/PROGRESS_LOG.md`
- `docs/opentui/ARCHITECTURE.md`

## Test Results
- `uv run python -m unittest tests.test_commands -v` -> 15 tests, OK.
- `uv run python -m unittest tests.test_ui tests.test_undo_command
  tests.test_presentation tests.test_agent_modes tests.test_cli_loop
  tests.test_conversation_routing tests.test_commands
  tests.test_task_state_reset tests.test_workflow_outcomes
  tests.test_permission_engine tests.test_permissions` -> Ran 216 tests in
  19.109s, OK.
- `uv run python -m unittest discover -s tests` -> Ran 594 tests in 124.337s,
  OK (skipped=2) (baseline 579; +15 new tests, no regressions).

## Remaining Issues
None for TASK-007. Backend bridge wiring/event emission for commands remains
TASK-011 (with transport/correlation in TASK-010); runtime tool lifecycle
events remain TASK-008; session operations extraction remains TASK-009.
TASK-028/029/030 remain TODO with unmet dependencies; genuine Windows ARM64
verification remains TASK-031 and no ARM64 support is claimed.

## Completion
- Status: DONE
- Completed date: 2026-12-25
- Commit: none (uncommitted working-tree changes)
