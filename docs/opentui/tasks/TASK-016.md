# TASK-016: Implement frontend transport client with JSONL framing and process lifecycle

## Status
TODO

## Objective
Create a typed TypeScript transport client that launches/connects to the Python
backend child process, parses its JSONL stdout with partial-frame handling,
validates messages, writes sequenced frontend commands, and manages child
lifecycle/errors/shutdown.

## Context
The OpenTUI app host owns the terminal and must spawn the Python backend with
private stdin/stdout pipes. The existing `ui/src/protocol.ts` only has basic
encode/decode helpers and no transport. The client must be testable without a
real renderer or Python process.

## Dependencies
- TASK-003 must be DONE.

## Scope
### Included
- Transport modules under `ui/src/transport/` (client + framing/validation
  helpers as appropriate).
- Backend process launch abstraction (actual Node/Bun child_process spawn in
  production; injectable process/stream interfaces for tests), with configurable
  Python command/args and working directory.
- Buffered stdout decoder handling arbitrary chunk splits, multiple lines per
  chunk, CRLF, blank lines, invalid JSON/validation failures (ignore/report
  without crashing), and flushing final complete line on EOF if valid.
- Outbound command writer: protocol version, monotonic sequence, unique message
  ID, optional correlation ID, single-line JSONL, EPIPE/write-error handling.
- Event callback dispatch, request/correlation ID helper, stderr diagnostics
  forwarding, exit/error callbacks, idempotent `shutdown()` sending shutdown and
  ensuring child termination cleanup (without destructive behavior for tests).

### Excluded
- React hooks/wiring into app (TASK-026).
- Rendering UI or state reducer changes (TASK-017).
- Bundling/locating Python or JS runtime in packaging (TASK-028; use
  configurable launch command for now).
- Actual backend implementation (TASK-010+).

## Relevant Files
- `ui/src/protocol.ts` (from TASK-003)
- New `ui/src/transport/*`
- `ui/src/transport/*.test.ts`, `ui/tsconfig.json`, `ui/package.json`

## Implementation Requirements
- Do not assume chunk boundaries align with lines or UTF-8 code points; use a
  safe decoder/stream approach (e.g., TextDecoder/string buffering).
- Strictly validate incoming envelopes/payloads before emitting to callbacks.
- Handle duplicate/out-of-order sequence numbers at the transport or callback
  boundary consistently with the reducer contract; document which layer owns
  ordering.
- No blocking synchronous I/O in tests; use fake streams with deterministic
  flushing.
- No protocol messages on stdout from the frontend process itself.

## Acceptance Criteria
- [ ] Transport spawns/attaches to an injectable process, parses chunked and
      batched JSONL frames, and forwards only validated backend events.
- [ ] Malformed lines/invalid payloads do not crash and are observable as
      diagnostics.
- [ ] Commands are emitted as valid sequenced JSONL with unique IDs and
      correlation support.
- [ ] EOF/error/exit are surfaced; shutdown is idempotent and cleans up.
- [ ] Tests cover framing splits, multiple frames, partial UTF-8 if applicable,
      malformed data, writes, shutdown, and process errors; typecheck and
      existing Vitest tests pass.

## Testing Requirements
- [ ] Add Vitest tests using fake child/streams.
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
