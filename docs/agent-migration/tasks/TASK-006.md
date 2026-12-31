# TASK-006 — Context middleware and compaction

**Status:** DONE

**Completed:** 2026-12-31
**Authorization:** TASK-006 only.

## Objective

Provide safe, bounded long-conversation context for the LangChain agent.

## Dependencies

TASK-003.

## Scope

Token estimation, grouped message trimming, summaries, evidence references and reconstruction.

## Relevant files

`context/compaction.py`, `context/retrieval.py`, `runtime/agent_loop.py`, `state.py`, new middleware and tests.

## Implementation steps

1. Define token budget accounting for prompt, messages, tool schemas and response reserve.
2. Trim only complete tool-call/result groups.
3. Preserve active request/task, working root, decisions, modified files, results, errors and pending approvals.
4. Summarize older turns and truncate oversized tool output with explicit continuation markers.
5. Reconstruct context from checkpoint and bounded evidence after restart.

## Acceptance criteria

- Requests remain below configured hard budget with deterministic fakes.
- No unmatched tool call/result remains after compaction.
- Protected task facts and pending approval references survive compaction.
- Context telemetry does not expose secrets or private reasoning.

## Required tests

Long histories, oversized single messages/results, tool-pair integrity, repeated compaction, restart reconstruction and secret filtering.

## Implementation

- Added `coding_agent.context.middleware.ContextCompactionMiddleware`, integrated by default in `AgentFactory` before model calls. Explicitly supplied middleware of this type can override the default.
- Budgets include the shared deterministic message estimate, system prompt estimate, serialized tool names/descriptions/schema estimate, and configurable response reserve (default 1,024 tokens). The remaining message budget is enforced through existing `compact_messages` and `enforce_context_budget` helpers.
- LangGraph message replacement uses `RemoveMessage(REMOVE_ALL_MESSAGES)` followed by the compacted messages. This prevents the `add_messages` reducer from appending compacted history to the old checkpoint contents. Tool calls are converted with their IDs and argument objects preserved, and tool results retain the matching call ID/name/status.
- The middleware runs immediately before each model request, so large tool results are bounded before they can be sent on the next turn. Existing structured JSON truncation and visible continuation markers are reused.
- Protected facts include the active request, task summary, root cause, project root, pending tasks/operations, modified/deleted paths, validation/test/lint results, verification data, retry status, permission mode, approval receipts/references, and evidence references derivable from tool envelopes. Summaries are reconstructed from checkpointed messages on resumed threads; no parallel persistence store was added.
- Context events contain token counts, budgets, and truncation/removal counters only. Message content, credentials, and private reasoning are not emitted. The middleware lives under `context/` so the legacy `runtime/` package remains free of LangGraph imports.
- Token estimation remains the repository's deterministic character-based approximation rather than a provider tokenizer. Tool schema accounting covers names, descriptions, and Pydantic JSON schemas when present; the response reserve is configurable.

## Files modified

- `src/coding_agent/context/middleware.py` (new; the previously untracked partial middleware was moved here and completed)
- `src/coding_agent/agent_factory.py`
- `src/coding_agent/runtime/__init__.py`
- `tests/test_context_middleware.py` (new)
- `tests/test_agent_factory.py`
- `tests/test_architecture.py`
- `docs/agent-migration/tasks/TASK-006.md`
- `docs/agent-migration/TASK_BOARD.md`
- `docs/agent-migration/CURRENT_TASK.md`
- `docs/agent-migration/PROGRESS_LOG.md`
- `docs/agent-migration/DECISIONS.md`

## Required tests and actual results

Executed:

```
.venv\Scripts\python.exe -m unittest tests.test_context_middleware tests.test_context_budget tests.test_context tests.test_context_engineering tests.test_agent_factory tests.test_tool_adapters tests.test_architecture
```

Result: **Ran 96 tests in 7.287s — OK** (exit 0).

Coverage includes long histories, oversized structured tool output, strict estimated budget, complete tool-call/result group integrity, repeated/checkpoint-style reconstruction, approval/evidence references, private-reasoning removal, metadata-only telemetry, default factory integration, legacy runtime architecture boundaries, and existing context behavior.

An earlier focused run before updating the factory and architecture expectations ran 55 tests and had three expected integration failures (the default middleware count and the new context module's LangGraph message-removal import). Those were addressed; the final 96-test run above passed.

## Remaining blockers

None for TASK-006. The character-based estimator is intentionally approximate; actual provider tokenization is not part of this task and hard-budget acceptance is measured with the shared deterministic estimator. TASK-007 remains unauthorized.

## Handoff notes

TASK-006 is complete. TASK-007 is thread-scoped short-term memory and session isolation and depends on TASK-006. Do not start TASK-007 without explicit authorization. Preserve the existing JSONL/OpenTUI boundary and legacy graph runtime. The pre-existing unrelated baseline failures and installed UI startup hang remain as recorded in TASK-002; they were not part of this focused TASK-006 verification.
