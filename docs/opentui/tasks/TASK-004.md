# TASK-004: Add Python presentation interface and legacy Rich adapter

## Status
TODO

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
- [ ] Presentation interface and legacy adapter exist with typed methods and
      documented ownership boundaries.
- [ ] Legacy adapter tests show delegation for rendering, status, streaming,
      and request/approval paths without touching real terminals.
- [ ] No graph/runtime behavior changes occur in this task.
- [ ] Focused tests and existing UI/approval tests pass.

## Testing Requirements
- [ ] Add unit tests for interface/adapter behavior.
- [ ] Run focused existing tests for `tests/test_ui.py` and approval-related
      tests.
- [ ] Run full Python test suite if shared imports/behavior require it, and
      record actual results.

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
