# Task Board

TASK-004 is `DONE`; TASK-003 and earlier tasks are `DONE`; TASK-005 and later tasks are not authorized.

| ID | Task | Status | Depends on |
| --- | --- | --- | --- |
| TASK-001 | Architecture audit and migration plan | DONE | — |
| TASK-002 | Validate dependency/API compatibility and establish baseline | DONE | TASK-001 |
| TASK-003 | Central LangChain model and agent factory | DONE | TASK-002 |
| TASK-004 | Registry-backed LangChain tool adapters | DONE | TASK-003 |
| TASK-005 | Durable tool lifecycle and safe recovery | TODO | TASK-004 |
| TASK-006 | Context middleware and compaction | TODO | TASK-003 |
| TASK-007 | Thread-scoped short-term memory and session isolation | TODO | TASK-006 |
| TASK-008 | Session metadata and restart/crash recovery | TODO | TASK-005, TASK-007 |
| TASK-009 | SQLite long-term memory | TODO | TASK-007 |
| TASK-010 | Backend/OpenTUI integration and protocol parity | TODO | TASK-008, TASK-009 |
| TASK-011 | Runtime cutover and legacy workflow retirement | TODO | TASK-002–TASK-010 |
| TASK-012 | Full regression, packaging and handoff | TODO | TASK-011 |

`TASK-001` means the documentation deliverable is complete. `TASK-002` completed compatibility research and baseline testing without production or dependency changes. `TASK-003` implemented the central provider-independent LangChain factory and dependencies without runtime cutover or real tool exposure. `TASK-004` exposed registry-backed LangChain tool adapters through the existing runtime executor and added mode-specific offering without runtime cutover. Status changes require actual implementation/test evidence in the corresponding task file and progress log.
