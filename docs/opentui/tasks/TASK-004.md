# TASK-004: Add Python presentation interface and legacy Rich adapter

## Status
DONE

## Objective
Introduce an explicit Python presentation boundary (render/report/status/
streaming/tool/approval/request methods) with a legacy Rich/prompt_toolkit
adapter so graph and runtime code can stop hardcoding terminal behavior.

## Context
`graph/nodes.py`, `permissions/approval.py`, `runtime/agent_loop.py`, and
`cli.py` directly import Rich/prompt_toolkit UI utilities. A backend bridge
cannot reuse those paths because stdout must carry only JSONL. The first step
is a neutral interface plus an adapter that preserves current CLI behavior.

## Dependencies
- TASK-001 must be DONE.

## Scope
### Included
- New Python package/module (suggested `src/coding_agent/presentation/`) with:
  - Typed event/data objects and a `Presentation` protocol/interface covering
    header, user/assistant/error output, status, streaming chunks, tool
    activity, task summary, verification, final report, command output/clear,
    and request/approval hooks (request hooks may be refined by TASK-006).
  - A default/context accessor (e.g., contextvar + get/set/reset or factory) so
    nodes/runtime can resolve the active presenter without global duplication.
  - A `LegacyRichPresentation` adapter that delegates to existing
    `coding_agent.ui.*` without changing rendered output behavior.
- Unit tests using a fake presentation and/or injected console.

### Excluded
- Refactoring callers (TASK-005/006/007/008).
- JSONL serialization/backend process (TASK-010+).
- Changing existing UI behavior, themes, or command semantics.

## Relevant Files
- New files under `src/coding_agent/presentation/`
- `src/coding_agent/ui/*`, `graph/nodes.py`, `permissions/approval.py`,
  `cli.py` (inspection only)
- New tests under `tests/`

## Implementation Requirements
- Interface module must not import Rich or prompt_toolkit.
- Keep adapter behavior identical to current Rich/prompt_toolkit output; no
  duplicate business logic (approval decisions, permission checks, validation
  stay in existing modules).
- Design methods suitable for both synchronous legacy CLI and a future JSONL
  adapter that waits on correlated frontend responses.
- Keep default behavior working when no custom presentation is explicitly
  installed.
- Thread-safety expectations for a backend worker thread must be documented.

## Acceptance Criteria
- [x] Presentation interface and legacy adapter exist with typed methods and
      documented ownership boundaries.
- [x] Legacy adapter tests show delegation for rendering, status, streaming,
      and request/approval paths without touching real terminals.
- [x] No graph/runtime behavior changes occur in this task.
- [x] Focused tests and existing UI/approval tests pass.

## Testing Requirements
- [x] Add unit tests for interface/adapter behavior.
- [x] Run focused existing tests for `tests/test_ui.py` and approval-related
      tests.
- [x] Run full Python test suite if shared imports/behavior require it, and
      record actual results.

## Implementation Notes
- Created `src/coding_agent/presentation/` with three modules:
  - `base.py`: the UI-agnostic interface. Defines `Presentation`
    (`@runtime_checkable` Protocol) with typed methods grouped by
    responsibility — session frame (header/`begin_conversation`/
    `position_composer`/`clear`), conversation output (`render_user_message`,
    `render_response`, `render_markdown`, `render_error`, `status`), reports
    (`render_verification`, `render_task_summary`, `render_final_report`,
    `render_tool_activity`, `render_command_palette`, `render_approval`),
    command output (`command_output`), streaming (`streaming(title,
    visible)` returning a `StreamingDisplay` context-manager protocol with
    `append`/`update`), and blocking request hooks (`request_input`,
    `request_approval`). Also defines `ToolActivityEntry` and
    `CommandPaletteEntry` TypedDicts and a `ContextVar`-based accessor
    (`get_presenter`/`set_presenter`/`reset_presenter` +
    `default_presenter_factory`). No Rich/prompt_toolkit imports; AgentState/
    ApprovalRequest/ApprovalOutcome are TYPE_CHECKING-only.
  - `legacy.py`: `LegacyRichPresentation` adapter + `_LegacyStreamingDisplay`.
    Pure delegation to existing `coding_agent.ui` functions (imports are
    lazy, inside methods). `streaming` mirrors `graph/nodes.py::
    _chat_with_events`: visible+terminal path uses Rich `Live`+`Spinner`+
    `Group`; otherwise wraps `ui.activity` and drops appended chunks exactly
    like the current fallback. `request_approval` delegates to
    `ApprovalManager().prompt(request, input_fn=...)` so all decision logic
    stays in the permissions layer. `request_input` delegates to
    `ui.prompts.prompt_input(prompt, kind=kind)`.
  - `__init__.py`: re-exports the interface surface only; the adapter is
    exposed lazily via module `__getattr__` so importing the package never
    loads Rich/prompt_toolkit.
- Ownership boundaries, per-method semantics, and thread-safety expectations
  (backend worker thread, per-context presenters, one-writer-at-a-time,
  blocking request hooks) are documented in `base.py`'s module docstring.
- Default behavior preserved: with no presenter installed,
  `get_presenter()` returns the legacy adapter.
- No graph/runtime/CLI/approval code was modified; the new package is not yet
  referenced by any caller (refactors are TASK-005..008).

## Files Changed
- `src/coding_agent/presentation/__init__.py` (new)
- `src/coding_agent/presentation/base.py` (new)
- `src/coding_agent/presentation/legacy.py` (new)
- `tests/test_presentation.py` (new, 18 tests)
- `docs/opentui/tasks/TASK-004.md`, `docs/opentui/TASK_BOARD.md`,
  `docs/opentui/CURRENT_TASK.md`, `docs/opentui/PROGRESS_LOG.md`,
  `docs/opentui/ARCHITECTURE.md`

## Test Results
- `uv run python -m unittest tests.test_presentation -v` -> Ran 18 tests,
  OK, exit 0.
- Focused existing tests:
  `uv run python -m unittest tests.test_ui tests.test_permissions
  tests.test_permission_engine` -> Ran 55 tests, OK, exit 0.
- Full suite: `uv run python -m unittest discover -s tests` -> Ran 545
  tests in ~109s, OK (skipped=2), exit 0. Baseline was 527; +18 new
  presentation tests, no regressions.
- No frontend/TS changes; `ui/` untouched in this task.

## Remaining Issues
- `graph/nodes.py` and `permissions/approval.py` still call `coding_agent.ui`
  directly; routing them through the presentation interface is TASK-005
  (rendering/streaming) and TASK-006 (input/approvals/request broker).
- Request hooks are designed for a future JSONL adapter (block on correlated
  frontend responses); refinement is scoped to TASK-006.
- The `StreamingDisplay.append` visible path is exercised only via the
  non-terminal fallback in tests (Rich `Live` requires a TTY); full visible
  streaming verification lands with TASK-005/TASK-012 wiring.

## Completion
- Status: DONE
- Completed date: 2026-12-24
- Commit: none (uncommitted working-tree changes)
