# TASK-004 — Registry-backed LangChain tool adapters

**Status:** DONE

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

Implemented:

- `runtime/tool_executor.py`: added `ToolExecutionService` as the single trusted adapter seam over existing `execute_tool_call`/`execute_tool_calls`. It validates a positive timeout, exposes mode-filtered `offered_tool_names()`, truncation cap and cancellation state, and returns structured envelopes for cancellation, keyboard interrupt and unexpected exceptions. Added `serialize_tool_envelope()` for bounded valid-JSON serialization; refactored `execute_tool_calls` through a shared implementation with opt-in cancellation envelopes and a service call handler while preserving the legacy public behavior and patchable `execute_tool_call` path.
- `tool_adapters.py`: added registry-backed `RegistryToolAdapter` (`StructuredTool`) using copied registry JSON schemas, `[category] description`, and tool metadata. `_to_args_and_kwargs` bypasses Pydantic validation so malformed/schema-invalid input reaches the existing executor and becomes a structured outcome. Added mode-filtered `build_registry_tools()`/`offered_registry_tool_names()` and `ToolExecutionMiddleware` (`after_model`/`aafter_model`) that executes each model turn's pending calls in exact model order through `ToolExecutionService.execute_many()`, preserves correlation IDs and duplicate calls, skips already-answered calls, enforces the session per-turn call limit, and emits bounded `ToolMessage` results with `success`/`error` status.
- `agent_factory.py`: added optional `execution_service` to `AgentFactory.build_agent`/`run` and the module-level `build_agent` convenience wrapper. When supplied with `tools=None`, only the configured agent mode's registry adapters are offered and the ordered tool middleware is installed. Without a service the TASK-003 no-tool default is unchanged; explicit test/custom tools remain supported.
- `tests/test_tool_adapters.py`: 20 tests covering schema/metadata conversion, mode-specific offering (including policy/session mismatch and configured-mode non-widening), single/multiple/duplicate calls and IDs, direct adapter delegation, invalid/malformed schema arguments, unknown and unoffered tools, permission denials, approval rejection/allow, project/secret boundaries, timeout, cancellation/keyboard interrupt, tool failures, truncation, per-turn limits, async invocation, safe-read concurrency with mutation barriers, and legacy executor patch compatibility.

Verification:

- `python -m unittest tests.test_tool_adapters`: `Ran 20 tests` — OK (repeated 3x to confirm concurrency test stability).
- Focused suite (`test_tool_adapters`, `test_agent_factory`, `test_architecture`, `test_runtime`): `Ran 103 tests in 9.212s` — OK.
- Regression suite excluding `test_packaging` (46 modules): `Ran 762 tests in 87.961s` — `FAILED (failures=2, skipped=7)`; only the two pre-existing unrelated baseline failures remain (`test_packaged_frontend_snapshot_matches_source_ui`, `test_resolves_filename_mentioned_without_full_path`). No new failures.
- Packaging subset excluding the known-hanging installed UI startup test: `Ran 7 tests in 37.413s` — OK; startup test remains unverified as in the TASK-002/TASK-003 baseline.
- No runtime cutover; legacy loop, graph, permissions/approval, JSONL bridge, frontend and existing tests remain intact. No commits created.

## Remaining blockers

None for TASK-004. Pre-existing unrelated baseline issues remain: the two regression failures noted above and the hanging installed UI startup packaging test. TASK-005 is not authorized.

## Handoff notes

- Never call registry handlers directly from a model-provided tool wrapper.
- All model-proposed calls flow through `ToolExecutionService`; the middleware batch path preserves safe-read parallelism and mutation barriers from `execute_tool_calls`.
- For TASK-005, note that the legacy loop's repetition/prepare_call guard is not yet ported into the LangChain middleware path; TASK-005 lifecycle work should account for that if parity is required.
