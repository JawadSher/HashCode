# TASK-008: Emit tool lifecycle and agent status events at runtime boundaries

## Status
DONE

## Objective
Expose real tool execution lifecycle (start/progress/end) and agent status
changes through the presentation boundary as they happen, without using
`events.jsonl` as the UI feed and without altering tool, permission, or
validation behavior.

## Context
`runtime/tool_executor.py` emits redacted audit events but no live UI events;
`runtime/agent_loop.py` collects `tool_activity` and the graph node renders a
summary only after the loop completes. `graph/nodes.py` also uses activity
spinners around calls. The frontend needs real-time tool and status updates.

## Dependencies
- TASK-004 must be DONE.

## Scope
### Included
- Add presentation methods/events for tool started, updated (if observable
  progress exists), and finished (success/failure/denied/blocked, duration,
  bounded summary/target), plus agent status changes (thinking/responding/
  tool/approval/idle/error/cancelled equivalents).
- Invoke hooks from `runtime/tool_executor.py` around validation/permission/
  execution results and from `runtime/agent_loop.py`/graph nodes at observable
  stages.
- Legacy adapter reproduces current tool-activity drawer and spinner behavior.
- Stable tool call IDs correlating start/update/end; summaries must not leak
  file contents or private reasoning/secrets.

### Excluded
- Frontend tool/status components (TASK-022).
- JSONL transport serialization (TASK-010/011).
- Changing permission decisions, approval flow, evidence cache, or retry logic.
- Actual LLM token streaming (TASK-012).

## Relevant Files
- `src/coding_agent/presentation/*`
- `src/coding_agent/runtime/tool_executor.py`
- `src/coding_agent/runtime/agent_loop.py`
- `src/coding_agent/graph/nodes.py`
- `src/coding_agent/ui/activity.py`, `ui/components.py`
- Runtime/activity/approval tests

## Implementation Requirements
- Keep audit events and redaction rules unchanged; UI events are independent.
- Never render private model chain-of-thought or raw tool outputs in summaries;
  use existing bounded summaries/targets/tool names and statuses.
- Preserve thread-safety for parallel tool execution if present; ordering of
  start/end per call must be consistent.
- Do not break existing tests that assert `tool_activity` results/rendering.
- Presentation hooks must be optional/no-op safe in tests that do not set one.

## Acceptance Criteria
- [x] Tool lifecycle hooks fire for success, failure, denial, and approval
      rejection paths with stable IDs and bounded summaries.
- [x] Agent status updates fire at observable stages.
- [x] `events.jsonl` contents/redaction are unaffected, and `events.jsonl` is
      not read/serialized for UI events.
- [x] Legacy CLI rendering still passes existing tests.
- [x] New recording-presenter tests verify lifecycle ordering and content.

## Testing Requirements
- [x] Add tests with a recording presentation and fake/real registry tool calls
      covering success, failure, permission denial, and approval rejection.
- [x] Run existing runtime, tool executor, approval, and UI activity tests.
- [x] Run full Python suite if event/plumbing changes are broad.

## Implementation Notes
- New `runtime/lifecycle.py` owns emission semantics: canonical status/outcome
  constants mirroring `ui/src/protocol.ts` (`AgentStatus`, `ToolOutcome`),
  `resolve_presenter` (explicit or context presenter, never raises),
  `summarize_tool_call` (humanized tool name + bounded 120-char target from
  path/working_directory/command; never file contents), `outcome_from_envelope`
  (success -> completed, denied -> denied, repeated/limit_exceeded -> blocked,
  else failed), and failure-proof `emit_tool_start`/`emit_tool_update`/
  `emit_tool_end`/`emit_agent_status` helpers that no-op on missing hooks and
  swallow presenter errors.
- `Presentation` protocol (presentation/base.py) gained `tool_start`,
  `tool_update`, `tool_end` (kw-only summary/target/outcome/success/
  duration_ms), and `set_agent_status`. Values mirror the protocol.ts payload
  enums so a JSONL adapter can forward them directly.
- `runtime/tool_executor.py`: `execute_tool_call` is now a lifecycle wrapper
  around the renamed `_execute_tool_call_core`. It emits tool_start before
  validation, tool_end after the envelope returns (or on exception with
  cancelled/failed outcome), and passes the presenter into the core so the ASK
  branch emits `tool_update("approval required")` plus
  `set_agent_status("approval")` before the human decision. All existing
  validation/permission/approval/execution/audit code paths are unchanged.
- `execute_tool_calls`/`_execute_read_segment` accept and forward a presenter.
  The presenter is resolved ONCE in the calling thread and passed explicitly
  into parallel worker futures, because `ThreadPoolExecutor` workers do not
  inherit the ContextVar presenter; per-call start->end ordering stays
  consistent across interleaved parallel reads.
- `runtime/agent_loop.py` resolves the presenter once per run and emits
  `thinking` before each LLM call, `tool` before each tool batch,
  `responding` when a no-tool final reply arrives, and one terminal status
  per outcome in the `_result` funnel (idle/error/cancelled; max_steps,
  doom_loop, blocked, needs_input, incomplete -> idle).
- Legacy adapter (`presentation/legacy.py`): `tool_start`/`tool_update`/
  `tool_end` update active spinner labels/details in place via the new
  `ui.activity.update_live_activity` (no new printed output; spinner and
  drawer behavior unchanged); `set_agent_status` is a silent no-op.
- Audit logging untouched: lifecycle emission never calls `emit_event`, and
  `events.jsonl` is neither read nor serialized for UI events. The post-loop
  `tool_activity` summary rendering in the graph node is unchanged.
- Test doubles updated: `FakePresentation` (tests/test_presentation.py) and
  `RecordingPresentation` (tests/test_commands.py) implement the four new
  protocol methods so runtime-checkable protocol conformance still holds.

## Files Changed
- `src/coding_agent/runtime/lifecycle.py` (new)
- `src/coding_agent/runtime/tool_executor.py`
- `src/coding_agent/runtime/agent_loop.py`
- `src/coding_agent/presentation/base.py`
- `src/coding_agent/presentation/legacy.py`
- `src/coding_agent/ui/activity.py`
- `tests/test_lifecycle.py` (new)
- `tests/test_presentation.py`, `tests/test_commands.py` (fake presenter
  protocol methods)
- `docs/opentui/tasks/TASK-008.md`, `docs/opentui/TASK_BOARD.md`,
  `docs/opentui/CURRENT_TASK.md`, `docs/opentui/PROGRESS_LOG.md`,
  `docs/opentui/ARCHITECTURE.md`

## Test Results
- `uv run python -m unittest tests.test_lifecycle` -> 16 tests, OK (success,
  failure, mode/permission denial, unknown tool, invalid arguments, approval
  rejection with update/status ordering, content-leak guard, bounded target,
  parallel per-call start/end ordering, presenter-less silence, legacy spinner
  update/no-output, loop thinking/tool/responding/idle + error + cancelled).
- `uv run python -m unittest tests.test_runtime tests.test_agent_loop
  tests.test_presentation tests.test_commands tests.test_ui
  tests.test_architecture tests.test_permission_engine
  tests.test_permissions` -> 194 tests, OK.
- `uv run python -m unittest discover -s tests` -> 610 tests in 140.139s,
  OK (skipped=2) (baseline 594; +16 new tests, no regressions).

## Remaining Issues
- Repeated/blocked calls filtered by the loop's repetition guard never reach
  the executor and therefore emit no lifecycle events; they remain visible in
  the existing post-loop `tool_activity` drawer (and the loop still emits
  agent status around them). The `tool_update` progress event currently fires
  only at the observable approval-required stage; no other per-tool progress
  exists in the runtime yet.
- No JSONL emission yet: `tool_start`/`tool_update`/`tool_end`/`status` frames
  for the frontend are TASK-010/011; frontend components are TASK-022.

## Completion
- Status: DONE
- Completed date: 2026-12-25
- Commit: none
