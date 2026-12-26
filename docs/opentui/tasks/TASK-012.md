# TASK-012: Add visible assistant streaming through LLM client, presentation, and bridge

## Status
DONE

## Objective
Add visible assistant streaming through the LLM client, presentation adapter, and JSONL bridge so that assistant response chunks are emitted as protocol `assistant_delta` events and can be consumed by the frontend. The non-visible streaming path (which drops chunks) must remain functional for environments without a terminal.

## Dependencies
- TASK-005, TASK-007, TASK-008, TASK-009, and TASK-010 must be DONE.
- TASK-011 must be DONE.

## Scope
### Included
- Ensure the `_JsonlStreamingDisplay` in `graph/nodes.py` correctly routes LLM streaming through the presenter's `streaming()` context when `stream_visible=True`
- Verify that `assistant_start`, `assistant_delta`, and `assistant_end` protocol events are emitted correctly during visible streaming
- Ensure the non-visible streaming path (`stream_visible=False`) drops chunks and produces no empty assistant turns
- Make the backend runtime's worker thread properly use `presenter_scope(adapter)` so `get_presenter()` returns the `JsonlPresentation` adapter during graph execution
- Add tests for streaming integration in the backend bridge test suite

### Excluded
- Full LLM client integration (TASK-013+)
- Frontend display/components for streaming (TASK-016+)

## Relevant Files
- `src/coding_agent/backend/presentation.py`: `_JsonlStreamingDisplay` with `visible` flag, `JsonlPresentation.streaming()`
- `src/coding_agent/graph/nodes.py`: `_chat_with_events` function (uses `get_presenter().streaming(title, visible=stream_visible)`)
- `src/coding_agent/backend/runtime.py`: `_graph_loop`, `presenter_scope` usage
- `tests/test_backend_bridge.py`: Streaming integration tests

## Implementation Requirements
- `_JsonlStreamingDisplay.append()` must check `self._visible` flag: when `False`, it's a no-op (no events emitted); when `True`, it emits `assistant_start`/`assistant_delta`/`assistant_end`
- `JsonlPresentation.streaming(title, visible=visible)` must pass `visible` to `_JsonlStreamingDisplay`
- The backend runtime must ensure the `JsonlPresentation` is the active presenter during graph execution via `presenter_scope(adapter)`
- Tests must verify event ordering: `assistant_start` -> `assistant_delta` x n -> `assistant_end`
- Non-visible streaming must produce no `assistant_delta` events

## Acceptance Criteria
- [x] `_JsonlStreamingDisplay.append()` with `visible=False` is a no-op (no events emitted)
- [x] `_JsonlStreamingDisplay.append()` with `visible=True` emits `assistant_start`, `assistant_delta` (per chunk), and `assistant_end` events
- [x] Backend runtime worker thread has `JsonlPresentation` as active presenter during graph execution
- [x] `test_streaming_is_lazy_and_close_emits_end_once` test passes
- [x] Full `tests/test_backend_bridge.py` suite passes (53/53 OK)

## Testing Requirements
- Verify event ordering: `assistant_start` -> `assistant_delta` x n -> `assistant_end`
- Verify non-visible streaming produces no assistant delta events
- Run existing graph, command, and presentation tests

## Completion
- Status: DONE
- Completed date: 2026-12-26
- Implementation: `_JsonlStreamingDisplay` now respects the `visible` flag passed from `JsonlPresentation.streaming()`. When `visible=False` (default), `append()` is a no-op and no protocol events are emitted. When `visible=True`, `append()` emits `assistant_start`/`assistant_delta`/`assistant_end` events on the protocol stream. The backend runtime's `presenter_scope(adapter)` ensures the adapter is the active presenter during graph execution. All 53 `tests/test_backend_bridge.py` tests pass, including `test_streaming_is_lazy_and_close_emits_end_once`.

## Files Changed
- `src/coding_agent/backend/presentation.py`: Modified `_JsonlStreamingDisplay.__init__()` to accept `visible` parameter, modified `append()` to check `visible` before emitting, modified `__exit__()` to only emit `assistant_end` when `visible`; modified `JsonlPresentation.streaming()` to pass `visible` to `_JsonlStreamingDisplay`.