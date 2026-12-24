# TASK-013: Add cancellation and clean shutdown to backend bridge

## Status
TODO

## Objective
Make the Python backend bridge handle frontend `cancel`, `shutdown`, stdin EOF,
and interrupt signals safely: cancel outstanding LLM/tool work where possible,
resolve pending approval/input requests, emit terminal status/cancelled events,
and exit without leaked threads/processes or non-protocol stdout output.

## Context
The backend will run graph work on a worker thread while a reader thread parses
commands and waits on approval/input. Ctrl+C, frontend cancellation, and closing
pipes must not leave blocked waits, orphaned work, or corrupted protocol output.

## Dependencies
- TASK-011 must be DONE.

## Scope
### Included
- Add cooperative cancellation primitives checked at observable boundaries
  (before/after LLM calls, tool dispatch boundaries, waiting requests, streaming
  loop) without corrupting partial file writes or bypassing approval.
- Handle frontend `cancel` while a turn is running/waiting; emit status/
  cancelled events and return to an idle/ready state for the next input if
  session remains open.
- Handle `shutdown`, stdin EOF, SIGINT/KeyboardInterrupt, and backend fatal
  errors: resolve pending requests, stop reader/worker loops, join daemon/
  non-daemon threads with bounded timeouts, close streams, exit with clear code.
- Preserve existing audit log/session checkpoints best effort; do not leave a
  stuck prompt or unhandled Future.
- Legacy CLI Ctrl+C behavior remains unchanged.

### Excluded
- Frontend keyboard/UI cancellation presentation (TASK-021/026).
- Rewriting tool handlers that cannot be interrupted mid-write; document safe
  boundaries instead.
- Session protocol operations (TASK-014).

## Relevant Files
- Backend bridge modules from TASK-010/011
- `src/coding_agent/runtime/agent_loop.py`, `runtime/tool_executor.py`
- `src/coding_agent/llm.py`, `permissions/approval.py` if request cancellation
  hooks are needed
- Backend/cancellation tests

## Implementation Requirements
- Never abandon a side-effecting tool mid-write; cancellation is honored at
  documented safe boundaries and approval waits are interrupted promptly.
- `cancel` must not auto-approve or bypass permissions; pending approvals are
  rejected/cancelled with explicit outcome.
- Shutdown must be idempotent and safe when called from multiple paths.
- No traceback/diagnostic may be written to protocol stdout.

## Acceptance Criteria
- [ ] Closing stdin or sending shutdown exits promptly with no hung threads and
      clean process status; remaining stdout lines are valid JSONL.
- [ ] `cancel` while waiting for input, approval, LLM response, or between tool
      calls emits cancellation/status events and resolves pending waits.
- [ ] Cancellation does not mark an unsuccessful change as success or bypass
      permission/approval rules.
- [ ] Tests cover EOF, shutdown, cancel during fake blocking LLM/tool, repeated
      shutdown, and pending approval cancellation.
- [ ] Existing tests pass.

## Testing Requirements
- [ ] Add focused backend tests with blocking fake LLM/tool and pipe streams.
- [ ] Run backend, runtime, approval, and CLI tests; full Python suite.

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
