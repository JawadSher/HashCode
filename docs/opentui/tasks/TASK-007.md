# TASK-007: Extract slash command execution service preserving existing commands

## Status
TODO

## Objective
Move slash-command interpretation and execution out of `graph/nodes.py` into a
testable Python command service that uses the presentation/request interfaces,
while preserving every existing command and its side effects.

## Context
`nodes.user_input` currently parses commands and directly manipulates console,
theme manager, mode override globals, activity toggles, undo, and clear. The
backend bridge needs the same semantics without Rich/prompt_toolkit, and
frontend command UX needs meaningful results/events.

## Dependencies
- TASK-005 and TASK-006 must be DONE.

## Scope
### Included
- New command service module (e.g., `src/coding_agent/runtime/commands.py` or
  `commands.py`) invoked by `user_input`.
- Preserve commands: `/help`, `/theme` (list or select), `/mode` (show or switch
  build/plan/explore/review), `/thinking`, `/activity`, `/tools` (activity
  drawer toggles/aliases), `/status`, `/undo` (with existing confirmation and
  change journal result), `/clear`, `/exit`/`quit`/`q` behavior and aliases.
- Preserve unknown-command and invalid theme/mode/argument messages.
- Update state (`agent_mode`, `execution_status`, etc.) exactly as before.
- Return a structured result (continue/exit, output/events) suitable for legacy
  and backend presenters.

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
- [ ] Command handling lives in a dedicated service and `user_input` uses it.
- [ ] All existing commands, aliases, invalid inputs, and messages preserve
      behavior in legacy mode.
- [ ] Structured results allow a backend adapter to observe outputs/theme/mode/
      clear/exit without terminal access.
- [ ] Command tests cover every command plus continuation/exit outcomes, and
      existing node/CLI tests pass.

## Testing Requirements
- [ ] Add unit tests for each command and invalid argument/mode/theme cases.
- [ ] Add integration test through `user_input` with a fake presentation/broker.
- [ ] Run relevant existing command, theme, mode, undo, and CLI tests; run full
      Python suite if behavior changes broadly.

## Implementation Notes
Not started.

## Files Changed
None yet.

## Test Results
Not run yet.

## Remaining Issues
Pending implementation.

## Completion
- Status: TODO
- Completed date:
- Commit: none
