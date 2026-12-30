# TASK-011 — Runtime cutover and legacy workflow retirement

**Status:** TODO

## Objective

Replace HashCode-owned high-level workflow routing only after the LangChain runtime passes functional, security, session and UI acceptance.

## Dependencies

TASK-002 through TASK-010.

## Scope

Feature-default/cutover, migration compatibility, removal of verified obsolete nodes/edges only.

## Relevant files

`graph/builder.py`, `graph/nodes.py`, `graph/edges.py`, runtime, CLI/backend, tests and documentation.

## Implementation steps

1. Run parity matrix against old runtime and inventory all responsibilities.
2. Move remaining useful responsibilities to trusted services/tools.
3. Switch default only after acceptance and preserve rollback path for release.
4. Remove only dead orchestration; retain deterministic policy, approval, context, verification, undo and checkpoint facilities.

## Acceptance criteria

- Required user-visible capabilities remain available.
- No permission, secret/path boundary, approval, cancellation or verification regression.
- Old graph is removed only after accepted parity evidence.
- LangGraph remains where LangChain/checkpoint internals require it.

## Required tests

Full backend/UI/integration/security/session suite plus parity and packaging checks.

## Actual results

Not started.

## Remaining blockers

All implementation tasks TASK-002–TASK-010.

## Handoff notes

If any existing behavior lacks replacement coverage, keep that legacy responsibility and block deletion.
