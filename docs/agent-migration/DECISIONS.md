# Decisions

| ID | Decision | Reason | Status |
| --- | --- | --- | --- |
| D-001 | Use supported LangChain `create_agent()` as HashCode's eventual dynamic loop; do not implement a replacement custom graph loop. | The request explicitly prefers supported agent APIs. LangChain uses LangGraph internally. | Accepted for plan |
| D-002 | Keep HashCode's `ToolRegistry` and existing tool handlers authoritative. LangChain tool adapters must delegate to the trusted runtime executor. | Preserves schemas, validation, permission checks, approval, journaling and result normalization. | Accepted for plan |
| D-003 | Keep the Python backend, JSONL protocol and OpenTUI frontend. | They are explicit compatibility requirements and the current product boundary. | Accepted |
| D-004 | Reuse the current SQLite checkpoint store for short-term thread state if compatibility is proven; do not create a competing checkpoint system. | Existing persistence and resume behavior already exist. | Accepted, compatibility pending |
| D-005 | Keep long-term memory in a separate local SQLite data model, not in conversation transcripts/checkpoints. | Supports privacy, category lifecycle, retrieval budgeting and independent deletion. | Proposed |
| D-006 | Do not remove the old high-level workflow before parity and security acceptance. | Avoids losing capabilities or safety infrastructure during migration. | Accepted |
| D-007 | No production implementation or dependency changes during the first execution. | Explicit first-execution constraint in the pasted request. | Completed |

No dependency versions have been selected or installed. Version compatibility is TASK-002 work after authorization.
