# TASK-005: Route graph rendering and visible streaming display through presentation

## Status
TODO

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
- [ ] Graph output and visible streaming display use the presentation interface.
- [ ] Default/legacy CLI behavior is preserved (Rich header, response, errors,
      task summary, verification, tool activity, command outputs).
- [ ] No Rich imports/calls remain in graph nodes for migrated output, and the
      interface module stays Rich-free.
- [ ] Tests cover streaming chunk delivery through a recording presenter and
      legacy rendering happy paths.
- [ ] Relevant existing tests pass with no regression.

## Testing Requirements
- [ ] Add tests with a recording presentation for response/error/stream/final
      report/verification paths.
- [ ] Run existing `test_ui`, node/graph, streaming, and CLI tests.
- [ ] Run the full Python suite if shared rendering was changed broadly.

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
