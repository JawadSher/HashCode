# TASK-005: Route graph rendering and visible streaming display through presentation

## Status
DONE

## Objective
Replace direct Rich rendering/streaming output in `graph/nodes.py` and the
interactive CLI shell with calls on the active Python presentation interface,
using the legacy Rich adapter by default so existing behavior is preserved.

## Context
Graph nodes currently call `console.print`, `render_*`, `status`, `style_markdown`,
and a Rich `Live` display directly. This prevents a backend presentation adapter
from owning output and risks mixing terminal output with protocol stdout.

## Dependencies
- TASK-004 must be DONE.

## Scope
### Included
- Route user-visible output from graph nodes through presentation methods:
  header/branding if applicable, status updates, user message, response/
  markdown rendering, error, tool activity summary, verification report, task
  summary, final report, command output, and clear-screen requests.
- Replace Rich `Live`/spinner streaming in `_chat_with_events` with
  presentation streaming hooks while preserving visible content behavior and
  never exposing private reasoning.
- Migrate CLI interactive header/session informational output as appropriate.
- Update legacy adapter to reproduce current output/behavior.

### Excluded
- Input prompts, approval prompts, confirmations (TASK-006).
- Command parsing/business behavior extraction (TASK-007).
- Tool lifecycle event emission timing (TASK-008).
- Backend JSONL serialization (TASK-010+).

## Relevant Files
- `src/coding_agent/graph/nodes.py`
- `src/coding_agent/cli.py`
- `src/coding_agent/presentation/*` (and legacy adapter)
- `src/coding_agent/ui/console.py`, `ui/components.py`, `ui/markdown.py`,
  `ui/activity.py`
- Tests for UI, nodes, CLI, streaming, final report

## Implementation Requirements
- Keep all business decisions, permissions, validation, and state transitions
  unchanged.
- No direct Rich `console.print`/`Live`/`status` calls remain in graph nodes for
  migrated output paths (any explicitly legacy-only helper must be isolated in
  the adapter).
- Streaming must still invoke `llm.stream_chat(..., on_content=...)` and route
  each visible chunk to the presentation; do not forward provider reasoning.
- Non-TTY legacy behavior must remain supported and tested.
- Ensure no presentation output writes to `sys.stdout` unless using the legacy
  adapter in legacy CLI mode.

## Acceptance Criteria
- [x] Graph output and visible streaming display use the presentation interface.
- [x] Default/legacy CLI behavior is preserved (Rich header, response, errors,
      task summary, verification, tool activity, command outputs).
- [x] No Rich imports/calls remain in graph nodes for migrated output, and the
      interface module stays Rich-free.
- [x] Tests cover streaming chunk delivery through a recording presenter and
      legacy rendering happy paths.
- [x] Relevant existing tests pass with no regression.

## Testing Requirements
- [x] Add tests with a recording presentation for response/error/stream/final
      report/verification paths.
- [x] Run existing `test_ui`, node/graph, streaming, and CLI tests.
- [x] Run the full Python suite if shared rendering was changed broadly.

## Implementation Notes
- `graph/nodes.py` now obtains `get_presenter()` and routes migrated rendering
  through the interface: `status` wrapper (also keeping the `nodes.status`
  patch target), `user_input` prompt positioning / command outputs / help /
  theme list and apply / mode output / thinking notice / clear / goodbye /
  activity reset / conversation frame / user message, `agent_loop` transient
  activity and tool-activity summary, `_chat_with_events` streaming, proposal
  and approval-stage lines (`render_section`, `render_markdown`,
  `render_marked_line`, `command_output`), deletion preview failures,
  `validate_changes` verification lines, undo listings/results/confirmation
  output, `prepare_next_task` heading, and `final_report` response/error/task
  summary. Prompt input, approval decisions, command parsing, state flow,
  permissions, validation, and event emission logic are unchanged.
- `_chat_with_events` no longer imports Rich or builds `Live`/`Spinner` inline.
  It always uses `presenter.streaming(title, visible=stream_visible)` around
  `llm.stream_chat(..., on_content=...)`; `on_content` receives visible chunks
  only and forwards them to `display.append` (plus the non-visible activity
  update). Without `stream_chat` it wraps `llm.chat(...)` in `streaming(title)`.
- `presentation/base.py` gained Rich-free interface methods needed by migrated
  paths: `render_section`, `render_marked_line`, `activity`, `reset_activity`,
  `toggle_tool_activity`, and `apply_theme`.
- `presentation/legacy.py` implements those methods as lazy delegation to the
  existing `ui` helpers and keeps `_LegacyStreamingDisplay` behavior aligned:
  visible terminal streaming uses Rich `Live`+`Spinner`+`Group`; visible
  non-terminal streaming starts no display and drops chunks; non-visible
  streaming/activity path wraps `ui.activity` and updates label/detail with
  chunks ignored.
- `cli.py::_run_interactive_agent` now gets the presenter once and routes the
  centered header and session persistence/resume informational/error lines
  through `render_header` and `command_output` (styles preserved). CLI flag
  parsing, distribution commands, and session services are unchanged.
- `tests/test_presentation.py` extends the recording fake presenter to the
  expanded protocol and adds graph-node/CLI recording tests: visible and
  non-visible streaming chunk delivery, chat fallback, conversation and project
  final reports, verification outputs, agent-loop activity/tool activity,
  user-input command/task paths, CLI header/session notices, legacy delegation
  for new methods, and an AST/source check that graph nodes no longer import
  Rich or direct `ui` rendering helpers. Interface purity checks remain green.

## Files Changed
- `src/coding_agent/graph/nodes.py`
- `src/coding_agent/cli.py`
- `src/coding_agent/presentation/base.py`
- `src/coding_agent/presentation/legacy.py`
- `tests/test_presentation.py`
- `docs/opentui/tasks/TASK-005.md`
- `docs/opentui/TASK_BOARD.md`
- `docs/opentui/CURRENT_TASK.md`
- `docs/opentui/PROGRESS_LOG.md`
- `docs/opentui/ARCHITECTURE.md`

## Test Results
- `uv run python -m unittest tests.test_presentation -v` -> Ran 32 tests in
  0.250s, OK, exit 0.
- `uv run python -m unittest tests.test_presentation tests.test_ui
  tests.test_llm_output tests.test_conversation_routing
  tests.test_workflow_outcomes tests.test_cli_loop
  tests.test_persistent_sessions tests.test_undo_command
  tests.test_task_state_reset tests.test_architecture tests.test_agent_loop`
  -> Ran 157 tests in 22.418s, OK, exit 0.
- `uv run python -m unittest discover -s tests` -> Ran 559 tests in 149.673s,
  OK (skipped=2), exit 0 (baseline 545; +14 new tests, no regressions).

## Remaining Issues
- Input prompts, approval/confirmation request routing, command service
  extraction, runtime tool lifecycle events, JSONL bridge, and frontend
  integration remain future tasks (TASK-006+).
- TASK-028/029/030 remain TODO with unmet dependencies; genuine Windows ARM64
  renderer verification is tracked by TASK-031 and no ARM64 support is claimed.

## Completion
- Status: DONE
- Completed date: 2026-12-25
- Commit: none (uncommitted working-tree changes)
