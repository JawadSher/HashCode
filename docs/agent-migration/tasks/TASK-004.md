# TASK-004 — Registry-backed LangChain tool adapters

**Status:** TODO

## Objective

Expose existing registered tools to LangChain without duplicating handlers or bypassing validation, permission and approval infrastructure.

## Dependencies

TASK-003.

## Scope

Adapters, argument/schema conversion, result mapping and mode-specific offering.

## Relevant files

`tools/registry.py`, `runtime/tool_executor.py`, `runtime/agent_loop.py`, `modes.py`, `permissions/`, new adapter modules and tests.

## Implementation steps

1. Map `ToolSpec` schemas/metadata to LangChain tool definitions.
2. Delegate calls to a single trusted execution service.
3. Preserve correlation IDs, structured denial/errors and bounded result envelopes.
4. Ensure only configured mode tools are offered.
5. Keep existing executor as authority; add adversarial tests.

## Acceptance criteria

- All offered tools use the existing registry/executor path.
- Invalid/unknown/unavailable calls fail safely.
- Permission denial, rejection, timeout, cancellation and tool failure are model-visible structured outcomes.
- Safe read concurrency and mutation ordering remain correct.

## Required tests

Single/multiple/duplicate calls, invalid schema, unknown tool, permissions/approval, boundaries, timeout/cancel/failure and truncation.

## Actual results

Not started.

## Remaining blockers

TASK-003; exact LangChain tool error/interrupt API compatibility.

## Handoff notes

Never call registry handlers directly from a model-provided tool wrapper.
