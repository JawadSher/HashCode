# TASK-010 — Backend/OpenTUI integration and protocol parity

**Status:** TODO

## Objective

Run the new agent runtime behind the existing Python JSONL backend and OpenTUI interface.

## Dependencies

TASK-008 and TASK-009.

## Scope

Runtime selection/integration, streaming, tool and approval events, cancellation, session UI and shutdown.

## Relevant files

`backend/`, `presentation/`, `opentui_ui/src/`, top-level `ui/`, protocol tests and packaging.

## Implementation steps

1. Establish canonical UI source and packaged build flow.
2. Integrate agent runtime in backend without exposing SQLite/model internals to frontend.
3. Preserve sequence/correlation and event ordering.
4. Verify assistant deltas, tool lifecycle, approvals, errors, cancellation and session restoration.

## Acceptance criteria

- Protocol remains valid and stdout contains only JSONL frames.
- OpenTUI streaming, approval and session operations work end-to-end.
- Cancellation and graceful shutdown resolve pending broker requests.
- Installed distribution includes the correct UI/runtime artifacts.

## Required tests

Protocol, transport, backend bridge/session, UI lifecycle, integration fake agent and installed distribution tests.

## Actual results

Not started.

## Remaining blockers

TASK-008, TASK-009; resolve duplicate UI-tree ownership.

## Handoff notes

Do not directly expose SQLite or agent internals in frontend commands.
