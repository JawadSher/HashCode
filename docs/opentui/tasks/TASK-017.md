# TASK-017: Expand frontend state and reducer for full agent lifecycle

## Status
TODO

## Objective
Expand `ui/src/state.ts` into a complete immutable application state model and
reducer covering every protocol event deterministically, so all UI components
can render from real backend state.

## Context
The existing reducer only handles basic messages and status. Required UI
features need structured tool activity, approval requests/choices, sessions,
themes, errors, final reports, command feedback, and turn lifecycle state, with
strict sequence/ID handling.

## Dependencies
- TASK-003 must be DONE.

## Scope
### Included
- Typed `AppState` model including: connection/lifecycle state, session
  metadata and session list, messages (user/assistant streaming/tool/error/
  final report variants with stable IDs), tool activities keyed by call ID with
  status/summary/timestamps, pending approval request(s) and resolution state,
  status/detail/kind, errors (current/history as needed), command feedback,
  available themes/current theme, mode/model/provider/cwd, turn activity/busy
  state, `lastSequence`.
- Pure reducer handling all backend events from TASK-003, ignoring duplicate/
  invalid/older sequences, preserving order, stable IDs, no duplicate messages,
  streaming delta accumulation and completion, approval resolution cleanup,
  tool update/finish transitions, session/theme updates, command results,
  errors/cancellation/final reports.
- Selector/helper functions useful for components (e.g., pending approval,
  grouped tool activity) if needed; keep business logic out of frontend.
- Tests for every event type and edge/ordering case.

### Excluded
- Wiring to transport/hooks (TASK-026).
- Component markup/styling (TASK-019+).
- Theme color definitions (TASK-018).
- Reimplementing approval/session/command decisions in TypeScript; frontend
  only represents backend state.

## Relevant Files
- `ui/src/state.ts`, `ui/src/state.test.ts`
- `ui/src/protocol.ts` types
- Possibly new `ui/src/app/reducer.ts`/selectors if splitting is cleaner

## Implementation Requirements
- Keep reducer pure and immutable; no side effects, timers, or I/O.
- Never mark an approval or command successful locally before the matching
  correlated backend event/result; track pending request IDs.
- Preserve existing stable-ID/sequence guarantees; update existing tests if
  shape changes and add coverage.
- Unknown event types/versions must be safely ignored/no-op (protocol validator
  should reject first, but reducer stays defensive).
- Tool updates/ends for unknown IDs should create or safely ignore without
  crashing; document chosen behavior.

## Acceptance Criteria
- [ ] `AppState` represents all UI-relevant data from the protocol with clear
      types and initial state.
- [ ] `applyEvent` handles every event type with immutable, ordered, idempotent
      behavior and updates streaming/tool/approval/session/theme states.
- [ ] Comprehensive Vitest tests cover all event types, duplicates, out-of-order
      sequences, unknown IDs, error/cancel/final report, and approval lifecycle.
- [ ] `npx tsc --noEmit` and `npx vitest run` pass.

## Testing Requirements
- [ ] Extend `ui/src/state.test.ts` or add focused reducer test files.
- [ ] Run `cd ui; npx tsc --noEmit` and `cd ui; npx vitest run`.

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
