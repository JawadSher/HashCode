# TASK-009 — SQLite long-term memory

**Status:** TODO

## Objective

Add validated local cross-session semantic, episodic and procedural memories, separate from transcript/checkpoint state.

## Dependencies

TASK-007.

## Scope

SQLite schema, validated memory service, retrieval budgeting, update/delete and privacy controls.

## Relevant files

New `memory/` module, config, session/project identity, context middleware, tests and docs.

## Implementation steps

1. Define memory schema, scopes, provenance, timestamps and deletion semantics.
2. Add application validation for model-proposed facts; exclude credentials and sensitive content.
3. Implement duplicate/conflict handling and bounded relevance retrieval.
4. Add explicit memory update/delete controls and storage permissions.

## Acceptance criteria

- Memories survive process restart and can be retrieved by relevant project/user scope.
- No raw transcript dumping or indiscriminate memory injection.
- Secrets/sensitive data are rejected; model output is never blindly persisted.
- Duplicate, conflict and deletion behavior is deterministic and documented.

## Required tests

Persistence, retrieval, scope isolation, duplicate/conflict resolution, updates/deletion, budget and secret exclusion.

## Actual results

Not started.

## Remaining blockers

TASK-007; memory privacy/schema decision.

## Handoff notes

Do not add hosted vector databases without a demonstrated need and separate design approval.
