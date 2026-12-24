# TASK-008: Emit tool lifecycle and agent status events at runtime boundaries

## Status
TODO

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
- [ ] Tool lifecycle hooks fire for success, failure, denial, and approval
      rejection paths with stable IDs and bounded summaries.
- [ ] Agent status updates fire at observable stages.
- [ ] `events.jsonl` contents/redaction are unaffected, and `events.jsonl` is
      not read/serialized for UI events.
- [ ] Legacy CLI rendering still passes existing tests.
- [ ] New recording-presenter tests verify lifecycle ordering and content.

## Testing Requirements
- [ ] Add tests with a recording presentation and fake/real registry tool calls
      covering success, failure, permission denial, and approval rejection.
- [ ] Run existing runtime, tool executor, approval, and UI activity tests.
- [ ] Run full Python suite if event/plumbing changes are broad.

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
