# TASK-025: Harden scrolling, resizing, and narrow-terminal behavior

## Status
TODO

## Objective
Make conversation scrolling, auto-stick behavior, terminal resizing, and
narrow/short terminal layouts robust across the full application, with tests for
the required edge cases.

## Context
The app must remain usable in real terminals at varying sizes. The existing
shell only toggles a compact flag; streaming, long messages, approvals, and
composer growth can otherwise cause overflow, lost controls, or scroll jumps.

## Dependencies
- TASK-020, TASK-021, TASK-022, and TASK-023 must be DONE.

## Scope
### Included
- Conversation scroll behavior: auto-stick to bottom on new messages/deltas only
  when user is already at bottom; preserve position when user scrolls up; expose
  clear keyboard/page controls supported by OpenTUI APIs; new-message indicator
  or safe scroll-to-bottom affordance if needed.
- Terminal resize handling with `useTerminalDimensions` across all regions:
  no overflow/clipping of composer, status bar, header, approval actions;
  bounded composer growth; long lines wrap safely.
- Narrow and short terminal thresholds: verify layout at representative sizes
  (e.g., 40x12, 56x18, 80x24, 120x40) and landscape/wide; ensure critical hints
  remain discoverable.
- Tests using OpenTUI test utilities/resize simulation where supported; pure
  layout helper tests as needed.
- Fix any flicker/scrolling regressions found in integration.

### Excluded
- New feature components or backend changes (unless a concrete layout bug
  requires a small fix, document it).
- Runtime packaging and Windows Terminal validation (TASK-028/029).

## Relevant Files
- `ui/src/components/Conversation/*`, `Composer/*`, `Approval/*`, `StatusBar/*`
- `ui/src/components/AppShell/*`, `ui/src/app/*`
- New `ui/src/hooks/useScroll.ts` if useful
- UI tests

## Implementation Requirements
- Use documented OpenTUI scrollbox/input APIs; inspect types before use.
- Do not trap keyboard focus in a way that breaks Esc/approval/composer; define
  focus precedence for normal vs approval/modal states.
- Ensure resizing redraws cleanly without throwing or leaving stale dimensions.
- Do not hide critical status/error/approval actions in compact mode.

## Acceptance Criteria
- [ ] Auto-stick works during streaming and stops when user scrolls up; scrolling
      back to bottom resumes it.
- [ ] Layout remains usable with no overflow/clipped controls at representative
      narrow/short and large dimensions.
- [ ] Resize during streaming/approval reflows cleanly.
- [ ] Tests cover scroll stick/unstick, resize, and narrow layouts; typecheck
      and UI tests pass.

## Testing Requirements
- [ ] Add resize/scroll tests with OpenTUI test utilities or deterministic view
      model tests where supported.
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
