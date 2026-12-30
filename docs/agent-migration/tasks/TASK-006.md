# TASK-006 — Context middleware and compaction

**Status:** TODO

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

## Actual results

Not started.

## Remaining blockers

TASK-003; define provider token estimator/fallback.

## Handoff notes

Review existing `context_budget` tests before changing existing compaction behavior.
