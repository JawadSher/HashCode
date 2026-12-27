# TASK-022: Build tool activity, status bar, loading, and error components

## Status
DONE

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
- TASK-008, TASK-017, and TASK-019 (DONE).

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
- `ui/src/components/ToolActivity/*`, `StatusBar/*`, `Loading/*`, `Errors/*`
- `ui/src/components/AppShell/*`, `ui/src/state.ts`, `ui/src/utils/display.ts`
- `ui/src/app/App.tsx`
- `ui/scripts/smoke-status.tsx`
- Tests

## Implementation Requirements
- Never display raw private model reasoning or unbounded tool output; rely on
  backend bounded summaries only.
- Tool updates/ends with stable IDs update in place; preserve order of first
  appearance.
- Status bar/loading must be driven by `AppState`, not local fake timers/content.
- Use theme tokens only; no hardcoded colors.
- Record chosen unknown-ID behavior in reducer notes/tests.

## Acceptance Criteria
- [x] Tool activity, status bar, loading, and error components render all
      relevant state variants from real state props.
- [x] Activity list updates in real time by ID and supports collapsing/expanding
      details without losing entries.
- [x] Error/loading states are clear and do not break layout on narrow terminals.
- [x] Tests cover states/transitions/toggle/compact/error and pass with
      typecheck.

## Testing Requirements
- [x] Add render/unit tests for components and status/activity selectors.
- [x] Run `cd ui; npx tsc --noEmit` and UI tests.

## Implementation Notes
- Extended `AppState` in `ui/src/state.ts`:
  - `connection: ConnectionStatus` (`connecting` initially, `connected` after
    `hello`), plus `setConnectionStatus` for TASK-026 transport wiring.
  - `toolActivities: ToolActivity[]` keyed by stable call ID with `name`,
    `summary`, optional bounded-display `target`, status
    (`running` or protocol `ToolOutcome`), and optional `durationMs`.
  - `errors: AppError[]` with source `connection | protocol | backend`,
    message, optional code/detail, bounded to `MAX_ERROR_HISTORY` (20);
    `recordAppError`/`dismissAppError` helpers and `selectLatestError`.
  - Selector `selectRunningToolActivities`.
  - `tool_start` inserts/updates an activity as `running`; `tool_update`
    updates summary in place; `tool_end` maps `outcome` or `success` to
    `completed|failed|denied|blocked|cancelled`. Order is first appearance and
    duplicate IDs never duplicate entries. Unknown update/end IDs create a
    placeholder activity named `tool` rather than crashing.
  - Backend `error` events still append the conversation error message and now
    also record an `AppError` for the banner. Duration is not fabricated or
    timed locally; `durationMs` is optional data preserved when provided.
- Added `ui/src/utils/display.ts`:
  - `normalizeSingleLine`/`truncateDisplayText` strip control characters and
    cap display text with an ellipsis.
  - `formatDuration` formats ms/seconds/minutes and ignores invalid values.
- Added `ui/src/components/ToolActivity/`:
  - `ToolActivityPanelView` renders a collapsed summary header
    (`▸ Tool activity · …`) or expanded scrollbox list with bounded height
    (8 rows desktop, 4 compact); empty expanded state is explicit. Header
    toggles via `onMouseDown`/`onToggle`; `ToolActivityPanel` supports
    uncontrolled local toggle or controlled `expanded`/`onToggle` props for
    TASK-024 `/activity` wiring.
  - `ToolActivityItemView` renders symbol + status label (not color-only),
    name, bounded target, duration when provided, and bounded single-line
    summary using theme tokens. Wide summary/target caps 120/40 chars; compact
    caps 60/18 chars.
- Added `ui/src/components/StatusBar/`:
  - `connectionPresentation`/`turnPresentation` provide symbol + label + tone
    for all connection and agent/unknown statuses.
  - `buildStatusBarModel` produces bounded mode/model/provider/detail and
    truncated session ID (`session loading` when absent).
  - `StatusBarView` renders connection/turn/mode and detail on all widths; wide
    terminals also show provider/model/truncated session. Uses only theme tokens.
- Added `ui/src/components/Loading/LoadingIndicator.tsx`:
  - `selectLoadingKind` derives `connecting|thinking|streaming|tool|approval`
    purely from `AppState` (`responding` maps to streaming; disconnected/error
    has no loading).
  - `LoadingIndicatorView` renders static symbol + fixed status label using
    theme tokens; never uses `state.detail` or timers/private reasoning.
- Added `ui/src/components/Errors/ErrorBanner.tsx`:
  - `ErrorBannerView` renders latest error with source label (`Connection`,
    `Protocol`, `Backend error`), symbol, optional code, bounded wrapped message
    (compact: single truncated line and no detail line), optional detail, and
    optional `[dismiss]` mouse affordance.
  - `ErrorBanner` resolves explicit error or latest state error; `App` owns a
    local dismissed-error ID so dismissal hides the current error while new
    error IDs appear again.
- Integrated in `AppShell`/`App`: new optional `error`, `activity`, and
  `loading` slots plus `StatusBar` in the status slot; activity panel is mounted
  when tool activity exists. `ui/scripts/smoke-status.tsx` (`npm run
  smoke:status`) renders the real App wide/compact and an expanded panel.
- Updated `ui/scripts/smoke-conversation.tsx` viewport dimensions to account for
  the new composer/loading/status chrome while keeping all message variant
  assertions; TASK-025 remains responsible for scrolling/short-height polish.

## Files Changed
- `ui/src/utils/display.ts` (new)
- `ui/src/utils/display.test.ts` (new)
- `ui/src/state.ts`
- `ui/src/state.test.ts`
- `ui/src/components/ToolActivity/ToolActivity.tsx` (new)
- `ui/src/components/ToolActivity/ToolActivity.test.tsx` (new)
- `ui/src/components/ToolActivity/index.ts` (new)
- `ui/src/components/StatusBar/StatusBar.tsx` (new)
- `ui/src/components/StatusBar/StatusBar.test.tsx` (new)
- `ui/src/components/StatusBar/index.ts` (new)
- `ui/src/components/Loading/LoadingIndicator.tsx` (new)
- `ui/src/components/Loading/LoadingIndicator.test.tsx` (new)
- `ui/src/components/Loading/index.ts` (new)
- `ui/src/components/Errors/ErrorBanner.tsx` (new)
- `ui/src/components/Errors/ErrorBanner.test.tsx` (new)
- `ui/src/components/Errors/index.ts` (new)
- `ui/src/components/index.ts`
- `ui/src/app/App.tsx`
- `ui/src/app/AppShell.tsx`
- `ui/scripts/smoke-status.tsx` (new)
- `ui/scripts/smoke-conversation.tsx`
- `ui/package.json`
- `docs/opentui/tasks/TASK-022.md`
- `docs/opentui/TASK_BOARD.md`
- `docs/opentui/CURRENT_TASK.md`

## Test Results
- `cd ui && npm run typecheck` (`tsc --noEmit`): PASS
- `cd ui && npm test` (`vitest run`): PASS — 13 test files, 117 tests
  - New: `utils/display.test.ts`, `ToolActivity.test.tsx`,
    `StatusBar.test.tsx`, `LoadingIndicator.test.tsx`,
    `ErrorBanner.test.tsx`; extended `state.test.ts`.
- `cd ui && npx bun@1.5.0 scripts/smoke-status.tsx`: PASS —
  `OpenTUI status/activity smoke PASS` (wide App frame, expanded activity
  scrollbox bounds, compact 40-column frame).
- Re-ran existing smokes: `smoke-renderer`, `smoke-shell`, `smoke-composer`,
  `smoke-conversation` — all PASS.
- No Python backend files were changed by this task.

## Remaining Issues
None for TASK-022. Approval UI is TASK-023; `/activity` command/palette wiring
is TASK-024; transport/protocol error hookup is TASK-026; comprehensive
scrolling/short-terminal layout polish is TASK-025.

## Completion
- Status: DONE
- Completed date: 2026-12-27
- Commit: TASK-022 implementation commit
