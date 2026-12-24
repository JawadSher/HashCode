# TASK-003: Harden JSONL protocol schema, validation, correlation IDs, and framing tests

## Status
DONE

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
- [x] All required event and command categories have typed payloads with stable
      IDs and correlation fields where a response is expected.
- [x] `decodeLine`/validator rejects malformed JSON, wrong version, invalid
      sequence, unknown types, and missing/invalid required fields without
      throwing.
- [x] `encodeLine` produces a single valid JSONL frame and round-trips.
- [x] Protocol tests cover round-trip, malformed input, correlation, ordering,
      and representative event/command validation failures.
- [x] `npx tsc --noEmit` and `npx vitest run` pass.

## Testing Requirements
- [x] Add/extend Vitest protocol tests.
- [x] Run `cd ui; npx tsc --noEmit`.
- [x] Run `cd ui; npx vitest run`.
- [x] Keep existing reducer tests passing (or update only for intended schema
      changes with coverage).

## Implementation Notes
- Replaced the minimal `ui/src/protocol.ts` with protocol version `1` envelope
  `{version, sequence, messageId, correlationId?, payload}` and full
  discriminated unions for all backend events and frontend commands.
- Backend events: `hello` (with optional theme/themes), `user_message`,
  `assistant_start`/`assistant_delta`/`assistant_end`, `tool_start`/
  `tool_update`/`tool_end` (with optional `outcome`), `approval_required`
  (stage/tool/target/reason/preview/diff/choices/deletionChallenge),
  `approval_resolved`, `status`, `session_updated`, `session_list`,
  `session_deleted`, `theme_updated`, `command_result`, `error`, `cancelled`,
  `final_report`, `shutdown_ack`.
- Frontend commands: `send_message`, `approval_response` (correlated),
  `cancel`, `command` (argument + envelope correlation support),
  `list_sessions`, `new_session`, `resume_session`, `delete_session`,
  `shutdown`.
- Added strict non-throwing `validateBackendEvent`, `validateFrontendCommand`,
  `validatePayload`, `validateSequence`, `validateEnvelope`, `parseProtocolLine`
  and `decodeLine` returning `ValidationResult`/undefined. Unknown versions,
  types, missing/empty fields, invalid enums/arrays/booleans/ids, malformed
  JSON, non-integer/negative sequences, and non-monotonic sequences (when
  `lastSequence` supplied) are rejected.
- Added `encodeLine`, `encodeBackendEvent`, `encodeFrontendCommand` with
  validation, deterministic fallback messageId (`msg-<sequence>-<type>` if
  omitted), optional explicit messageId/correlationId, single newline-
  terminated JSON output, and `ProtocolValidationError` on invalid input.
  JSON.stringify escapes CR/LF inside string fields.
- Correlation rules: `approval_response` requires envelope `correlationId`
  referencing the `approval_required` envelope `messageId`; backend
  `command_result`, `session_list`, `session_deleted`, and `shutdown_ack`
  require `correlationId` referencing the request envelope `messageId`.
- Kept `ui/src/state.ts` compile-compatible without expanding reducer state
  (deferred to TASK-017). No Python files, bridge, or transport I/O changed.
- Documented the authoritative schema/correlation/framing contract in
  `ui/src/protocol.ts` comments and `docs/opentui/ARCHITECTURE.md`.

## Files Changed
- `ui/src/protocol.ts` (replaced with hardened schema/validators/framing)
- `ui/src/protocol.test.ts` (new; 14 tests)
- `docs/opentui/ARCHITECTURE.md` (implemented protocol contract)
- `docs/opentui/tasks/TASK-003.md`, `docs/opentui/TASK_BOARD.md`,
  `docs/opentui/CURRENT_TASK.md`, `docs/opentui/PROGRESS_LOG.md`

## Test Results
- `cd ui; npx tsc --noEmit` -> exit 0, no diagnostics.
- `cd ui; npx vitest run` -> 2 test files passed, 17 tests passed (14 protocol
  tests + 3 existing reducer tests), Vitest 4.1.12, exit 0.
- No Python tests were required/re-run because no Python files changed.

## Remaining Issues
- `ui/src/state.ts` reducer still handles only the minimal subset (unchanged by
  design); full state expansion is TASK-017.
- Python mirror of this protocol is TASK-010; frontend transport is TASK-016.
- Unrelated runtime/Windows tasks remain tracked: TASK-028 packaging, TASK-029
  x64 installed E2E, TASK-030 CLI switch, TASK-031 genuine ARM64 CI run. None
  were started or modified in this task.

## Completion
- Status: DONE
- Completed date: 2026-12-24
- Commit: none
