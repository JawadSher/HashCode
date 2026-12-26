# TASK-010: Implement Python JSONL bridge transport and request correlation

## Status
IN_PROGRESS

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
- [x] Python protocol validation mirrors the TASK-003 contract and rejects
      malformed/invalid frames gracefully.
- [x] Writer produces valid monotonic JSONL; reader handles split/combined
      frames and invalid input without crashing.
- [x] Correlated request/response resolution works across threads and cleans up
      pending requests on EOF/shutdown.
- [x] Tests capture protocol stdout and prove diagnostics/malformed input never
      corrupt emitted JSONL.
- [x] Existing Python test suite remains green.

## Testing Requirements
- [x] Add tests for serialization, validation, chunked framing, malformed input,
      sequence monotonicity, correlation resolution/timeouts, EOF cleanup, and
      stdout isolation.
- [x] Run focused tests plus full Python test suite.

## Implementation Notes
- Added import-side-effect-free `src/coding_agent/backend/` package with no
  Rich, prompt_toolkit, or LangGraph imports and no dependency on
  `events.jsonl`:
  - `protocol.py` mirrors `ui/src/protocol.ts` (version 1 constants, enums,
    required-field/optional-field/enum/choice/array checks, direction-aware
    validation, sequence checks, required correlation IDs, `ValidationResult`
    with `ok`/`value`/`error`/`issues`, and `ProtocolValidationError`).
    `parse_protocol_line`/`decode_*` return failure results instead of raising
    on malformed JSON (including deep nesting), non-JSON constants, invalid
    envelopes, wrong direction, or invalid payloads. `encode_*` validates,
    rejects non-JSON-serializable values/NaN/Infinity as
    `ProtocolValidationError`, escapes CR/LF via JSON string encoding, and
    emits one compact newline-terminated line with deterministic fallback
    message IDs (`msg-<sequence>-<type>`).
  - `transport.py` provides `JsonlWriter` and `JsonlReader`. The writer uses
    an injectable stream and lock, assigns monotonic sequence numbers and
    message/correlation IDs, validates before writing (validation failures do
    not consume a sequence number), writes and flushes each complete line
    atomically from any worker thread, and wraps stream failures as
    `TransportWriteError` (advancing the sequence once a line reached the
    stream). The reader incrementally accepts arbitrary `str`/`bytes` chunks
    with a UTF-8 incremental decoder, skips blank lines, ignores malformed
    JSON, invalid envelopes/unknown/wrong-direction types, sequence
    violations, and oversized lines with diagnostics recovery across chunks,
    enforces monotonic sequence by default (`enforce_sequence=False` opt-out),
    flushes a final unterminated line on EOF, ignores data after EOF, and
    exposes `read_stream`. `log_diagnostic_stderr`/`stderr_diagnostics` send
    diagnostics to stderr; `default_protocol_stream` lazily returns the
    process stdout and `isolated_process_stdout` redirects stray
    `print`/`sys.stdout` output to the diagnostic stream while yielding the
    dedicated protocol stream.
  - `registry.py` provides `BridgeRequestRegistry` over the existing
    `RequestBroker` with request kinds, aliases (resolution before or during a
    wait), metadata snapshots, oldest-matching resolution, per-request
    cancel/discard, timeout preservation for late replies, `cancel_all`, and
    `close`/`shutdown` which cancel pending waits, reject new registrations,
    and clear registry bookkeeping. `RequestBrokerClosedError`,
    `RequestCancelledError`, and `RequestTimeoutError` unblock waiters
    deterministically.
  - `presentation.py` provides `JsonlPresentation`, a `Presentation` skeleton
    emitting protocol events for conversation output, errors, status, theme
    updates, final reports, tool lifecycle, agent status, and lazy
    `assistant_start`/`assistant_delta`/`assistant_end` streaming (no events
    unless `append` is called). Approval/confirmation request methods register
    pending requests before emitting `approval_required` with
    `messageId = request_id`, then block until a correlated
    `approval_response` resolves them; offered choices are enforced per
    request kind (unoffered choices become `reject`), deletion challenges
    carry kind/expected text, and `approval_resolved` is emitted on every
    outcome. Timeouts, EOF, and frontend cancellation return deterministic
    typed results (`eof`/`cancelled`) and unblock waits; requests after EOF
    fail immediately. `send_message` resolves the matching/oldest pending
    composer input, `command` resolves a correlated or oldest pending command
    request, and frontend `shutdown` cancels pending requests while leaving
    the registry open (full shutdown/cancellation semantics remain TASK-013).
    `request_approval` delegates legacy callers through `ApprovalManager`
    with `presenter_scope(self)` so approval parsing/rules stay in
    `permissions/approval.py`.
- Added `presenter_scope(presenter)` to `presentation/base.py` and exported it
  from `presentation/__init__.py` for scoped presenter binding.
- Existing CLI behavior, flags, legacy Rich adapter, graph/runtime behavior,
  and `events.jsonl` independence are unchanged; no graph wiring or runtime
  protocol emission was added in this task.

## Files Changed
- `src/coding_agent/backend/__init__.py` (new)
- `src/coding_agent/backend/protocol.py` (new)
- `src/coding_agent/backend/transport.py` (new)
- `src/coding_agent/backend/registry.py` (new)
- `src/coding_agent/backend/presentation.py` (new)
- `src/coding_agent/presentation/base.py` (`presenter_scope`)
- `src/coding_agent/presentation/__init__.py` (export `presenter_scope`)
- `tests/test_backend_bridge.py` (new, 53 tests)
- `docs/opentui/tasks/TASK-010.md`, `docs/opentui/TASK_BOARD.md`,
  `docs/opentui/CURRENT_TASK.md`, `docs/opentui/PROGRESS_LOG.md`,
  `docs/opentui/ARCHITECTURE.md`

## Test Results
- `uv run python -m unittest tests.test_backend_bridge -v` -> 53 tests, OK.
- `uv run python -m unittest discover -s tests` -> Ran 680 tests in 133.970s,
  OK (skipped=2) (baseline 627; +53 new tests, no regressions).

## Remaining Issues
None in TASK-010 scope. Wiring the backend adapter to the LangGraph runtime,
slash commands, `hello`/`command_result`/session protocol events, streaming LLM
output, full cancellation/shutdown semantics, and frontend transport remain
TASK-011, TASK-012, TASK-013, TASK-014, and TASK-016 respectively. The backend
package itself is import-safe, but normal `import coding_agent.backend` still
executes the pre-existing eager `coding_agent/__init__.py` graph import; a
future bridge entrypoint must avoid loading Rich/graph UI dependencies before
stdout isolation (TASK-011). TASK-028/029/030 remain gated and genuine Windows
ARM64 verification remains TASK-031 (no ARM64 support claimed).

## Completion
- Status: DONE
- Completed date: 2026-12-26
- Commit: none (uncommitted working-tree changes)
