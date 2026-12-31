# Decisions

| ID | Decision | Reason | Status |
| --- | --- | --- | --- |
| D-001 | Use supported LangChain `create_agent()` as HashCode's eventual dynamic loop; do not implement a replacement custom graph loop. | The request explicitly prefers supported agent APIs. LangChain uses LangGraph internally. | Accepted for plan |
| D-002 | Keep HashCode's `ToolRegistry` and existing tool handlers authoritative. LangChain tool adapters must delegate to the trusted runtime executor. | Preserves schemas, validation, permission checks, approval, journaling and result normalization. | Accepted for plan |
| D-003 | Keep the Python backend, JSONL protocol and OpenTUI frontend. | They are explicit compatibility requirements and the current product boundary. | Accepted |
| D-004 | Reuse the current SQLite checkpoint store for short-term thread state if compatibility is proven; do not create a competing checkpoint system. | Existing persistence and resume behavior already exist. | Accepted; compatibility verified for `create_agent` + `SQLiteCheckpointSaver` thread resume in TASK-002 |
| D-005 | Keep long-term memory in a separate local SQLite data model, not in conversation transcripts/checkpoints. | Supports privacy, category lifecycle, retrieval budgeting and independent deletion. | Proposed |
| D-006 | Do not remove the old high-level workflow before parity and security acceptance. | Avoids losing capabilities or safety infrastructure during migration. | Accepted |
| D-007 | No production implementation or dependency changes during the first execution. | Explicit first-execution constraint in the pasted request. | Completed |
| D-008 | Select `langchain~=1.7.1` and `langchain-groq~=1.2.1`; TASK-003 adds them and runs `uv lock` without upgrading existing locked dependencies. | PyPI metadata/wheels show Python 3.14 support and satisfied by locked `langchain-core 1.9.4`, `langgraph 1.3.3`, `groq 1.7.0`; temp dry-run adds only these two packages (57 -> 59). | Accepted for TASK-003 (not yet added) |
| D-009 | Use supported `langchain.agents.create_agent(...)` with `langchain_groq.ChatGroq` as the Groq model adapter; keep deterministic fake-model injection and preserve HashCode policy/checkpoint ownership. | Verified API surface in langchain 1.7.1 / langchain-groq 1.2.1 wheels; non-installing Python 3.14 smoke tests passed for `create_agent` + fake model + existing `SQLiteCheckpointSaver`. | Accepted for TASK-003+ |

No dependency versions have been installed or added to `pyproject.toml`/`uv.lock` yet. Chosen versions are recorded in D-008 for TASK-003 to apply after explicit authorization.
