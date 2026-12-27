# TASK-024: Build session and slash-command UI surfaces

## Status
DONE

## Objective
Implement frontend session management surfaces (list/new/resume/delete status)
and slash-command discovery/palette/result display using existing backend
command and session protocol operations.

## Context
HashCode currently supports `/help`, `/theme`, `/mode`, `/thinking`, `/activity`,
`/tools`, `/status`, `/undo`, `/clear`, `/exit` and CLI session flags. The new
frontend must expose these capabilities without reimplementing business logic;
Python handles commands and storage.

## Dependencies
- TASK-017, TASK-019, and TASK-021 must be DONE.

## Scope
### Included
- Command palette/completion surface (e.g., Ctrl+P and `/` suggestions) showing
  available slash commands and descriptions, filtering, keyboard selection and
  insertion/submission; invoking backend `command` request with correlation.
- Command feedback/history rendering (help text, theme/mode status, errors,
  unknown command messages) from backend responses/events.
- Session UI: list sessions with active indicator, create new session, resume
  selected session, delete with explicit confirmation, loading/empty/error
  states, session metadata display from backend events.
- Update theme/mode display through existing state updates; `/theme` selection
  uses backend command semantics (no frontend-only persistence).
- Tests for palette filtering/navigation/invocation, command feedback, session
  list/new/resume/delete flows and confirmations.

### Excluded
- Backend command/session implementation (TASK-007/014).
- Theme token definitions (TASK-018) and switching core (TASK-018/026).
- Transport/client implementation (TASK-016/026) beyond callback interfaces.
- Changing existing slash-command semantics.

## Relevant Files
- New `ui/src/components/Commands/*`, `ui/src/components/Session/*`
- `ui/src/components/Composer/*` (integration hook only, coordinate with TASK-021)
- `ui/src/state.ts`, `ui/src/protocol.ts`
- `src/coding_agent/runtime/commands.py` / session service as behavior reference
- Tests

## Implementation Requirements
- Do not duplicate command parsing/side effects in TypeScript; send command
  name/argument with correlation ID and render backend result/events.
- Unknown commands/errors are displayed from backend responses.
- Session delete requires explicit confirmation; do not optimistically remove
  sessions before backend success.
- Keyboard shortcuts must not conflict with composer/approval/global handlers;
  document precedence.

## Acceptance Criteria
- [x] Command palette/completion invokes all existing slash commands through
      backend callbacks and displays results/errors.
- [x] Session list/new/resume/delete UI works from backend state with pending/
      error/empty handling and confirmation.
- [x] No command/session business logic is duplicated in frontend.
- [x] Tests cover palette, command feedback, session flows, and confirmations;
      typecheck/tests pass.

## Testing Requirements
- [x] Add component/handler tests with injected backends/callbacks.
- [x] Run `cd ui; npx tsc --noEmit` and UI tests.

## Implementation Notes
Added command discovery/palette/filter/argument parsing and command feedback
views with injected backend callbacks. Added session manager list/loading/
empty/error states and explicit two-step delete confirmation. State stores
session lists, command results, loading/error metadata and handles
session_list/session_deleted/command_result protocol events. Python remains
authoritative for command parsing and session operations.

## Files Changed
- `ui/src/components/Commands/*`
- `ui/src/components/Session/*`
- `ui/src/components/index.ts`
- `ui/src/app/App.tsx`
- `ui/src/app/AppShell.tsx`
- `ui/src/state.ts`
- `ui/src/state.test.ts`
- task-management records

## Test Results
- `cd ui; npm run typecheck` — PASS
- `cd ui; npm test` — PASS, 16 test files and 132 tests
- Existing Bun smokes — PASS

## Remaining Issues
Transport wiring remains TASK-026.

## Completion
- Status: DONE
- Completed date: 2026-12-27
- Commit: none
