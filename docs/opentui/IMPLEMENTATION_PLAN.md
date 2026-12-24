# OpenTUI Migration Implementation Plan

This plan covers the complete migration from the legacy Rich/prompt_toolkit
interactive UI to OpenTUI + React over a private JSONL bridge. Task status is
tracked only in `TASK_BOARD.md`; this file defines scope, order, and
dependencies.

The existing `ui/` package is an initial frontend-only shell. It is not
connected to Python, does not implement the full interaction lifecycle, and is
not the default CLI. Tasks build on that foundation rather than starting over.

## Phase A — Audit and runtime (TASK-001 to TASK-002)

| Task | Title | Depends on |
|---|---|---|
| TASK-001 | Audit UI coupling, architecture, and runtime baseline | none |
| TASK-002 | Establish supported OpenTUI runtime toolchain and renderer smoke test | TASK-001 |

Outcome: verified inventory of every direct terminal interaction and a
reproducible supported OpenTUI runtime for development and tests. Local
baseline currently has Node 20.19.6 and no Bun; OpenTUI 0.9.19 requires
Bun >= 1.3.14 or Node >= 26.4.0.

## Phase B — Protocol and Python presentation boundary (TASK-003 to TASK-009)

| Task | Title | Depends on |
|---|---|---|
| TASK-003 | Harden JSONL protocol schema, validation, correlation IDs, and framing tests | TASK-001 |
| TASK-004 | Add Python presentation interface and legacy Rich adapter | TASK-001 |
| TASK-005 | Route graph rendering and visible streaming display through presentation | TASK-004 |
| TASK-006 | Route interactive input, approvals, and confirmations through a request broker | TASK-004, TASK-005 |
| TASK-007 | Extract slash command execution service preserving existing commands | TASK-005, TASK-006 |
| TASK-008 | Emit tool lifecycle and agent status events at runtime boundaries | TASK-004 |
| TASK-009 | Extract session operations service shared by CLI and backend bridge | TASK-001 |

Outcome: Python no longer needs Rich/prompt_toolkit directly inside graph
execution paths; all user-visible output and input is represented at explicit
boundaries while the legacy CLI keeps working through adapters.

## Phase C — Python backend bridge (TASK-010 to TASK-015)

| Task | Title | Depends on |
|---|---|---|
| TASK-010 | Implement Python JSONL bridge transport and request correlation | TASK-003, TASK-004, TASK-006 |
| TASK-011 | Integrate backend bridge with LangGraph runtime and slash commands | TASK-005, TASK-007, TASK-008, TASK-009, TASK-010 |
| TASK-012 | Add visible assistant streaming through LLM client, presentation, and bridge | TASK-005, TASK-011 |
| TASK-013 | Add cancellation and clean shutdown to backend bridge | TASK-011 |
| TASK-014 | Expose session operations through backend bridge | TASK-009, TASK-011 |
| TASK-015 | Add deterministic fake-LLM backend bridge integration tests | TASK-011, TASK-012, TASK-013, TASK-014 |

Outcome: a private Python child process can serve real graph execution,
streaming, approvals, commands, sessions, undo, cancellation, and shutdown
using only JSONL on stdin/stdout.

## Phase D — Frontend transport, state, and foundation (TASK-016 to TASK-019)

| Task | Title | Depends on |
|---|---|---|
| TASK-016 | Implement frontend transport client with JSONL framing and process lifecycle | TASK-003 |
| TASK-017 | Expand frontend state and reducer for full agent lifecycle | TASK-003 |
| TASK-018 | Implement frontend theme system and remove hardcoded colors | TASK-017 |
| TASK-019 | Build responsive OpenTUI application shell, header, and welcome screen | TASK-002, TASK-017, TASK-018 |

Outcome: frontend has a typed transport, complete state model, theme tokens,
and a real state-driven shell.

## Phase E — Conversation and interaction (TASK-020 to TASK-026)

| Task | Title | Depends on |
|---|---|---|
| TASK-020 | Build conversation view and message components | TASK-017, TASK-019 |
| TASK-021 | Build message composer and keyboard interactions | TASK-017, TASK-019 |
| TASK-022 | Build tool activity, status bar, loading, and error components | TASK-008, TASK-017, TASK-019 |
| TASK-023 | Build approval interface with correlated decisions and typed deletion confirmation | TASK-017, TASK-019 |
| TASK-024 | Build session and slash-command UI surfaces | TASK-017, TASK-019, TASK-021 |
| TASK-025 | Harden scrolling, resizing, and narrow-terminal behavior | TASK-020, TASK-021, TASK-022, TASK-023 |
| TASK-026 | Wire frontend application to backend transport and remove static shell data | TASK-016, TASK-017, TASK-020, TASK-021, TASK-022, TASK-023, TASK-024, TASK-025 |

Outcome: every required UI component is implemented and connected to real
backend events and commands; no static mock data remains.

## Phase F — Testing, packaging, and CLI migration (TASK-027 to TASK-031)

| Task | Title | Depends on |
|---|---|---|
| TASK-027 | Add frontend component and interaction test suite | TASK-019, TASK-020, TASK-021, TASK-022, TASK-023, TASK-024, TASK-025, TASK-026 |
| TASK-028 | Bundle OpenTUI runtime and update packaging/installer for Windows | TASK-002, TASK-026 |
| TASK-029 | Perform Windows Terminal end-to-end validation of installed distribution | TASK-015, TASK-026, TASK-027, TASK-028 |
| TASK-030 | Switch default `hashcode` interactive entrypoint to OpenTUI | TASK-029 |
| TASK-031 | Verify OpenTUI renderer smoke test on genuine Windows ARM64 CI runner | TASK-002, TASK-026, TASK-027 |

Outcome: installed HashCode launches OpenTUI on supported Windows targets;
legacy setup/update/uninstall/session commands remain on the Python CLI; any
Windows ARM64 limitation is documented honestly. ARM64 renderer support must not
be claimed until TASK-031 records a pass on a genuine native Windows ARM64
runner.

## Roadmap category coverage

| Required category | Tasks |
|---|---|
| 1. Repository audit and architecture | TASK-001, TASK-003, TASK-004 |
| 2. OpenTUI foundation | TASK-002 |
| 3. Design system | TASK-018 |
| 4. Application shell | TASK-019 |
| 5. Header and welcome screen | TASK-019 |
| 6. Conversation interface | TASK-020 |
| 7. Message rendering | TASK-020 |
| 8. Composer | TASK-021 |
| 9. Keyboard interaction | TASK-021 |
| 10. Scrolling and terminal resizing | TASK-025 |
| 11. Tool activity | TASK-008, TASK-022 |
| 12. Approval interface | TASK-006, TASK-023 |
| 13. Status components | TASK-022 |
| 14. Session interface | TASK-009, TASK-014, TASK-024 |
| 15. Slash commands | TASK-007, TASK-011, TASK-024 |
| 16. Frontend state management | TASK-017 |
| 17. Python backend bridge | TASK-010, TASK-011 |
| 18. JSONL protocol integration | TASK-003, TASK-016, TASK-026 |
| 19. Streaming integration | TASK-005, TASK-012, TASK-026 |
| 20. Cancellation and shutdown | TASK-013, TASK-026 |
| 21. Theme system | TASK-018 |
| 22. CLI integration | TASK-030 |
| 23. Runtime and Windows compatibility | TASK-002, TASK-028, TASK-029, TASK-031 |
| 24. Testing and stabilization | TASK-015, TASK-027, TASK-029, TASK-031 |
