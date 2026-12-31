# Current Task

**Task:** None — TASK-003 completed
**Status:** IDLE (awaiting explicit authorization for TASK-004)
**Previous task:** TASK-003 — Central LangChain model and agent factory (DONE)
**Next task:** TASK-004 — Registry-backed LangChain tool adapters
**Implementation authorization:** TASK-003 only; no authorization for TASK-004 yet.

## Progress

- Completed TASK-003: added `langchain~=1.7.1` and `langchain-groq~=1.2.1`, provider-neutral config/provider registry/Groq adapter, shared prompt, central `AgentFactory`/`run_agent()` boundary with deterministic fake-model injection, bounded visible streaming, retry/lifecycle handling and redacted metadata-only observability.
- Legacy `LLMClient`, graph runtime, permissions/approvals, JSONL bridge and OpenTUI remain callable; no runtime cutover and no real HashCode tools exposed in TASK-003.
- `tests/test_agent_factory.py` (21 tests) passes; focused regression (122 tests) passes; 45-module regression has only the two pre-existing documented failures; packaging subset excluding the known-hanging installed startup test passes (7 tests).
- TASK-003 acceptance criteria verified and recorded in `tasks/TASK-003.md`.

## Handoff

See `tasks/TASK-003.md`. Do not start TASK-004 until explicitly authorized.
