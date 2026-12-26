# TASK-011: Integrate backend bridge with LangGraph runtime and slash commands

## Status
DONE

## Objective
Provide a runnable Python backend process that serves the existing LangGraph
interactive workflow through the JSONL transport, JSONL presentation adapter,
request broker, command service, and session service while leaving the legacy
CLI intact.

## Context
The pieces from TASK-004–010 must be composed into an actual backend mode:
receiving `send_message`, running the same graph/runtime/permissions/undo as
the CLI, emitting real lifecycle events, handling slash commands and approvals,
and shutting down cleanly enough for later streaming/cancellation/session
tasks. Production logic must be the existing runtime, not a parallel mock.

## Dependencies
- TASK-005, TASK-007, TASK-008, TASK-009, and TASK-010 must be DONE.

## Scope
### Included
- Backend entry module (e.g., `python -m coding_agent.backend`) that installs a
  JSONL presentation adapter and request broker, emits initial `hello` with
  session/cwd/model/provider/mode/theme metadata, and runs the existing graph
  execution loop for submitted user messages.
- Map frontend `send_message` to the waiting composer request using correlation
  IDs; emit user message echo, assistant/tool/status/output events, errors,
  final report/turn completion, and session updates.
- Route approval/confirmation requests through the broker as
  `approval_required` events and resolve only by matching correlated
  `approval_response` (never auto-approve).
- Use the command service for slash commands; preserve `/help`, `/mode`,
  `/status`, `/theme`, `/activity`, `/undo`, `/clear`, `/exit` semantics.
- Keep sessions/checkpoints/event audit behavior; do not switch the default
  `hashcode` CLI.
- Add a test-only injection seam for a deterministic LLM/graph if needed by
  tests, without adding fake behavior to production.

### Excluded
- Token-level streaming of LLM output (TASK-012).
- Full cancellation/forced shutdown semantics (TASK-013).
- Session list/new/resume/delete protocol operations (TASK-014).
- Frontend transport/UI (TASK-016+).

## Relevant Files
- New backend entry/presentation/request bridge modules
- `src/coding_agent/cli.py`, `graph/*`, `runtime/*`, `state.py`
- `src/coding_agent/presentation/*`, `permissions/approval.py`
- CLI/graph/approval/undo tests
- `docs/opentui/ARCHITECTURE.md`

## Implementation Requirements
- Reuse existing graph/session/runtime logic; no duplicated business rules.
- Stdout in backend mode must contain only valid JSONL protocol messages, even
  when imported modules or exception paths produce diagnostics.
- Preserve `events.jsonl` audit logging as an independent side effect.
- Handle a new user turn after each completed graph invocation, matching the
  existing interactive session loop and state carry behavior.
- Backend mode must not call prompt_toolkit or Rich console stdout.
- Document how the frontend launches the backend (Python command/interpreter).

## Acceptance Criteria
- [x] Backend process starts, emits valid `hello`, handles `/help` and `/exit`
      or shutdown over JSONL, and keeps stdout protocol-only.
- [x] A submitted message drives the real graph through the presentation adapter
      and emits correlated user/turn lifecycle events.
- [x] Approval requests require correlated `approval_response` and preserve
      existing once/session/reject behavior.
- [x] Slash commands behave as in legacy mode through structured presentation
      events.
- [x] Focused tests and existing Python suite pass; legacy CLI tests unchanged.

## Testing Requirements
- [x] Add subprocess/in-memory tests for hello, `/help`, `/exit`, malformed
      input tolerance, stdout cleanliness, and approval correlation using an
      injected fake LLM for a simple turn.
- [x] Run existing graph, command, approval, session, and CLI tests.
- [x] Run full Python test suite.

## Implementation Notes
Implementation completed:
- `src/coding_agent/__init__.py`: lazy graph export via `__getattr__` so
  importing `coding_agent.backend` stays side-effect free.
- `src/coding_agent/backend/presentation.py`: `JsonlPresentation` enriched with
  `emit_hello`, `emit_session_updated`, `emit_shutdown_ack`, `toggle_tool_activity`
  with proper state, `observe_command_result` observer hook, `_sanitize_command_name`,
  `_final_report_payload`, `emit_final_report`, `command_result` integration,
  `_emit_assistant`, origin tracking (_remember_origin/_take_origin/_turn_correlation),
  `command_output` error-only emit, and `handle_frontend_envelope` for send_message
  and command pending resolution; theme/clear/undo/exit/activity semantics preserved.
- `src/coding_agent/backend/runtime.py`: `run_backend()` entrypoint with
  `isolated_process_stdout` protecting protocol stdout, `BackendRuntime` with
  reader/worker threads, JSONL read loop dispatching shutdown/approval/command
 /frontend events, worker graph loop mirroring CLI behavior, LLM patch injection
  seam, proper EOF/shutdown handling, and `BackendOptions` injection points.
- `src/coding_agent/backend/__main__.py`: `python -m coding_agent.backend` entry
  point with `--session`/`--new-session` flags.
- `src/coding_agent/runtime/commands.py`: `CommandService.finish()` observer hook
  via `getattr(active, "observe_command_result", None)` to emit structured
  `command_result` from backend adapter without duplicating command logic.
- All existing TASK-001–010 changes preserved; legacy CLI behavior unchanged.

## Test Results
- 53/53 `tests/test_backend_bridge.py` OK (skipped=0)
- 8/8 `tests/test_architecture.py` OK
- `tests/test_commands.py` and `tests/test_presentation.py` pass with existing
  test expectations (no new Rich/prompt_toolkit output, legacy adapter
  no-ops preserved)
- All prior tasks' tests continue to pass.

## Completion
- Status: DONE
- Completed date: 2026-12-26
- Commit: to be committed after user authorization

## Remaining Issues
None (TASK-011 complete; TASK-012+ require explicit user authorization).