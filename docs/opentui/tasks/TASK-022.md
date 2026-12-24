# TASK-022: Build tool activity, status bar, loading, and error components

## Status
TODO

## Objective
Implement real-time tool activity display, status bar, loading indicators, and
error state components driven by backend lifecycle events, with a collapsible
observable-activity view equivalent to the existing `/activity` behavior.

## Context
TASK-008 emits tool/status lifecycle events and TASK-017 stores them. The
legacy UI shows tool activity summarized after the loop and supports toggling
details via `/activity`/`/tools`/`/thinking`; the new UI needs a clearer live
activity list, status bar, and error/loading states.

## Dependencies
- TASK-008, TASK-017, and TASK-019 must be DONE.

## Scope
### Included
- Tool activity list/panel with per-call status (running/completed/failed/
  denied/blocked), name, bounded summary/target, duration if provided,
  expand/collapse details state, empty state.
- Status bar showing connection/turn state, mode, model/provider, session ID
  (truncated), and detail/status text; compact behavior for narrow terminals.
- Loading/spinner indicator for connecting/thinking/streaming/tool/approval
  states (no private reasoning content; use status labels only).
- Error component/banner for connection/protocol/backend errors with dismissal
  or latest-error display; doesn't crash other regions.
- Theme tokens, accessibility via symbols/labels not color-only.
- Tests for each state, activity transitions, toggle, compact status, error
  rendering.

### Excluded
- Backend event emission (TASK-008).
- Approval modal (TASK-023), command palette/session UI (TASK-024).
- Scrolling/resize edge polish beyond component behavior (TASK-025).
- Transport wiring (TASK-026).

## Relevant Files
- New `ui/src/components/ToolActivity/*`, `StatusBar/*`, `Loading/*`,
  `Errors/*`
- `ui/src/components/AppShell/*`, `ui/src/state.ts`, `ui/src/themes/*`
- Tests

## Implementation Requirements
- Never display raw private model reasoning or unbounded tool output; rely on
  backend bounded summaries only.
- Tool updates/ends with stable IDs update in place; preserve order of first
  appearance.
- Status bar/loading must be driven by `AppState`, not local fake timers/content.
- Use theme tokens only; no hardcoded colors.

## Acceptance Criteria
- [ ] Tool activity, status bar, loading, and error components render all
      relevant state variants from real state props.
- [ ] Activity list updates in real time by ID and supports collapsing/expanding
      details without losing entries.
- [ ] Error/loading states are clear and do not break layout on narrow terminals.
- [ ] Tests cover states/transitions/toggle/compact/error and pass with
      typecheck.

## Testing Requirements
- [ ] Add render/unit tests for components and status/activity selectors.
- [ ] Run `cd ui; npx tsc --noEmit` and UI tests.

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
