# OpenTUI Migration Task Board

Status values: `TODO`, `IN_PROGRESS`, `BLOCKED`, `DONE`.

TASK-001 was started under the initial-session authorization in
`UI_UPGRADE.md` section 17. No other task may start without explicit user
instruction.

| Task ID | Task | Phase | Depends on | Status |
|---|---|---|---|---|
| TASK-001 | Audit UI coupling, architecture, and runtime baseline | A | none | DONE |
| TASK-002 | Establish supported OpenTUI runtime toolchain and renderer smoke test | A | TASK-001 | DONE |
| TASK-003 | Harden JSONL protocol schema, validation, correlation IDs, and framing tests | B | TASK-001 | DONE |
| TASK-004 | Add Python presentation interface and legacy Rich adapter | B | TASK-001 | DONE |
| TASK-005 | Route graph rendering and visible streaming display through presentation | B | TASK-004 | DONE |
| TASK-006 | Route interactive input, approvals, and confirmations through a request broker | B | TASK-004, TASK-005 | DONE |
| TASK-007 | Extract slash command execution service preserving existing commands | B | TASK-005, TASK-006 | DONE |
| TASK-008 | Emit tool lifecycle and agent status events at runtime boundaries | B | TASK-004 | DONE |
| TASK-009 | Extract session operations service shared by CLI and backend bridge | B | TASK-001 | DONE |
| TASK-010 | Implement Python JSONL bridge transport and request correlation | C | TASK-003, TASK-004, TASK-006 | DONE |
| TASK-011 | Integrate backend bridge with LangGraph runtime and slash commands | C | TASK-005, TASK-007, TASK-008, TASK-009, TASK-010 | DONE |
| TASK-012 | Add visible assistant streaming through LLM client, presentation, and bridge | C | TASK-005, TASK-011 | DONE |
| TASK-013 | Add cancellation and clean shutdown to backend bridge | C | TASK-011 | DONE |
| TASK-014 | Expose session operations through backend bridge | C | TASK-009, TASK-011 | DONE |
| TASK-015 | Add deterministic fake-LLM backend bridge integration tests | C | TASK-011, TASK-012, TASK-013, TASK-014 | DONE |
| TASK-016 | Implement frontend transport client with JSONL framing and process lifecycle | D | TASK-003 | DONE |
| TASK-017 | Expand frontend state and reducer for full agent lifecycle | D | TASK-003 | DONE |
| TASK-018 | Implement frontend theme system and remove hardcoded colors | D | TASK-017 | DONE |
| TASK-019 | Build responsive OpenTUI application shell, header, and welcome screen | D | TASK-002, TASK-017, TASK-018 | DONE |
| TASK-020 | Build conversation view and message components | E | TASK-017, TASK-019 | DONE |
| TASK-021 | Build message composer and keyboard interactions | E | TASK-017, TASK-019 | DONE |
| TASK-022 | Build tool activity, status bar, loading, and error components | E | TASK-008, TASK-017, TASK-019 | DONE |
| TASK-023 | Build approval interface with correlated decisions and typed deletion confirmation | E | TASK-017, TASK-019 | DONE |
| TASK-024 | Build session and slash-command UI surfaces | E | TASK-017, TASK-019, TASK-021 | DONE |
| TASK-025 | Harden scrolling, resizing, and narrow-terminal behavior | E | TASK-020, TASK-021, TASK-022, TASK-023 | DONE |
| TASK-026 | Wire frontend application to backend transport and remove static shell data | E | TASK-016, TASK-017, TASK-020, TASK-021, TASK-022, TASK-023, TASK-024, TASK-025 | DONE |
| TASK-027 | Add frontend component and interaction test suite | F | TASK-019, TASK-020, TASK-021, TASK-022, TASK-023, TASK-024, TASK-025, TASK-026 | DONE |
| TASK-028 | Bundle OpenTUI runtime and update packaging/installer for Windows | F | TASK-002, TASK-026 | BLOCKED |
| TASK-029 | Perform Windows Terminal end-to-end validation of installed distribution | F | TASK-015, TASK-026, TASK-027, TASK-028 | TODO |
| TASK-030 | Switch default `hashcode` interactive entrypoint to OpenTUI | F | TASK-029 | TODO |
| TASK-031 | Verify OpenTUI renderer smoke test on genuine Windows ARM64 CI runner | F | TASK-002, TASK-026, TASK-027 | TODO |

TASK-028 remains BLOCKED. The installed wheel now installs from the trusted uv cache and launches outside the checkout with backend connection; the installed backend protocol shutdown test exits cleanly. Interactive UI graceful exit automation and the prior full-suite network-dependent installer test remain unresolved. TASK-029 remains TODO.
