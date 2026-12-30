# TASK-002 — Validate compatibility and baseline

**Status:** TODO

## Objective

Confirm supported LangChain, `langchain-groq`, LangGraph and Python 3.14 compatibility; capture baseline tests and document dependency choices before adding packages.

## Dependencies

TASK-001; explicit implementation authorization.

## Scope

Dependency/API compatibility research, lockfile impact review and baseline tests only. No broad upgrades.

## Relevant files

`pyproject.toml`, `uv.lock`, `src/coding_agent/llm.py`, `graph/builder.py`, `graph/checkpoint_sqlite.py`, relevant tests.

## Implementation steps

1. Reinspect worktree and current package constraints.
2. Check current supported package APIs and Python-floor constraints.
3. Choose narrowly scoped versions and describe lockfile impact.
4. Run existing focused and regression tests; record exact commands/results.
5. Do not install or edit dependencies until authorized and version choice is documented.

## Acceptance criteria

- Compatibility matrix and chosen API surface recorded with sources/version evidence.
- Baseline command outcomes recorded without overstating coverage.
- No unrelated dependency upgrade.

## Required tests

Current LLM/tool-loop, checkpoint/session, permissions, context and backend suites; full suite as appropriate.

## Actual results

Not started.

## Remaining blockers

Implementation authorization; verify internet/package metadata access when this task starts.

## Handoff notes

If API compatibility is uncertain, keep this task BLOCKED and report the concrete constraint; do not guess dependency versions.
