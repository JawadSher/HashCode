# TASK-026: Wire frontend application to backend transport and remove static shell data

## Status
DONE

## Objective
Connect the complete OpenTUI React application to the Python backend through the
TASK-016 transport client and TASK-017 reducer, so all views render real
backend events and all user actions send real correlated commands.

## Context
Components built in earlier tasks are state/prop-driven but not connected. The
`main.tsx` shell still owns static local state and no backend process. This task
makes the OpenTUI frontend a real client of the Python runtime while preserving
legacy CLI behavior and keeping backend stdout private.

## Dependencies
- TASK-016, TASK-017, TASK-020, TASK-021, TASK-022, TASK-023, TASK-024, and
  TASK-025 must be DONE.

## Scope
### Included
- `useBackend`/app controller wiring transport client to reducer dispatch and
  command methods: send message, command invocation, approval response,
  cancel, session operations, shutdown.
- Spawn/launch configuration for backend Python command (configurable via env/
  options for dev; packaging-specific location wired in TASK-028), working
  directory propagation, stderr diagnostics handling.
- Handshake (`hello`) initialization for model/provider/mode/theme/cwd/session;
  connection loading/error states; send disabled until ready.
- Map all events into state and UI: streaming, tool activity, approval queue
  modal, statuses, errors, final reports, session/theme updates.
- Keyboard global bindings such as Ctrl+C/cancel/shutdown with clean child
  process cleanup on normal exit, Ctrl+C, uncaught error, and unmount; avoid
  double shutdown; restore terminal state via renderer cleanup.
- Remove static local shell state/placeholder message data and uncontrolled
  textarea remnants; leave no mock backend events in production.
- Integration tests with injected fake transport covering send/event/approval/
  cancel/shutdown flows, loading/error states, cleanup.

### Excluded
- Changing backend protocol/bridge semantics (earlier tasks; add follow-up if
  defect found).
- Runtime bundling/installer (TASK-028) and default CLI switch (TASK-030).
- Full comprehensive renderer suite (TASK-027) though targeted wiring tests are
  required here.

## Relevant Files
- `ui/src/main.tsx`, `ui/src/app/*`, new `ui/src/hooks/useBackend.ts`
- `ui/src/transport/*`, `ui/src/state.ts`, `ui/src/components/*`
- Backend launch helper/config
- Wiring tests

## Implementation Requirements
- Every UI interaction goes through protocol commands; backend remains source
  of truth for approvals/sessions/commands/tools.
- Use correlation IDs for approval/command/session responses; ignore stale or
  invalid events via transport/reducer.
- No direct filesystem/agent business logic in frontend.
- Guarantee child cleanup and no unhandled promise rejections on exit; don't
  swallow backend crash silently (surface error state).
- Do not change default `hashcode` CLI launch.

## Acceptance Criteria
- [x] App starts backend client, renders real hello/session/theme state, sends
      user messages, streams assistant text, displays tool activity and
      approvals, and sends correlated approval/cancel/command responses.
- [x] Connection errors, malformed backend output, backend exit, and shutdown
      are surfaced/handled cleanly without leaked child processes.
- [x] No static conversation/mock backend data remains in production frontend.
- [x] Wiring tests with fake transport pass; typecheck and Vitest pass; no
      legacy Python tests regress.

## Testing Requirements
- [x] Add integration tests for app controller/hook with fake transport covering
      startup, send, stream, tool, approval, command, cancel, shutdown, errors.
- [x] Run `cd ui; npx tsc --noEmit`, UI tests, and relevant backend tests.

## Implementation Notes
Added `useBackend` transport controller and wired the production `main.tsx`
root to `TransportClient`. The app now receives transport-backed state,
command/approval/session/cancel callbacks, handshake and connection/error
handling, and Ctrl+C cancel behavior. Production no longer renders mock
conversation data. Child cleanup is owned by transport hook cleanup.

## Files Changed
- `ui/src/hooks/useBackend.ts`, `useBackend.test.ts`
- `ui/src/main.tsx`
- `ui/src/app/App.tsx`
- task-management records

## Test Results
- `cd ui; npm run typecheck` — PASS
- `cd ui; npm test` — PASS, 18 test files and 138 tests
- `uv run python -m unittest tests.test_backend_bridge -v` — PASS, 53 tests

## Remaining Issues
Transport-specific runtime launch remains source/development configurable;
packaging location is TASK-028.

## Completion
- Status: DONE
- Completed date: 2026-12-27
- Commit: none
