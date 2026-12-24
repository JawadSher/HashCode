# TASK-015: Add deterministic fake-LLM backend bridge integration tests

## Status
TODO

## Objective
Build a comprehensive automated test suite that drives the real Python backend
bridge and real LangGraph/tool/permission/approval/undo stack with a
deterministic fake LLM, verifying full protocol behavior without API keys or
network access.

## Context
Unit tests alone do not prove the bridge preserves real HashCode behavior.
`UI_UPGRADE.md` requires protocol, ordering, correlation, approval round-trip,
tool execution, session, and lifecycle coverage. A fake LLM belongs only in
tests via an explicit injection seam; production retains the real LLM client.

## Dependencies
- TASK-011, TASK-012, TASK-013, and TASK-014 must be DONE.

## Scope
### Included
- Test harness starting the real backend bridge (in-process and/or subprocess)
  with deterministic fake LLM responses, temporary project directory, temp
  session store, and captured stdout/stderr.
- End-to-end protocol scenarios through the real graph/runtime:
  - greeting/hello, simple send message, streaming deltas, final report;
  - tool calls including read-only tool, write/edit with approval round-trip
    (once/session/reject), deletion approval with exact typed confirmation;
  - malformed/invalid tool calls remain rejected by existing validation;
  - slash commands `/help`, `/mode`, `/status`, `/undo`, `/exit`;
  - cancellation and shutdown/EOF;
  - session create/resume/list/delete;
  - malformed frames ignored and diagnostics never corrupt protocol stdout;
  - `events.jsonl` audit entries still generated independently with redaction.
- Fix defects found within bridge/presentation scope (record out-of-scope
  issues as follow-up tasks instead of silently expanding).

### Excluded
- Frontend tests (TASK-027) and Windows installed-distribution validation
  (TASK-029).
- Real Groq/Tavily network calls.
- Mocking away permission/validation/tool runtime behavior.

## Relevant Files
- Backend bridge and test injection seam
- `tests/` new backend integration tests
- `src/coding_agent/graph/*`, `runtime/*`, `permissions/*`
- Test fixtures/helpers

## Implementation Requirements
- Exercise the actual graph, state, permission policy, approval manager, and
  tool executor; only the provider LLM client is deterministic test fake.
- Use temp directories and cleanup; never touch user project files or real
  session store.
- Assert exact JSONL validity on every stdout line, monotonic sequences, unique
  message IDs, correlation between approval/request commands and responses.
- Tests must be deterministic, reasonably fast, and safe on Windows.

## Acceptance Criteria
- [ ] Scenarios above are automated and pass repeatedly with no network/API key.
- [ ] Approval/deletion/security behavior is verified through the real backend.
- [ ] Stdout contains only valid protocol JSONL in all tested scenarios.
- [ ] Failure cases leave no hung threads/processes or temp files.
- [ ] Full Python test suite passes alongside new tests.

## Testing Requirements
- [ ] Add deterministic backend integration tests.
- [ ] Run them at least twice to check flakiness.
- [ ] Run full Python test suite and record results.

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
