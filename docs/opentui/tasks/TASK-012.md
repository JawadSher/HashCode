# TASK-012: Add visible assistant streaming through LLM client, presentation, and bridge

## Status
TODO

## Objective
Deliver real streaming assistant content from the Python runtime to the
frontend as correlated `assistant_start`/`assistant_delta`/`assistant_end`
events, including the tool-calling agent loop, without exposing private
reasoning or weakening tool-call validation.

## Context
`LLMClient.stream_chat` supports visible content callbacks for classic response
nodes, but `chat_with_tools` used by `runtime/agent_loop.py` is non-streaming,
and the backend bridge currently cannot forward deltas. Streaming is mandatory
for the target UX.

## Dependencies
- TASK-005 and TASK-011 must be DONE.

## Scope
### Included
- Add streaming support where needed in `llm.py` for tool-capable chat (or a
  documented streamed tool-call flow) that preserves final content and complete
  normalized tool call parsing/validation.
- Route visible assistant deltas in `_chat_with_events` and `agent_loop` through
  presentation streaming hooks into backend protocol events with stable message
  IDs and sequence ordering.
- Ensure hidden/provider reasoning deltas are never emitted, logged, or stored
  as visible content.
- Handle provider streaming errors/empty streams with existing error/retry
  behavior; do not emit partial assistant text as completed success incorrectly.
- Legacy CLI displays streamed text equivalently through its presentation
  adapter.

### Excluded
- Frontend conversation rendering of deltas (TASK-020/026).
- Cancellation during streaming (TASK-013 may build on hooks here).
- New provider integrations or model configuration changes.

## Relevant Files
- `src/coding_agent/llm.py`
- `src/coding_agent/runtime/agent_loop.py`, `runtime/evidence.py` if needed
- `src/coding_agent/graph/nodes.py` (`_chat_with_events`, `agent_loop`)
- `src/coding_agent/presentation/*`, backend presentation adapter
- LLM/agent loop/backend tests

## Implementation Requirements
- Final aggregated content and normalized `tool_calls` must match the
  non-streaming path for equivalent provider responses.
- Tool schema validation, permission enforcement, and malformed-call handling
  must remain in Python and never be bypassed by partial streamed calls.
- Emit start/end only for actual assistant response lifecycle; keep event IDs
  and sequence monotonic via the bridge writer.
- Do not send provider `reasoning` deltas or audit-log-only details as UI text.
- If a provider/API detail prevents a streaming mode, implement the best honest
  verified approach and document the limitation instead of simulating tokens.

## Acceptance Criteria
- [ ] With a streaming-capable fake LLM/tool stream, backend emits ordered
      `assistant_start`, one or more `assistant_delta`, and `assistant_end`
      events with visible content only.
- [ ] Tool-call streaming produces the same normalized calls/execution outcomes
      as non-streaming and preserves all safeguards.
- [ ] Classic response streaming still works through presentation.
- [ ] Hidden reasoning chunks are never emitted or logged.
- [ ] New tests and existing LLM/runtime/backend tests pass.

## Testing Requirements
- [ ] Add fake streaming provider tests for plain content, tool calls split
      across chunks, malformed/empty stream, and reasoning-only chunks ignored.
- [ ] Add backend event-order test for streamed assistant response.
- [ ] Run LLM, agent loop, backend bridge, and full Python tests.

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
