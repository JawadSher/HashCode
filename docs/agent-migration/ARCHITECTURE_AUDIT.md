# Local Architecture Audit

**Status:** Complete for the current checkout; static source and test inspection.  
**Production changes:** None.  
**Working tree at audit start:** clean.  
**Audit date:** 2026-12-30.

## 1. Repository identity and scope

The local project is `hashcode-cli`, a Python 3.14+ terminal coding agent. It uses Groq's Python SDK directly, LangGraph `StateGraph`, a React/OpenTUI TypeScript frontend, a Python JSONL backend, and standard-library SQLite for optional persistent graph checkpoints. The pasted request matches this checkout. Some requested paths are conceptual: backend code is under `src/coding_agent/backend/`, and the frontend protocol is under `src/coding_agent/opentui_ui/src/` (with a mirrored top-level `ui/` tree also present). `ui/` and `src/coding_agent/opentui_ui/` both appear in the checkout; packaging and synchronization are migration risks to resolve before frontend changes.

## 2. Current architecture diagram

```text
OpenTUI React app
  App / state / transport / protocol
        | JSONL stdin/stdout; correlated requests, approvals, session commands
        v
Python backend (backend/runtime.py, presentation broker, request registry)
        | session service + compiled graph invocation
        v
LangGraph StateGraph (AgentState; MemorySaver by default or custom SQLite saver)
        | deterministic input, inspection, error/research, proposal/approval/apply,
        | validation, retry and reporting nodes
        +--> bounded dynamic LLM/tool loop (runtime/agent_loop.py)
        |       Groq LLMClient -> tool-call normalization -> ToolRegistry executor
        |       -> PermissionEngine -> ApprovalManager -> existing tool handlers
        +--> context retrieval/compaction and verification infrastructure
        v
JSONL events -> OpenTUI rendering
```

## 3. Execution lifecycle and workflow nodes

`graph/builder.py` registers 13 nodes. `graph/edges.py` owns all conditional routing.

| Node | Current responsibility |
| --- | --- |
| `user_input` | Read/normalize request, command handling, task splitting, intent selection and initial project approval path. |
| `direct_response` | Single conversational response without project inspection. |
| `analyze_request` | Deterministic categorization of directory, file, error, or general project request. |
| `inspect_project` | Resolve target/mentions; discover project; gather relevant files, instructions and retrieval context. |
| `investigate_error` | Ask the model for a likely root cause on error requests. |
| `research_problem` | Optional/controlled Tavily error research and evidence formatting. |
| `agent_loop` | Bounded dynamic model/tool loop; model chooses offered tools and arguments. |
| `propose_solution` | Classic proposal generation / correction path. |
| `request_approval` | Generate structured edit operations; validate, preview, and request approval. |
| `apply_changes` | Recheck approved operations and apply edits through existing infrastructure. |
| `validate_changes` | Deterministic verification, test/lint evidence and retry decision. |
| `prepare_next_task` | Reset per-task state while carrying selected session fields. |
| `final_report` | Build evidence-based terminal/bridge completion. |

### Edges and conditions

- `user_input -> analyze_request | direct_response | final_report` by conversation/project/exit intent.
- `direct_response -> final_report`.
- `analyze_request -> inspect_project`.
- `inspect_project -> investigate_error | agent_loop` by input category.
- `investigate_error -> research_problem | agent_loop | propose_solution` by result/research setting.
- `research_problem -> agent_loop`.
- `agent_loop -> propose_solution | validate_changes | final_report` by explicit loop outcome, mode and changed-file state.
- `propose_solution -> request_approval | final_report` by mode/outcome.
- `request_approval -> apply_changes | final_report` by approved-operation status.
- `apply_changes -> validate_changes | final_report` by apply outcome.
- `validate_changes -> agent_loop | propose_solution | prepare_next_task | final_report` by verification, pending tasks and retry state.
- `prepare_next_task -> inspect_project`; `final_report -> END`.

The full, previously documented decision-loop audit remains useful at `docs/agent-intelligence/ARCHITECTURE_AUDIT.md`; `docs/architecture.md` describes current contracts. Re-check line-level details before implementation.

## 4. AgentState inventory and ownership

`AgentState` is a Pydantic model in `src/coding_agent/state.py`. Fields fall into these ownership groups (the complete authoritative field names are in the source):

- Request/task input: `user_request`, `project_directory`, `current_file`, `error_message`, `root_cause`, `task_summary`, `pending_tasks`, intent/direct response.
- Project context: `relevant_code_snippets`, `dependency_info`, `research_results`, `project_profile`, languages/frameworks/package managers, important directories, test/build commands, `retrieved_code`, `inspected_files`, `mentioned_files`, and `project_instructions`.
- Proposal and mutations: proposed text, planned/approved/rejected/skipped operations, approval status/receipts, modified/deleted/created paths, change journal/summary, rollback result.
- Verification: test output/status/scope, validation errors/status, verification steps/diff/diagnostics, tests/lint metadata.
- Loop outcomes: execution status; agent-loop/proposal/apply outcome enums; agent findings and step count; retry count and maximum.
- Policy and session: permission mode, agent mode, session allowlist.
- Context telemetry: compaction count and estimated tokens.

`SESSION_SCOPED_FIELDS` explicitly carries agent/permission mode, retry ceiling, session allowlist, change journal/summary, and pending task queue between subtasks; `task_state_with_session_fields()` intentionally excludes stale pending tasks on resume. State currently mixes session-level and task-level values, so migration must preserve reset/carry behavior and avoid session leakage.

## 5. Tool inventory, schemas, registration

`ToolRegistry` in `tools/registry.py` is authoritative. `_build_registry()` defines each `ToolSpec` with JSON schema, category, permission, risk, handler and read-only metadata; schemas are validated centrally and output envelopes normalized/truncated centrally. Tool names:

- Project: `list_directory`, `find_files`, `get_project_structure`, `get_file_metadata`.
- Files: `read_file`, `read_file_lines`.
- Search: `search_in_file`, `search_project`, `find_function_or_class`.
- Validation: `detect_language`, `validate_syntax`, `check_python_syntax`, `check_source_syntax`.
- Editing: `get_file_diff`, `replace_text`, `replace_lines`, `insert_lines`, `create_file`.
- Deletion: `preview_delete`, `delete_file`, `delete_directory`, `delete_path`.
- Git: `git_status`, `git_diff`, `git_log`, `git_restore`.
- Execution: `run_command`, `run_tests`.
- Web: `tavily_search`.

That is 28 registered tool specs. Offered tools are further curated by mode in `modes.py`; registered does not imply offered. Deletion, restore and web tools have special exposure/policy behavior. Existing handlers must be adapted, not copied. `ToolRegistry.openai_tools()` currently provides provider-native function schemas.

## 6. Permission and approval lifecycle

The runtime parses calls, validates against the registered schema, applies runtime mode checks, evaluates `PermissionEngine`, applies hard boundary/secret/command denials, applies Git-inspection requirements for mutations, and asks `ApprovalManager` when decision is ASK. Approved operations are revalidated and reauthorized before execution. Tool results are normalized; side effects and changes feed the journal. Model-authored risk/approval labels cannot be policy authority. Safe independent read batches may run concurrently only when every call is valid and pre-authorized; mixed/mutating batches execute sequentially. Preserve these checks behind any LangChain tool adapter. `graph/nodes.py` has a distinct proposal/edit approval route in addition to tool-call approvals.

## 7. LLM provider

`src/coding_agent/llm.py` wraps Groq's `Groq` client, reads `GROQ_API_KEY` / `GROQ_MODEL`, supports chat, structured response, streaming text and native function calls, retries transient provider failures with bounded exponential backoff, validates returned tool calls against offered and registry schemas, and emits metadata-only retry events. It never executes tools or authorizes them. Current package dependencies include `groq` and `langgraph`; LangChain and `langchain-groq` are not declared in `pyproject.toml`.

## 8. Memory, context and checkpoints

- Short-lived tool-loop messages live in a fresh `AgentSession` for each graph node invocation unless explicitly passed; the graph node currently creates a new one. This is not a persistent whole-conversation transcript.
- Context modules discover project context, load one matching instruction file, retrieve source snippets and compact/bound prompts. `context/compaction.py` maintains a token budget and protects selected task facts; tool result truncation lives in registry/runtime.
- No cross-session semantic/episodic/procedural long-term memory subsystem was found. JSONL event logs are audit/telemetry, not memory.
- Graph checkpoints use `MemorySaver` by default. Optional sessions use `SQLiteCheckpointSaver` and `session_service.py`; checkpoint data includes graph values and change journal and should be treated as private local project data. Session IDs are UUID by default; persistence is opt-in or explicitly selected.
- Session operations include create/new, resume by ID, list and delete. Rename/title/metadata and a rich session picker are not established by the inspected session service; verify current UI protocol separately before claiming these capabilities.

## 9. Session lifecycle

`prepare_session()` decides persistence, selects/creates thread ID, opens SQLite saver and builds a checkpointed graph. CLI/backend session services obtain snapshots and carry only `SESSION_SCOPED_FIELDS` into a fresh task. `SQLiteCheckpointSaver` persists checkpoint rows and pending writes, has per-thread deletion/list/exists operations and uses a serializer allowlist for change-journal types. Thread isolation is based on LangGraph `thread_id`. The store is synchronous SQLite with a 30s connection timeout; handling of interruption during tool side effects remains an explicit migration/recovery concern.

## 10. Frontend/backend protocol

OpenTUI is React/TypeScript. `protocol.ts` defines protocol version 1; `backend/protocol.py` mirrors and validates it. Transport is JSONL stdin/stdout with bounded line framing, schema checks and sequence/correlation rules. Frontend commands include send message, approval response, cancel, command, list/new/resume/delete session, shutdown. Backend events include assistant streaming lifecycle, tool lifecycle, approval lifecycle, status/errors/cancellation/final report, session updates, and shutdown ack. Backend runtime and request registry/broker coordinate asynchronous requests; Python is source of truth. Keep stdout protocol-only and send diagnostics elsewhere. There is a top-level `ui/` copy and packaged `src/coding_agent/opentui_ui/`; source-of-truth/build synchronization needs verification before touching UI.

## 11. Existing tests and evidence

Tests are standard-library `unittest` under `tests/`; frontend tests are colocated with the OpenTUI TypeScript sources and use its configured test tooling. Relevant suites include `test_agent_loop.py`, `test_runtime.py`, `test_registry.py`, `test_permission_engine.py`, `test_permissions.py`, `test_persistent_sessions.py`, `test_session_service.py`, `test_context.py`, `test_context_budget.py`, `test_context_engineering.py`, `test_backend_bridge.py`, `test_backend_session_protocol.py`, `test_integration_fake_llm.py`, plus UI protocol/state/transport/session/approval/lifecycle tests. Tests use fakes/mocks; no suite was run for this documentation pass. Existing audit and architecture docs describe additional cases; the next implementation task must first record baseline command results.

## 12. Preserve, adapt, replace, remove

| Action | Components |
| --- | --- |
| Preserve | Tool implementations/registry, path and secret protections, permission engine, approval broker/manager, change journal/undo, context compaction, verification, session IDs and SQLite checkpoint storage, event model, JSONL protocol, OpenTUI. |
| Adapt | Groq LLM client into LangChain model integration; existing tool specs/executor into `BaseTool`/supported tool adapters; streaming/event integration; context and session configuration at agent invocation boundary. |
| Replace after acceptance | HashCode-specific high-level `StateGraph` routing and duplicate classic proposal/apply control flow where responsibility is safely moved to agent tools/services. |
| Remove eventually | Only verified dead high-level nodes/edges and redundant orchestration after parity, migration tests and compatibility review. Keep LangGraph dependency where required internally/checkpointing. |

## 13. Compatibility risks and migration dependencies

1. Runtime Python floor is 3.14; confirm supported LangChain and `langchain-groq` versions against this floor and locked transitive dependencies before installing.
2. LangChain `create_agent()` tool execution must remain behind the HashCode runtime authorization path; naive `@tool` wrappers could bypass policy or journal updates.
3. Current `AgentState` and explicit outcome enums are used across graph, CLI, backend, sessions and reports. Agent state conversion must preserve UI/event expectations.
4. Existing SQLite saver implements LangGraph checkpoint protocol. Confirm current LangChain checkpointer requirements, serialization and pending-write behavior; do not create parallel session storage.
5. Resume and crash recovery around tool side effects/approvals need idempotency and durable execution status before switching runtime.
6. Groq tool-call formats, streaming, retries and error redaction need compatibility coverage through `langchain-groq`.
7. Existing OpenTUI protocol has session and tool lifecycle semantics. Preserve event ordering, request correlation and protocol version compatibility.
8. Both `ui/` and packaged `src/coding_agent/opentui_ui/` exist. Determine canonical source and package flow before editing UI.
9. Current context code has task-centric summaries, not persistent conversation memory. Do not equate checkpoint persistence with long-term memory.
10. Static verification and approval are useful deterministic infrastructure. Moving decisions to the model must not make verification, permission, cancellation or approval optional.

## 14. Bugs and edge cases to track

Use prior audit findings as source material, especially `docs/agent-intelligence/ARCHITECTURE_AUDIT.md` and `docs/workflow-reliability/FINDINGS.md`. Migration-specific concerns verified in this pass: tool-loop history is recreated per node call; `AgentState` couples task/session ownership; session API has no documented rename operation; a completed model call may be interrupted around a side-effect boundary; checkpoint durability alone cannot establish whether a side effect completed; duplicate frontend trees can drift. These are audit risks, not claims that all are current user-visible defects. Reconfirm each against code/tests when its task begins.
