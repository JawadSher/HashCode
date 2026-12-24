# TASK-010: Implement Python JSONL bridge transport and request correlation

## Status
TODO

## Objective
Implement the Python-side private JSONL transport: protocol serialization and
validation, thread-safe monotonic outbound sequence and message IDs, request/
correlation bookkeeping, malformed-input tolerance, and strict stdout isolation.

## Context
The backend must speak the same versioned protocol as `ui/src/protocol.ts` over
stdin/stdout with stdout reserved exclusively for protocol frames. Approval and
input requests require correlating frontend responses with waiting backend
calls. This task builds transport independent of full LangGraph integration.

## Dependencies
- TASK-003, TASK-004, and TASK-006 must be DONE.

## Scope
### Included
- New backend protocol module matching the TASK-003 schema for backend events
  and frontend commands, with runtime validation in Python.
- JSONL reader that handles partial frames/arbitrary chunking, blank lines,
  malformed JSON, invalid envelopes, unknown types, oversized lines, and EOF
  without crashing the host.
- Thread-safe writer assigning monotonic sequence numbers, message IDs, and
  correlation IDs; writes only one-line JSON to the dedicated protocol stream.
- Request registry/broker mapping pending request IDs to waitable results so
  frontend responses (input/approval/command) resolve backend requests; cancel
  pending requests on EOF/shutdown.
- Presentation/request adapter skeleton that emits protocol events and blocks on
  correlated command/approval responses when wired to the broker.
- Tests using in-memory streams/queues; no real graph required.

### Excluded
- Running the LangGraph application and slash command semantics (TASK-011).
- Streaming LLM integration (TASK-012).
- Cancellation semantics across runtime (TASK-013) and session operations
  (TASK-014).
- Frontend transport (TASK-016).

## Relevant Files
- New module(s) under `src/coding_agent/backend/` or `bridge/`
- `src/coding_agent/presentation/*`
- `tests/` (new protocol/bridge transport tests)

## Implementation Requirements
- Protocol output stream must be injectable; production uses the original
  process stdout while all diagnostics/logging go to stderr. Do not let Rich or
  stray `print` calls touch protocol stdout in backend mode.
- Never use `events.jsonl` as the transport.
- Writer must be safe from worker threads and emit complete lines atomically.
- Reader must ignore malformed/invalid lines without raising to callers and
  provide a way to log diagnostics to stderr.
- Resolver timeouts/EOF must unblock waiting requests deterministically.
- Keep module import side-effect free.

## Acceptance Criteria
- [ ] Python protocol validation mirrors the TASK-003 contract and rejects
      malformed/invalid frames gracefully.
- [ ] Writer produces valid monotonic JSONL; reader handles split/combined
      frames and invalid input without crashing.
- [ ] Correlated request/response resolution works across threads and cleans up
      pending requests on EOF/shutdown.
- [ ] Tests capture protocol stdout and prove diagnostics/malformed input never
      corrupt emitted JSONL.
- [ ] Existing Python test suite remains green.

## Testing Requirements
- [ ] Add tests for serialization, validation, chunked framing, malformed input,
      sequence monotonicity, correlation resolution/timeouts, EOF cleanup, and
      stdout isolation.
- [ ] Run focused tests plus full Python test suite.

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
