# TASK-023: Build approval interface with correlated decisions and typed deletion confirmation

## Status
TODO

## Objective
Implement an interactive approval panel for backend approval requests that
shows all decision details, offers once/session/reject choices, enforces exact
typed deletion confirmation in the UI, and submits correlated responses through
injected callbacks.

## Context
`ApprovalRequest` includes stage, tool, target, reason, preview, diff, risk,
and required deletion confirmation depending on file/folder/project. Python
remains authoritative for all approval/permission decisions; the UI must not
bypass or auto-answer them.

## Dependencies
- TASK-017 and TASK-019 must be DONE.

## Scope
### Included
- Approval panel/modal component rendering prompt/stage/tool/target/reason,
  bounded diff/preview rendering, risk indicator, and available choices
  (allow once, allow for session when permitted, reject; show clear default).
- Keyboard interaction (arrow/tab selection, Enter confirm, Esc reject) using
  documented OpenTUI APIs; focus handling; no accidental approval on stray keys.
- Typed deletion challenge UI for `delete_file`/`delete_folder`/`delete_project`
  matching backend requirements: file requires yes/no confirmation; folder
  requires exact `DELETE`; project requires exact `DELETE <project name>`;
  submit disabled/invalid until exact text matches; final validation remains in
  Python.
- Correlated `approval_response` payload with request ID, choice, and typed
  confirmation text; pending/disabled state until resolution event/result;
  multiple/queued request handling as modeled in state.
- Tests for choices, keyboard behavior, typed challenge matching/rejection,
  details/diff rendering, pending state, and inline approval requests (if
  supported by protocol).

### Excluded
- Backend approval policy/decision logic (already in Python; no bypass).
- Transport wiring (TASK-026) except injected callback contract.
- Generic command palette/session UI (TASK-024).

## Relevant Files
- New `ui/src/components/Approval/*`
- `ui/src/state.ts`, `ui/src/protocol.ts` approval types from TASK-003
- `src/coding_agent/permissions/approval.py` (behavior reference only)
- Tests

## Implementation Requirements
- Never auto-approve, preselect destructive approval, or allow reject/allow
  without explicit user action.
- Never send a typed deletion confirmation that does not exactly match the
  required challenge; UI validation is convenience, backend validation is
  mandatory.
- Use theme tokens for diff colors/status and safe bounded text rendering.
- Keep component independent of transport; invoke typed callback from app layer.

## Acceptance Criteria
- [ ] Approval panel renders all request details and choices and calls the
      callback with request ID and exact decision.
- [ ] Session choice is hidden/disabled when not allowed by request choices or
      backend capability.
- [ ] Typed deletion challenges match Python rules exactly for file/folder/
      project and cannot be bypassed via blank/partial text.
- [ ] Keyboard and pending/resolved states are tested; typecheck/tests pass.

## Testing Requirements
- [ ] Add component/handler tests for approval choices, keyboard interaction,
      typed confirmations, pending state, and diff/preview safety.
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
