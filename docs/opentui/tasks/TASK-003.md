# TASK-003: Harden JSONL protocol schema, validation, correlation IDs, and framing tests

## Status
TODO

## Objective
Turn the minimal `ui/src/protocol.ts` into a complete, strictly validated v1
JSONL contract covering all required backend events and frontend commands, with
message IDs, correlation IDs, monotonic sequence numbers, and malformed-input
tests.

## Context
The existing protocol is only an envelope plus a small event/command union.
`decodeLine` checks only version/sequence/payload presence. Backend and frontend
workstreams need one authoritative schema before transport and bridge tasks
start.

## Dependencies
- TASK-001 must be DONE.

## Scope
### Included
- Define protocol version constant, envelope shape (`version`, `sequence`,
  `messageId`, optional `correlationId`, `payload`), and discriminated unions in
  `ui/src/protocol.ts` (split files under `ui/src/transport/` only if useful).
- Backend event coverage: hello/ready metadata (session, cwd, model, provider,
  mode, theme/themes as needed), user message echo, assistant start/delta/end,
  tool start/update/end, approval request (stage, tool, target, reason, preview,
  diff, choices, deletion challenge), approval resolution if needed, status,
  session lifecycle/list, theme updates, command results, errors, cancellation,
  final report, shutdown acknowledgement if needed.
- Frontend command coverage: send message, approval response (correlated),
  cancel, slash/command invocation with argument and correlation, session
  operations (list/new/resume/delete), shutdown.
- Strict runtime payload validation per event/command type, rejecting unknown
  versions/types, malformed JSON, missing/invalid fields, non-monotonic or
  non-integer sequence values as appropriate.
- JSONL framing/encode helpers that emit exactly one newline-terminated JSON
  object and never include raw newlines inside fields.
- Export validation helper usable by transport and reducer tests.

### Excluded
- Streaming process I/O or child-process lifecycle (TASK-016).
- Python bridge implementation (TASK-010), though the schema must be documented
  well enough to mirror in Python.
- Full reducer state model changes beyond compile compatibility (TASK-017).

## Relevant Files
- `ui/src/protocol.ts` (and new protocol/transport helper files if chosen)
- `ui/src/state.ts` (compile compatibility only)
- `ui/src/*.test.ts`
- `docs/opentui/ARCHITECTURE.md` / a protocol reference if added

## Implementation Requirements
- Keep `PROTOCOL_VERSION = 1` unless an explicit migration reason is documented;
  no external backend exists yet, but keep changes coherent across tests.
- Preserve existing sequence-ordering semantics expected by the reducer:
  integer sequence, version match, stable IDs, correlation IDs for responses.
- Document the exact schema and required correlation rules in code comments or
  `docs/opentui/ARCHITECTURE.md`; ensure TASK-010 can mirror it in Python.
- Do not use `events.jsonl` or audit fields as the protocol schema.

## Acceptance Criteria
- [ ] All required event and command categories have typed payloads with stable
      IDs and correlation fields where a response is expected.
- [ ] `decodeLine`/validator rejects malformed JSON, wrong version, invalid
      sequence, unknown types, and missing/invalid required fields without
      throwing.
- [ ] `encodeLine` produces a single valid JSONL frame and round-trips.
- [ ] Protocol tests cover round-trip, malformed input, correlation, ordering,
      and representative event/command validation failures.
- [ ] `npx tsc --noEmit` and `npx vitest run` pass.

## Testing Requirements
- [ ] Add/extend Vitest protocol tests.
- [ ] Run `cd ui; npx tsc --noEmit`.
- [ ] Run `cd ui; npx vitest run`.
- [ ] Keep existing reducer tests passing (or update only for intended schema
      changes with coverage).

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
