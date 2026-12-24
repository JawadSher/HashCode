# TASK-006: Route interactive input, approvals, and confirmations through a request broker

## Status
TODO

## Objective
Replace direct prompt_toolkit/input approval and confirmation calls in graph,
permission, and undo paths with explicit request/response methods on the
presentation/request broker, preserving legacy prompts and all permission and
typed-deletion safety rules.

## Context
`nodes.user_input`, `nodes.request_approval`, `nodes._undo_session_changes`,
`permissions/approval.py`, and `prompts.py` directly call `prompt_input` or
render Rich approval blocks. A backend adapter must correlate these requests
with frontend responses and keep deletion confirmations exact.

## Dependencies
- TASK-004 and TASK-005 must be DONE.

## Scope
### Included
- Extend presentation/request interface with typed requests and results for:
  composer input, run approval, per-operation approval (stage/tool/preview/diff/
  choices once/session/reject/reason), typed deletion confirmation, and undo
  confirmation.
- Refactor `nodes.user_input` input acquisition, run approval, `request_approval`
  approval calls, `_undo_session_changes`, and `ApprovalManager` to use the
  broker/presentation when no explicit test `input_fn` is supplied.
- Legacy adapter uses existing `render_approval`, `prompt_input`, and
  prompt_toolkit behavior, pausing activities as before.
- Business rules remain in Python: exact `DELETE <project name>`, `DELETE`,
  yes/no parsing, session approval allowance, rejection reasons, EOF handling.
- Stable request IDs in request/result objects to support correlation later.

### Excluded
- Emitting JSONL messages / waiting on a child process (TASK-010+).
- Changing command parsing service (TASK-007).
- Weakening or bypassing any permission/approval checks.

## Relevant Files
- `src/coding_agent/presentation/*`
- `src/coding_agent/graph/nodes.py`
- `src/coding_agent/permissions/approval.py`, `permissions/engine.py`
- `src/coding_agent/ui/prompts.py`, `ui/components.py`, `ui/activity.py`
- Approval, undo, prompt, and node tests

## Implementation Requirements
- Preserve `input_fn` injection compatibility for existing tests and callers.
- Preserve typed deletion confirmation behavior and rejection/session-scope
  semantics exactly.
- Legacy prompt_toolkit remains usable in TTY sessions; non-TTY fallback works.
- No approval path may be auto-approved; model output can never answer a
  request. Denied/rejected calls keep existing denial envelopes/events.
- Request broker must be usable by a worker thread waiting for a response from
  another thread (document synchronization expectations).

## Acceptance Criteria
- [ ] All direct prompt/approval/confirmation calls in migrated paths go through
      the request broker interface.
- [ ] Legacy prompt behavior and approval/deletion rules are preserved.
- [ ] Tests cover composer input, run approval, once/session/reject approval,
      typed deletion stages (`DELETE`, `DELETE <project>`), EOF/cancel, and
      undo confirmation using a fake broker.
- [ ] Existing permission/approval/undo tests pass.

## Testing Requirements
- [ ] Add fake-broker tests for all request/result paths.
- [ ] Run existing approval, permission, undo, prompt, and CLI loop tests.
- [ ] Run full Python suite if approval/input plumbing changed broadly.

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
