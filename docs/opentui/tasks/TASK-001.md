# TASK-001: Audit UI coupling, architecture, and runtime baseline

## Status
DONE

## Objective
Produce a verified inventory of every direct Rich/prompt_toolkit interaction,
terminal write, graph/UI boundary, existing OpenTUI frontend capability, and
runtime constraint relevant to the migration. Deliver `docs/opentui/AUDIT.md` as
the reference map for later tasks.

## Context
`UI_UPGRADE.md` requires the migration to begin with a repository inspection and
the persistent task system. The existing `docs/opentui-migration-assessment.md`
is high-level; later models need exact files, line references, verified tests,
and integration seams before changing behavior.

## Dependencies
None. This is the first eligible task authorized by `UI_UPGRADE.md` section 17.

## Scope
### Included
- Inspect Python CLI, graph, runtime, permissions, UI modules, audit events,
  LLM client, distribution code, and tests.
- Inspect `ui/` frontend source, dependencies, protocol, state, and tests.
- Run baseline Python and frontend checks and record actual results.
- Verify installed OpenTUI package engine/platform facts.
- Identify backend bridge seams and runtime limitations.

### Excluded
- Any application source code modification.
- Installing or switching JavaScript runtimes.
- Starting TASK-002 or later work.

## Relevant Files
- `UI_UPGRADE.md`, `docs/opentui-migration-assessment.md`
- `src/coding_agent/cli.py`, `graph/nodes.py`, `graph/builder.py`,
  `graph/edges.py`, `runtime/tool_executor.py`, `runtime/agent_loop.py`,
  `permissions/approval.py`, `permissions/engine.py`, `events.py`, `llm.py`,
  `ui/*`, `distribution.py`
- `ui/src/main.tsx`, `ui/src/protocol.ts`, `ui/src/state.ts`,
  `ui/src/state.test.ts`, `ui/package.json`
- `pyproject.toml`

## Implementation Requirements
- Inventory direct UI calls with file and line references, including Rich
  console calls, prompt_toolkit, `prompt_input`, approval rendering, spinner
  stdout writes, and CLI header/session output.
- Record which module owns each business responsibility and where a
  presentation/request boundary is needed.
- Record verified commands and outcomes for Python tests, TypeScript checking,
  frontend tests, runtime versions, and package engine fields.
- Do not claim a check was run if it was not.

## Acceptance Criteria
- [x] All direct UI coupling in `src/coding_agent` is inventoried with file and
      line references.
- [x] Verified baseline test/typecheck commands and actual results are recorded.
- [x] OpenTUI 0.9.19 runtime engine and platform facts and local runtime limits
      are recorded.
- [x] Existing `ui/` frontend state, protocol, state model, and limitations are
      documented accurately.
- [x] Backend bridge integration seams and constraints are identified in
      `docs/opentui/AUDIT.md` and `ARCHITECTURE.md`.

## Testing Requirements
- [x] Run `cd ui; npx tsc --noEmit`.
- [x] Run `cd ui; npx vitest run`.
- [x] Run `uv run python -m unittest discover -s tests`.
- [x] Record exact results; do not alter tests to make them pass.

## Implementation Notes
Audit inspected the working tree at `main` / `a8b8ea6`. `UI_UPGRADE.md` is
untracked and was preserved unchanged. Findings are recorded in `AUDIT.md`.

## Files Changed
- Created `docs/opentui/AUDIT.md`.
- Created task-management files under `docs/opentui/`.

## Test Results
- `node --version`: `v20.19.6`; `npm --version`: `11.21.3`; `bun`: not found;
  `uv --version`: `0.13.7`; `uv run python --version`: `Python 3.14.6`.
- `ui/node_modules/@opentui/core/package.json`: version `0.9.19`,
  `engines.bun >=1.3.14`, `engines.node >=26.4.0`; optional native packages
  include `win32-x64` and `win32-arm64`.
- `cd ui; npx tsc --noEmit`: exit 0, no diagnostics.
- `cd ui; npx vitest run`: 1 test file passed, 3 tests passed.
- `uv run python -m unittest discover -s tests`: `Ran 527 tests in 100.315s`,
  result `OK (skipped=2)`.

## Remaining Issues
- No supported OpenTUI runtime (Bun >= 1.3.14 or Node >= 26.4.0) is installed
  locally, so renderer startup/render validation remains for TASK-002.
- Windows ARM64 validation and runtime packaging remain unresolved; tracked in
  later tasks and documentation.

## Completion
- Status: DONE
- Completed date: 2026-12-24
- Commit: none (changes are uncommitted in the working tree)
