# Task Board

TASK-008 is `DONE`; TASK-007 and earlier tasks are `DONE`; TASK-009 and later tasks are not authorized.

| ID | Task | Status | Depends on |
| --- | --- | --- | --- |
| TASK-001 | Architecture audit and migration plan | DONE | — |
| TASK-002 | Validate dependency/API/API compatibility and establish baseline | DONE | TASK-001 |
| TASK-003 | Central LangChain model and agent factory | DONE | TASK-002 |
| TASK-004 | Registry-backed LangChain tool adapters | DONE | TASK-003 |
| TASK-005 | Durable tool lifecycle and safe recovery | DONE | TASK-004 |
| TASK-006 | Context middleware and compaction | DONE | TASK-003 |
| TASK-007 | Thread-scoped short-term memory and session isolation | DONE | TASK-006 |
| TASK-008 | Session metadata and restart/crash recovery | DONE | TASK-005, TASK-007 |
| TASK-009 | SQLite long-term memory | TODO | TASK-007 |
| TASK-010 | Backend/OpenTUI integration and protocol parity | TODO | TASK-008, TASK-009 |
| TASK-011 | Runtime cutover and legacy workflow retirement | TODO | TASK-002–TASK-010 |
| TASK-012 | Full regression, packaging and handoff | TODO | TASK-011 |

`TASK-001` means the documentation deliverable is complete. `TASK-002` completed compatibility research and baseline testing without production or dependency changes. `TASK-003` implemented the central provider-independent LangChain factory and dependencies without runtime cutover or real tool exposure. `TASK-004` exposed registry-backed LangChain tool adapters through the existing runtime executor and added mode-specific offering without runtime cutover. `TASK-005` added a durable SQLite tool-call lifecycle ledger with crash recovery, approval scoping, and replay prevention, all additively layered on the trusted executor. Status changes require actual implementation/test evidence in the corresponding task file and progress log.

`TASK-006` added default pre-model context compaction to the LangChain factory, accounting for prompt/schema/response reserve and reusing the existing safe summary and hard-budget helpers. It preserves checkpoint message replacement semantics, complete tool-call/result groups, protected approval/evidence facts, and metadata-only telemetry. Focused verification: 96 tests passed.

`TASK-007` makes every LangChain `run_agent` call use a UUID or caller-selected thread ID, passes it to checkpoint config, returns it to callers, and scopes event attribution to that thread. The existing SQLite saver and CLI/backend session service remain authoritative; project root now carries across tasks within its own thread. Session create/resume/reopen/switch/delete and concurrent isolation coverage passed (118 focused tests).
