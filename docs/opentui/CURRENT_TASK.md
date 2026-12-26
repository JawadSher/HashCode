# Current Task

## Active task

TASK-011 (Integrate backend bridge with LangGraph runtime and slash commands)
is DONE. All acceptance criteria met; see TASK-011.md for completion details.
TASK-012+ require explicit user authorization after TASK-011 is reported DONE.

## Next available task

TASK-011 is complete. TASK-012 (token-level LLM streaming) and TASK-013
(full cancellation/forced shutdown) become authorized next. TASK-028/029/030
remain gated by unmet dependencies. Do not start any task without explicit
user authorization.

## Completed recently

- TASK-010: added the import-side-effect-free `src/coding_agent/backend/`
  package implementing the JSONL bridge skeleton: `protocol.py` mirrors
  `ui/src/protocol.ts` validation/framing helpers with strict runtime
  validation and safe encode/decode errors; `transport.py` provides a
  thread-safe monotonic `JsonlWriter`, an incremental non-throwing
  `JsonlReader` (arbitrary text/bytes chunking, malformed/invalid/oversized
  line tolerance, sequence enforcement, diagnostics, EOF flush), stderr
  diagnostic helpers, and `isolated_process_stdout`; `registry.py` adds
  kind/alias-aware `BridgeRequestRegistry` with deterministic
  timeout/cancel/EOF handling; `presentation.py` adds `JsonlPresentation`
  mapping presentation output/lifecycle/approval/input hooks to protocol
  events and correlated blocking requests. Added `presenter_scope` to the
  presentation boundary. Added 53 tests in `tests/test_backend_bridge.py`;
  full suite 680 tests OK (skipped=2), baseline 627. No graph/runtime wiring
  (TASK-011) or frontend transport (TASK-016) yet; existing CLI/legacy behavior
  and `events.jsonl` unchanged.

- TASK-009: extracted persistent-session operations into reusable
  `src/coding_agent/session_service.py` (session ID validation/generation,
  list/has/delete against the existing SQLite checkpointer, persistence
  resolution and lazy store-path resolution in `prepare_session`, resume
  snapshot, and session-scoped task-state carry excluding `pending_tasks`),
  with storage failures wrapped as user-facing `SessionStoreError`.
  `cli.py` now delegates list/delete and interactive session setup/resume
  carry to the service with identical messages, return codes, parser flags,
  and patch seams. Added 17 tests in `tests/test_session_service.py`; existing
  session/CLI/presentation tests pass (76); full suite 627 tests OK
  (skipped=2).

- TASK-008: added live tool lifecycle and agent status events at runtime
  boundaries. New `runtime/lifecycle.py` (status/outcome constants mirroring
  `protocol.ts`, bounded content-free summaries, failure-proof emitters);
  `Presentation` gained `tool_start`/`tool_update`/`tool_end`/
  `set_agent_status`; `execute_tool_call` wraps the unchanged core with
  start/end events (stable call IDs, success/failure/denied/blocked/cancelled
  outcomes, approval-required update + status in the ASK branch);
  `execute_tool_calls` passes the calling thread's presenter into parallel
  worker futures; `run_agent_loop` emits thinking/tool/responding and one
  terminal status per outcome. Legacy adapter updates the existing spinner in
  place (no new output) and treats status changes as silent no-ops;
  `events.jsonl` untouched. Added 16 tests in `tests/test_lifecycle.py`; full
  suite 610 tests OK (skipped=2).
- TASK-007: extracted slash-command semantics into
  `src/coding_agent/runtime/commands.py` (`CommandService`, structured
  `CommandResult`/`CommandEvent`/`CommandOutput`, `parse_command`,
  `command_help`, and shared `undo_session_changes`/confirmation helpers) and
  routed `nodes.user_input` through it while preserving EOF/blank handling,
  normal-request fallthrough, and existing seams. Added 15 tests in
  `tests/test_commands.py`; full suite 594 tests OK (skipped=2).
- TASK-006: added typed request/result dataclasses with stable request IDs and
  thread-safe `RequestBroker`; routed `ApprovalManager`, `nodes.user_input`,
  `nodes.request_approval`, `nodes._undo_session_changes`, and deletion/undo
  confirmations through the active presenter; full suite 579 tests OK
  (skipped=2).
- TASK-005: routed migrated graph output and visible streaming through
  `presentation.get_presenter()`; full suite 559 tests OK (skipped=2).
- TASK-004: added `src/coding_agent/presentation/` Rich-free interface and
  legacy adapter; full suite 545 tests OK (skipped=2).
- TASK-003: hardened JSONL protocol schema/validators/framing in
  `ui/src/protocol.ts`; frontend tests passed.
- TASK-002: provisioned pinned Bun 1.5.0 and verified in-memory OpenTUI renderer
  smoke test; `tsc --noEmit` and Vitest passed.
- TASK-001: audit and baseline in `docs/opentui/AUDIT.md`.
