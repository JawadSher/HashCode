# TASK-027: Add frontend component and interaction test suite

## Status
DONE

## Objective
Add a comprehensive automated OpenTUI frontend test suite covering rendering
and interaction requirements from `UI_UPGRADE.md` section 13, running under the
supported runtime, and fix regressions it reveals.

## Context
Individual component tasks add focused tests, but the final acceptance requires
verified coverage of welcome, conversation, composer, streaming, tool activity,
approvals, keyboard shortcuts, scrolling, resize, themes, and error states
through the actual components/renderer.

## Dependencies
- TASK-019, TASK-020, TASK-021, TASK-022, TASK-023, TASK-024, TASK-025, and
  TASK-026 must be DONE.
- Requires the supported runtime from TASK-002.

## Scope
### Included
- Inspect OpenTUI 0.9.19 testing APIs (`@opentui/core/testing` / React test
  helpers) and configure Vitest test environment as needed for rendering tests.
- Suite covering: welcome/header render; conversation rendering and updates;
  composer typing/submission/newline; streaming deltas; tool activity
  lifecycle/toggle; approval interaction/typed deletion confirmation; keyboard
  shortcuts/palette; scrolling stick/unstick; terminal resize/narrow layouts;
  theme switching; error/loading states; backend wiring with fake transport.
- Deterministic fixtures (test-only), screen snapshots/assertions robust across
  terminals, cleanup of renderers/timers to avoid open handles.
- Fix component bugs within frontend scope; record out-of-scope issues.

### Excluded
- Backend bridge integration tests (TASK-015) and installed Windows E2E
  (TASK-029).
- New product features not required by the spec.

## Relevant Files
- `ui/src/**/*.test.ts(x)`, `ui/vitest.config.*`, `ui/package.json`
- Components/hooks/state under `ui/src/`
- OpenTUI testing utilities in `ui/node_modules/@opentui`

## Implementation Requirements
- Tests must run actual renderer/component code, not only pure helpers, for the
  required UI behaviors.
- Avoid flaky timing; use deterministic mocked streams/timers where appropriate.
- Tests must pass on Windows with the chosen supported runtime and clean up
  processes/handles.
- Do not weaken assertions or skip failing tests to claim pass; fix code or
  report blocker.

## Acceptance Criteria
- [x] Automated suite covers all listed frontend categories using actual
      components/renderer.
- [x] All frontend tests pass under the documented supported runtime; typecheck
      and pure Vitest tests pass.
- [x] No leaked handles/timers/processes or terminal state corruption.
- [x] Any failures found are fixed in-scope or recorded clearly.

## Testing Requirements
- [x] Run the full frontend test suite under the supported runtime at least
      twice for flakiness.
- [x] Run `npx tsc --noEmit` and record exact results/commands.

## Implementation Notes
Added `scripts/test-renderer.tsx`, a real in-memory native OpenTUI React
renderer suite covering overview/conversation/tool/error rendering, narrow and
resized layouts, composer submission, and approval rendering. Existing focused
Vitest suites cover welcome/header, streaming/state, tools, approvals, palette,
sessions, scrolling, themes, loading/errors, and fake transport actions.
Added `bun run test:renderer`.

## Files Changed
- `ui/scripts/test-renderer.tsx`
- `ui/package.json`
- task-management records

## Test Results
- `cd ui; npx tsc --noEmit` — PASS
- `bun x vitest run` — PASS twice: 18 files, 138 tests
- `bun run test:renderer` — PASS twice
- Existing React act warnings are emitted by the headless test renderer for
  mounted stateful components; they did not fail either run.

## Remaining Issues
TASK-027's native renderer script has act warnings from OpenTUI test-utils;
renderer exits cleanly and suites pass. No in-scope failures were found.

## Completion
- Status: DONE
- Completed date: 2026-12-27
- Commit: none
